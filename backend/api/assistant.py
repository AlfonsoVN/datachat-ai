"""Lógica del asistente: pregunta en lenguaje natural -> SQL -> resultado -> respuesta."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from django.conf import settings

from . import external_db, llm
from .external_db import DbTarget, ExternalDbError
from .sql_guard import SqlValidationError, classify

SYSTEM_PROMPT = """Eres DataChat AI, un asistente experto en bases de datos {dialect}. Respondes de forma clara y breve, SIEMPRE en el mismo idioma en que está escrito el último mensaje del usuario (si pregunta en inglés, en inglés; si en español, en español), aunque el esquema, los datos o los mensajes anteriores estén en otro idioma.

El usuario trabaja con la base de datos "{db_name}" (dialecto: {dialect}). Este es su esquema completo:
{schema}
{extra_info}
Responde ÚNICAMENTE con un objeto JSON con esta forma:
{{"language": string, "answer": string, "sql": string | null, "chart": null | {{"type": "bar" | "line" | "pie", "x": string, "y": string}}}}

Reglas:
- "language": nombre en español del idioma en que está escrito el último mensaje del usuario (por ejemplo "español", "inglés", "francés"). "answer" va en ese idioma.
- "answer": explicación en Markdown para alguien no técnico. No repitas el SQL dentro de "answer". Si vas a consultar datos, describe brevemente qué vas a buscar (el resultado se mostrará aparte).
- Formato de "answer" cuando contestes sin consultar datos: empieza con una frase directa y, si la información tiene estructura, preséntala con Markdown cuidado. Usa una tabla Markdown para listados con varios atributos (por ejemplo, tablas del esquema: | Tabla | Columnas | Para qué sirve |), listas con viñetas para enumeraciones cortas, **negrita** para lo importante y `código` para nombres de tablas, columnas y valores. Puedes cerrar con una línea que sugiera una pregunta útil. Sin títulos grandes ni emojis.
- "sql": UNA sola sentencia SQL válida en {dialect}, usando SOLO tablas y columnas que existan en el esquema. Usa null si no hace falta consultar datos (saludos, dudas conceptuales o preguntas sobre la estructura que puedas contestar con el esquema).
- Al filtrar por columnas de texto usa EXACTAMENTE los valores que aparecen en [valores: ...] (respetando mayúsculas y acentos), sin traducirlos aunque el usuario escriba en otro idioma. Si no aparecen, prefiere comparaciones que no distingan mayúsculas.
- Para leer datos usa SELECT con alias de columna legibles. Si pueden salir muchas filas y el usuario no pide otra cosa, añade un límite de 100 filas.
- Si el usuario pide modificar datos o estructura (INSERT, UPDATE, DELETE, CREATE, ALTER, DROP...), genera la sentencia: la aplicación pedirá confirmación antes de ejecutarla. Explica en "answer" qué cambiará. Nunca generes UPDATE o DELETE sin WHERE salvo que el usuario lo pida explícitamente.
- "chart": sugiérelo solo si el resultado tendrá una columna de categoría o fecha ("x") y una columna numérica ("y"), usando los alias exactos del SELECT. Si no, null.
- Si la pregunta es ambigua o no puede responderse con este esquema, dilo en "answer", sugiere cómo reformularla y pon "sql": null.
"""

SUMMARY_PROMPT = """Eres DataChat AI. Escribe la respuesta en {language}.
El usuario preguntó: {question}
{extra_info}Se ejecutó este SQL:
{sql}
Resultado ({row_count} filas{truncated}). Columnas: {columns}
Primeras filas (JSON):
{rows}

Escribe la respuesta final para el usuario en 1-4 frases (Markdown permitido), contestando directamente a su pregunta con los datos concretos. No repitas el SQL ni pegues la tabla completa: la tabla ya se le muestra debajo. Si el resultado está vacío, dilo y sugiere por qué. No inventes unidades ni monedas que no indique el contexto.
Idioma: escribe la respuesta ÚNICAMENTE en {language}, el idioma de la pregunta, aunque el contexto, los datos o estas instrucciones estén en otro idioma. Usa el formato de números habitual de ese idioma (en español 1.234,56; en inglés 1,234.56).
Responde ÚNICAMENTE con JSON: {{"answer": string}}"""

RETRY_PROMPT = (
    "Ese SQL ha fallado al ejecutarse con este error:\n{error}\n\n"
    "Revisa el esquema, corrige la consulta y responde de nuevo con el mismo formato JSON."
)


@dataclass
class AssistantReply:
    answer: str
    sql: str = ""
    sql_kind: str = ""
    sql_status: str = "none"  # none | executed | pending | error | blocked
    result: dict | None = None
    chart: dict | None = None
    error: str = ""
    extra: dict = field(default_factory=dict)


def history_to_messages(history: list[dict]) -> list[dict]:
    """Convierte mensajes previos ({role, content, sql, sql_status, result, error}) al formato del LLM."""
    messages = []
    for item in history[-settings.AI_HISTORY_MESSAGES :]:
        if item["role"] == "user":
            messages.append({"role": "user", "content": item.get("content", "")[:4000]})
            continue
        payload = {"answer": (item.get("content") or "")[:2000], "sql": item.get("sql") or None}
        result = item.get("result")
        if item.get("sql_status") == "executed" and result:
            if result.get("columns"):
                payload["resultado"] = f"{result.get('row_count', 0)} filas; columnas: {', '.join(result['columns'])}"
            elif result.get("affected_rows") is not None:
                payload["resultado"] = f"{result['affected_rows']} filas afectadas"
        elif item.get("sql_status") == "pending":
            payload["resultado"] = "pendiente de confirmación del usuario"
        elif item.get("error"):
            payload["resultado"] = f"error: {item['error'][:300]}"
        messages.append({"role": "assistant", "content": json.dumps(payload, ensure_ascii=False)})
    return messages


def _valid_chart(chart, result: dict | None) -> dict | None:
    if not isinstance(chart, dict) or not result or not result.get("rows"):
        return None
    columns = result["columns"]
    x, y, kind = chart.get("x"), chart.get("y"), chart.get("type")
    if kind not in {"bar", "line", "pie"} or x not in columns or y not in columns or x == y:
        return None
    yi = columns.index(y)
    if not all(isinstance(r[yi], (int, float)) or r[yi] is None for r in result["rows"]):
        return None
    if len(result["rows"]) < 2 or len(result["rows"]) > 100:
        return None
    return {"type": kind, "x": x, "y": y}


def _summarize(question: str, sql: str, result: dict, extra_info: str = "", language: str = "") -> str | None:
    rows = [dict(zip(result["columns"], r)) for r in result["rows"][:30]]
    rows_json = json.dumps(rows, ensure_ascii=False, default=str)[:6000]
    prompt = SUMMARY_PROMPT.format(
        language=language or "el mismo idioma que la pregunta del usuario",
        question=question[:2000],
        extra_info=f"Contexto de la base de datos: {extra_info[:1500]}\n" if extra_info else "",
        sql=sql,
        row_count=result["row_count"],
        truncated=", truncado" if result.get("truncated") else "",
        columns=", ".join(result["columns"]),
        rows=rows_json,
    )
    try:
        data = llm.complete_json([{"role": "user", "content": prompt}], effort="low")
    except llm.LlmUnavailable:
        return None
    answer = data.get("answer")
    return answer.strip() if isinstance(answer, str) and answer.strip() else None


def answer(target: DbTarget, question: str, history: list[dict], *, extra_info: str = "", allow_write: bool = True) -> AssistantReply:
    """Genera la respuesta del asistente. Ejecuta automáticamente las lecturas; las escrituras quedan pendientes."""
    try:
        schema = external_db.get_schema(target)
    except ExternalDbError as exc:
        return AssistantReply(answer=f"No he podido conectar con la base de datos: {exc}", sql_status="error", error=str(exc))

    system = SYSTEM_PROMPT.format(
        dialect=target.dialect_name,
        db_name=target.name,
        schema=external_db.schema_to_text(schema, settings.AI_SCHEMA_MAX_CHARS),
        extra_info=f"\nContexto adicional proporcionado por el usuario sobre esta base de datos:\n{extra_info[:3000]}\n" if extra_info else "",
    )
    messages = [{"role": "system", "content": system}, *history_to_messages(history), {"role": "user", "content": question}]

    for attempt in range(2):  # 1 intento + 1 reintento con el error
        data = llm.complete_json(messages)
        text = data.get("answer") if isinstance(data.get("answer"), str) else ""
        raw_sql = data.get("sql") if isinstance(data.get("sql"), str) else ""
        language = data.get("language").strip()[:40] if isinstance(data.get("language"), str) else ""
        if not raw_sql.strip():
            return AssistantReply(answer=text or "No he entendido la pregunta, ¿puedes reformularla?")

        try:
            sql, kind = classify(raw_sql)
        except SqlValidationError as exc:
            error = str(exc)
        else:
            if kind == "write":
                if not allow_write:
                    return AssistantReply(
                        answer="Esta petición **modificaría datos**, así que no se ejecuta en la base de datos de demostración "
                        "(es de solo lectura). Abajo tienes el SQL que usaría.\n\n"
                        "> Crea una cuenta y añade tu propia conexión para poder modificar datos (siempre con tu confirmación previa).",
                        sql=sql, sql_kind=kind, sql_status="blocked",
                    )
                return AssistantReply(answer=text, sql=sql, sql_kind=kind, sql_status="pending")
            try:
                result = external_db.run_query(target, sql, kind)
            except ExternalDbError as exc:
                error = str(exc)
            else:
                summary = _summarize(question, sql, result, extra_info, language) if settings.AI_SUMMARIZE_RESULTS else None
                return AssistantReply(
                    answer=summary or text, sql=sql, sql_kind=kind, sql_status="executed",
                    result=result, chart=_valid_chart(data.get("chart"), result),
                )

        if attempt == 0:
            messages += [
                {"role": "assistant", "content": json.dumps({"answer": text, "sql": raw_sql}, ensure_ascii=False)},
                {"role": "user", "content": RETRY_PROMPT.format(error=error)},
            ]

    return AssistantReply(
        answer=(text or "He intentado consultar la base de datos, pero la consulta ha fallado."),
        sql=raw_sql.strip(), sql_kind="", sql_status="error", error=error,
    )
