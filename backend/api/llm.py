"""Cliente de la IA (Groq, API compatible con OpenAI y con plan gratuito)."""

from __future__ import annotations

import json
import logging
import re
from functools import lru_cache

import groq
from django.conf import settings

logger = logging.getLogger(__name__)


class LlmUnavailable(Exception):
    """La IA no está disponible (sin clave, límite de uso, caída...)."""


@lru_cache(maxsize=1)
def _client() -> groq.Groq:
    if not settings.GROQ_API_KEY:
        raise LlmUnavailable("Falta GROQ_API_KEY en backend/.env. Consigue una gratis en https://console.groq.com/keys")
    return groq.Groq(api_key=settings.GROQ_API_KEY, timeout=60, max_retries=1)


def _models() -> list[str]:
    return [m for m in dict.fromkeys([settings.GROQ_MODEL, settings.GROQ_FALLBACK_MODEL]) if m]


def complete_json(messages: list[dict], *, effort: str = "medium") -> dict:
    """Llama al modelo pidiendo un objeto JSON. Prueba el modelo de respaldo si el principal falla."""
    last_error: Exception | None = None
    for model in _models():
        extra = {"reasoning_effort": effort} if model.startswith("openai/gpt-oss") else {}
        try:
            response = _client().chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.1,
                response_format={"type": "json_object"},
                **extra,
            )
            return parse_json(response.choices[0].message.content or "")
        except groq.AuthenticationError as exc:
            raise LlmUnavailable("La clave de Groq (GROQ_API_KEY) no es válida.") from exc
        except (groq.RateLimitError, groq.APIStatusError, groq.APIConnectionError) as exc:
            logger.warning("Fallo del modelo %s: %s", model, exc)
            last_error = exc
    if isinstance(last_error, groq.RateLimitError):
        raise LlmUnavailable("Se ha alcanzado el límite gratuito de la IA. Espera un momento y vuelve a intentarlo.")
    raise LlmUnavailable("El servicio de IA no está disponible ahora mismo. Inténtalo de nuevo en unos segundos.")


def parse_json(text: str) -> dict:
    """Extrae un objeto JSON de la respuesta; si no lo hay, la trata como texto + bloque ```sql."""
    # Los modelos a veces usan espacios estrechos (U+202F) en cifras: se ven "pegados".
    text = text.replace("\u202f", " ").replace("\u2009", " ").strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    if match := re.search(r"\{.*\}", text, re.DOTALL):
        try:
            data = json.loads(match.group(0))
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
    sql = re.search(r"```sql\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    answer = re.sub(r"```sql.*?```", "", text, flags=re.DOTALL | re.IGNORECASE).strip()
    return {"answer": answer, "sql": sql.group(1).strip() if sql else None}
