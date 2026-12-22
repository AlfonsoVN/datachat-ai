from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

from .external_db import ExternalDbError
from .llm import LlmUnavailable


def _first_message(data):
    if isinstance(data, list) and data:
        return _first_message(data[0])
    if isinstance(data, dict) and data:
        key, value = next(iter(data.items()))
        return _first_message(value)
    return str(data)


def api_exception_handler(exc, context):
    """Respuestas de error homogéneas: siempre incluyen `detail` con un mensaje legible."""
    if isinstance(exc, LlmUnavailable):
        return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    if isinstance(exc, ExternalDbError):
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    response = exception_handler(exc, context)
    if response is not None and isinstance(response.data, (dict, list)) and "detail" not in response.data:
        fields = response.data
        response.data = {"detail": _first_message(fields), "errors": fields}
    return response
