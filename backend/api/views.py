import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes, throttle_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle, SimpleRateThrottle
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from . import assistant, demo, external_db, uploads
from .external_db import DbTarget, ExternalDbError
from .models import ChatMessage, Connection, Conversation, QueryLog
from .serializers import (
    AdminUserSerializer,
    AskSerializer,
    ChatMessageSerializer,
    ConnectionParamsSerializer,
    ConnectionSerializer,
    ConversationDetailSerializer,
    ConversationSerializer,
    DemoAskSerializer,
    MeSerializer,
    QueryLogSerializer,
    RegisterSerializer,
)

logger = logging.getLogger(__name__)
User = get_user_model()


# --- Auth --------------------------------------------------------------------


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([ScopedRateThrottle])
def register(request):
    serializer = RegisterSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response({"detail": "Cuenta creada correctamente."}, status=status.HTTP_201_CREATED)


register.cls.throttle_scope = "auth"


class LoginView(TokenObtainPairView):
    """Login con email + contraseña (el email es el username)."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def post(self, request, *args, **kwargs):
        data = request.data.copy()
        email = (data.get("email") or data.get("username") or "").strip().lower()
        data["username"] = email
        serializer = self.get_serializer(data=data)
        try:
            serializer.is_valid(raise_exception=True)
        except Exception:
            return Response({"detail": "Correo o contraseña incorrectos."}, status=status.HTTP_401_UNAUTHORIZED)
        return Response(serializer.validated_data)


@api_view(["POST"])
@permission_classes([AllowAny])
def logout(request):
    try:
        RefreshToken(request.data.get("refresh", "")).blacklist()
    except TokenError:
        pass
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET", "PATCH"])
def me(request):
    if request.method == "PATCH":
        serializer = MeSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
    return Response(MeSerializer(request.user).data)


# --- Conexiones --------------------------------------------------------------


class ConnectionViewSet(viewsets.ModelViewSet):
    serializer_class = ConnectionSerializer

    def get_queryset(self):
        return Connection.objects.filter(owner=self.request.user).annotate(conversation_count=Count("conversations"))

    @action(detail=False, methods=["post"])
    def test(self, request):
        """Prueba unos parámetros de conexión sin guardarlos."""
        params = ConnectionParamsSerializer(data=request.data)
        params.is_valid(raise_exception=True)
        data = dict(params.validated_data)
        connection_id = data.pop("connection_id", None)
        if connection_id and not data["password"]:
            # Editando una conexión existente sin cambiar la contraseña: usar la guardada.
            data["password"] = get_object_or_404(self.get_queryset(), pk=connection_id).password
        external_db.test_connection(DbTarget(**data))
        return Response({"ok": True, "detail": "Conexión correcta."})

    @action(detail=True, methods=["get"])
    def schema(self, request, pk=None):
        conn = self.get_object()
        return Response({"tables": external_db.get_schema(DbTarget.from_connection(conn))})


# --- Conversaciones y chat ---------------------------------------------------


def _history(conversation: Conversation) -> list[dict]:
    return list(conversation.messages.values("role", "content", "sql", "sql_status", "result", "error"))


def _log(user, conn: Connection | None, conn_name: str, sql: str, kind: str, result=None, error: str = ""):
    QueryLog.objects.create(
        user=user, connection=conn, connection_name=conn_name[:100], sql=sql, kind=kind,
        success=not error, error=error[:2000],
        row_count=(result or {}).get("row_count") if kind == "read" else (result or {}).get("affected_rows"),
        duration_ms=(result or {}).get("duration_ms"),
    )


class ConversationViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, mixins.RetrieveModelMixin,
                          mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    def get_queryset(self):
        qs = Conversation.objects.filter(owner=self.request.user)
        if connection := self.request.query_params.get("connection"):
            qs = qs.filter(connection_id=connection)
        return qs

    def get_serializer_class(self):
        return ConversationDetailSerializer if self.action == "retrieve" else ConversationSerializer

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)

    def get_throttles(self):
        if self.action == "ask":
            self.throttle_scope = "chat"
            return [ScopedRateThrottle()]
        return super().get_throttles()

    @action(detail=True, methods=["post"])
    def ask(self, request, pk=None):
        conversation = self.get_object()
        question = AskSerializer(data=request.data)
        question.is_valid(raise_exception=True)
        content = question.validated_data["content"]
        conn = conversation.connection

        history = _history(conversation)
        user_msg = ChatMessage.objects.create(conversation=conversation, role="user", content=content)
        try:
            target = DbTarget.from_connection(conn)
            reply = assistant.answer(target, content, history, extra_info=conn.extra_info)
        except ValueError as exc:  # p. ej. contraseña que no se puede descifrar
            user_msg.delete()
            raise ValidationError({"detail": str(exc)})
        except Exception:
            user_msg.delete()
            raise

        msg = ChatMessage.objects.create(
            conversation=conversation, role="assistant", content=reply.answer, sql=reply.sql,
            sql_kind=reply.sql_kind, sql_status=reply.sql_status, result=reply.result,
            chart=reply.chart, error=reply.error,
        )
        if reply.sql_status == "executed":
            _log(request.user, conn, conn.name, reply.sql, reply.sql_kind, reply.result)
        if not history:
            conversation.title = content[:60] + ("…" if len(content) > 60 else "")
        conversation.save()  # actualiza updated_at
        return Response({
            "user_message": ChatMessageSerializer(user_msg).data,
            "assistant_message": ChatMessageSerializer(msg).data,
            "title": conversation.title,
        })


@api_view(["POST"])
def execute_message_sql(request, pk):
    """Confirma y ejecuta una sentencia de escritura que la IA dejó pendiente."""
    with transaction.atomic():
        msg = get_object_or_404(
            ChatMessage.objects.select_for_update().select_related("conversation__connection"),
            pk=pk, conversation__owner=request.user, role="assistant",
        )
        if msg.sql_status != ChatMessage.SqlStatus.PENDING:
            raise ValidationError({"detail": "Esta sentencia ya no está pendiente de confirmación."})
        conn = msg.conversation.connection
        try:
            result = external_db.run_query(DbTarget.from_connection(conn), msg.sql, "write")
        except ExternalDbError as exc:
            msg.sql_status, msg.error = ChatMessage.SqlStatus.ERROR, str(exc)
            msg.save(update_fields=["sql_status", "error"])
            _log(request.user, conn, conn.name, msg.sql, "write", error=str(exc))
        else:
            msg.sql_status, msg.result = ChatMessage.SqlStatus.EXECUTED, result
            msg.save(update_fields=["sql_status", "result"])
            _log(request.user, conn, conn.name, msg.sql, "write", result)
            cache.delete(DbTarget.from_connection(conn).cache_key)  # el esquema puede haber cambiado
    return Response(ChatMessageSerializer(msg).data)


@api_view(["POST"])
def cancel_message_sql(request, pk):
    msg = get_object_or_404(ChatMessage, pk=pk, conversation__owner=request.user, sql_status=ChatMessage.SqlStatus.PENDING)
    msg.sql_status = ChatMessage.SqlStatus.CANCELLED
    msg.save(update_fields=["sql_status"])
    return Response(ChatMessageSerializer(msg).data)


# --- Demo (sin registro) -----------------------------------------------------


def _dataset_key(value) -> str:
    key = value or demo.DEFAULT_DATASET
    if key not in demo.DATASETS:
        raise ValidationError({"dataset": "Base de datos de demostración desconocida."})
    return key


@api_view(["GET"])
@permission_classes([AllowAny])
def demo_info(request):
    key = _dataset_key(request.query_params.get("dataset"))
    d = demo.DATASETS[key]
    return Response({
        "key": key, "name": d.name, "description": d.description, "suggestions": d.suggestions,
        "tables": external_db.get_schema(demo.demo_target(key)),
        "datasets": [{"key": x.key, "name": x.name, "icon": x.icon, "description": x.description} for x in demo.DATASETS.values()],
        "upload": {"max_mb": settings.DEMO_UPLOAD_MAX_MB, "questions": settings.DEMO_UPLOAD_QUESTIONS,
                   "questions_left": uploads.questions_left(_client_ident(request)),
                   "ttl_minutes": settings.DEMO_UPLOAD_TTL_MINUTES},
    })


_UPLOAD_GONE = "Tu fichero ha caducado o ya no está disponible. Súbelo de nuevo."


def _client_ident(request) -> str:
    """IP del cliente, la misma que usan los límites de peticiones (respeta NUM_PROXIES)."""
    return ScopedRateThrottle().get_ident(request)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([ScopedRateThrottle])
def demo_upload(request):
    max_bytes = settings.DEMO_UPLOAD_MAX_MB * 1024 * 1024
    try:
        too_big = int(request.META.get("CONTENT_LENGTH") or 0) > max_bytes + 64 * 1024
    except ValueError:
        too_big = False
    if too_big:  # se rechaza antes de leer el cuerpo
        return Response({"detail": f"El fichero supera el máximo de {settings.DEMO_UPLOAD_MAX_MB} MB."}, status=413)
    file = request.FILES.get("file")
    if file is None:
        raise ValidationError({"detail": "Adjunta un fichero CSV, Excel o SQLite."})
    if file.size > max_bytes:
        return Response({"detail": f"El fichero supera el máximo de {settings.DEMO_UPLOAD_MAX_MB} MB."}, status=413)
    try:
        info = uploads.store(file.read(), file.name or "datos.csv", _client_ident(request))
        meta = uploads.get(info["token"])
        tables = external_db.get_schema(uploads.target(info["token"], meta))
    except uploads.UploadError as exc:
        raise ValidationError({"detail": str(exc)}) from exc
    except ExternalDbError as exc:
        raise ValidationError({"detail": f"No he podido leer los datos importados: {exc}"}) from exc
    return Response({**info, "tables": tables}, status=status.HTTP_201_CREATED)


demo_upload.cls.throttle_scope = "demo_upload"


@api_view(["GET"])
@permission_classes([AllowAny])
def demo_upload_info(request, token):
    meta = uploads.get(token)
    if meta is None:
        return Response({"detail": _UPLOAD_GONE}, status=status.HTTP_404_NOT_FOUND)
    tables = external_db.get_schema(uploads.target(token, meta))
    return Response({"token": token, **uploads.public_meta(meta, _client_ident(request)), "tables": tables})


class DemoGlobalThrottle(SimpleRateThrottle):
    """Tope global diario de la demo (protege la cuota gratuita de la IA)."""

    scope = "demo_global"

    def get_cache_key(self, request, view):
        return "throttle_demo_global"


@api_view(["GET"])
@permission_classes([AllowAny])
def app_config(request):
    return Response({"demo_only": settings.DEMO_ONLY, "repo_url": "https://github.com/AlfonsoVN/datachat-ai"})


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    return Response({"ok": True})


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([ScopedRateThrottle, DemoGlobalThrottle])
def demo_ask(request):
    data = DemoAskSerializer(data=request.data)
    data.is_valid(raise_exception=True)
    v = data.validated_data
    token = v.get("upload") or ""
    questions_left = None
    if token:
        meta = uploads.get(token)
        if meta is None:
            return Response({"detail": _UPLOAD_GONE, "code": "upload_gone"}, status=status.HTTP_404_NOT_FOUND)
        ident = _client_ident(request)
        questions_left = uploads.take_question(ident)
        if questions_left is None:
            return Response({
                "detail": f"Ya has usado tus {settings.DEMO_UPLOAD_QUESTIONS} preguntas de hoy con ficheros propios. "
                          "Puedes seguir con las bases de ejemplo o instalar el proyecto para usarlo sin límites.",
                "code": "upload_exhausted",
            }, status=status.HTTP_403_FORBIDDEN)
        target, extra = uploads.target(token, meta), uploads.extra_info(meta)
    else:
        key = _dataset_key(v.get("dataset"))
        target, extra = demo.demo_target(key), demo.DATASETS[key].info
    try:
        reply = assistant.answer(target, v["content"], v["history"], extra_info=extra, allow_write=False)
    except Exception:
        if token:
            uploads.give_back_question(ident)  # si falla la IA, la pregunta no cuenta
        raise
    return Response({
        "role": "assistant", "content": reply.answer, "sql": reply.sql, "sql_kind": reply.sql_kind,
        "sql_status": reply.sql_status, "result": reply.result, "chart": reply.chart, "error": reply.error,
        "questions_left": questions_left,
    })


demo_ask.cls.throttle_scope = "demo"


# --- Administración ----------------------------------------------------------


class AdminUserViewSet(viewsets.ModelViewSet):
    serializer_class = AdminUserSerializer
    permission_classes = [IsAdminUser]

    def get_queryset(self):
        return User.objects.annotate(connection_count=Count("connections")).order_by("-date_joined")

    def perform_destroy(self, instance):
        if instance.pk == self.request.user.pk:
            raise ValidationError({"detail": "No puedes eliminar tu propia cuenta."})
        instance.delete()


@api_view(["GET"])
@permission_classes([IsAdminUser])
def admin_query_logs(request):
    qs = QueryLog.objects.select_related("user")
    if kind := request.query_params.get("kind"):
        qs = qs.filter(kind=kind)
    return Response(QueryLogSerializer(qs[:1000], many=True).data)


@api_view(["GET"])
@permission_classes([IsAdminUser])
def admin_stats(request):
    week_ago = timezone.now() - timedelta(days=7)
    return Response({
        "users": User.objects.count(),
        "connections": Connection.objects.count(),
        "conversations": Conversation.objects.count(),
        "queries_7d": QueryLog.objects.filter(executed_at__gte=week_ago).count(),
        "writes_7d": QueryLog.objects.filter(executed_at__gte=week_ago, kind="write").count(),
        "errors_7d": QueryLog.objects.filter(executed_at__gte=week_ago, success=False).count(),
    })
