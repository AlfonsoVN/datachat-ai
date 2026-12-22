"""Clasificación y validación de SQL antes de ejecutarlo.

Esto es una capa de UX (decidir qué se ejecuta solo y qué pide confirmación).
La protección real de las lecturas es que se ejecutan en una transacción/conexión
de solo lectura (ver `external_db.run_query`).
"""

import re

import sqlparse

READ_KEYWORDS = {"SELECT", "WITH", "SHOW", "DESCRIBE", "DESC", "EXPLAIN", "VALUES", "TABLE", "PRAGMA"}
# Construcciones que escriben aunque empiecen por una palabra "de lectura".
_WRITE_PATTERNS = re.compile(r"\bINTO\s+(OUTFILE|DUMPFILE)\b|\bFOR\s+UPDATE\b|\bLOCK\s+IN\b", re.IGNORECASE)


class SqlValidationError(ValueError):
    pass


def normalize(sql: str) -> str:
    """Quita comentarios exteriores, espacios y el ';' final."""
    sql = (sql or "").strip()
    sql = re.sub(r"^```(?:sql)?\s*|\s*```$", "", sql, flags=re.IGNORECASE).strip()
    return sql.rstrip(";").strip()


def split_statements(sql: str) -> list[str]:
    return [s for s in (normalize(stmt) for stmt in sqlparse.split(sql or "")) if s]


def classify(sql: str) -> tuple[str, str]:
    """Devuelve (sql_normalizado, "read" | "write"). Lanza SqlValidationError si no es válido."""
    statements = split_statements(sql)
    if not statements:
        raise SqlValidationError("La consulta está vacía.")
    if len(statements) > 1:
        raise SqlValidationError("Solo se permite ejecutar una sentencia SQL cada vez.")

    statement = statements[0]
    parsed = sqlparse.parse(statement)[0]
    first = parsed.token_first(skip_cm=True, skip_ws=True)
    keyword = first.normalized.upper() if first is not None else ""

    if keyword == "WITH":
        kind = "read" if parsed.get_type() == "SELECT" else "write"
    elif keyword == "PRAGMA":
        kind = "write" if "=" in statement else "read"
    elif keyword in READ_KEYWORDS:
        kind = "read"
    else:
        kind = "write"

    if kind == "read" and _WRITE_PATTERNS.search(statement):
        kind = "write"
    return statement, kind
