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


# Claves que Groq ha rechazado (revocadas o borradas): no se vuelven a probar hasta reiniciar.
_rejected_keys: set[str] = set()


def _keys() -> list[str]:
    """Clave principal y, si la hay, la de reserva (se usa si Groq rechaza la principal)."""
    return [k for k in dict.fromkeys([settings.GROQ_API_KEY, settings.GROQ_FALLBACK_API_KEY]) if k]


@lru_cache(maxsize=4)
def _client(api_key: str) -> groq.Groq:
    return groq.Groq(api_key=api_key, timeout=60, max_retries=1)


def _models() -> list[str]:
    return [m for m in dict.fromkeys([settings.GROQ_MODEL, settings.GROQ_FALLBACK_MODEL]) if m]


def complete_json(messages: list[dict], *, effort: str = "medium") -> dict:
    """Llama al modelo pidiendo un objeto JSON.

    Si el modelo principal falla, prueba el de respaldo. Si Groq rechaza la clave (revocada o
    borrada), pasa a la clave de reserva. Los límites de uso son por cuenta, así que ante un
    límite no se cambia de clave.
    """
    if not _keys():
        raise LlmUnavailable("Falta GROQ_API_KEY en backend/.env. Consigue una gratis en https://console.groq.com/keys")
    last_error: Exception | None = None
    for key in [k for k in _keys() if k not in _rejected_keys]:
        for model in _models():
            extra = {"reasoning_effort": effort} if model.startswith("openai/gpt-oss") else {}
            try:
                response = _client(key).chat.completions.create(
                    model=model,
                    messages=messages,
                    temperature=0.1,
                    response_format={"type": "json_object"},
                    **extra,
                )
                return parse_json(response.choices[0].message.content or "")
            except groq.AuthenticationError:
                logger.error("Groq ha rechazado la clave que termina en %s; se prueba la de reserva si la hay.", key[-4:])
                _rejected_keys.add(key)
                break
            except (groq.RateLimitError, groq.APIStatusError, groq.APIConnectionError) as exc:
                logger.warning("Fallo del modelo %s: %s", model, exc)
                last_error = exc
        else:
            break  # la clave es válida pero ningún modelo responde: otra clave no lo arregla
    if last_error is None:
        raise LlmUnavailable("La clave de Groq (GROQ_API_KEY) no es válida.")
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
