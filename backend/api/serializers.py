from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .external_db import DEFAULT_PORTS, ExternalDbError, resolve_sqlite_path
from .models import ChatMessage, Connection, Conversation, QueryLog

User = get_user_model()


# --- Usuarios ----------------------------------------------------------------


class MeSerializer(serializers.ModelSerializer):
    is_admin = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "email", "first_name", "last_name", "is_admin", "date_joined"]
        read_only_fields = ["id", "email", "is_admin", "date_joined"]

    def get_is_admin(self, user):
        return user.is_staff or user.is_superuser


class RegisterSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(username__iexact=value).exists() or User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Ya existe una cuenta con este correo.")
        return value

    def validate(self, attrs):
        validate_password(attrs["password"], User(username=attrs["email"], email=attrs["email"], first_name=attrs["first_name"]))
        return attrs

    def create(self, data):
        return User.objects.create_user(
            username=data["email"], email=data["email"], password=data["password"],
            first_name=data["first_name"], last_name=data.get("last_name", ""),
        )


class AdminUserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    is_admin = serializers.BooleanField(source="is_staff", required=False)
    connection_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = User
        fields = ["id", "email", "first_name", "last_name", "is_admin", "is_active",
                  "date_joined", "last_login", "connection_count", "password"]
        read_only_fields = ["id", "date_joined", "last_login"]

    def validate_email(self, value):
        value = value.strip().lower()
        qs = User.objects.filter(username__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Ya existe una cuenta con este correo.")
        return value

    def validate(self, attrs):
        if not self.instance and not attrs.get("password"):
            raise serializers.ValidationError({"password": "La contraseña es obligatoria."})
        if attrs.get("password"):
            validate_password(attrs["password"])
        request = self.context["request"]
        if self.instance and self.instance.pk == request.user.pk:
            if attrs.get("is_staff") is False or attrs.get("is_active") is False:
                raise serializers.ValidationError("No puedes quitarte el rol de admin ni desactivar tu propia cuenta.")
        return attrs

    def create(self, data):
        password = data.pop("password")
        is_admin = data.pop("is_staff", False)
        user = User.objects.create_user(username=data["email"], password=password, is_staff=is_admin, is_superuser=is_admin, **data)
        return user

    def update(self, user, data):
        password = data.pop("password", None)
        if "is_staff" in data:
            user.is_superuser = data["is_staff"]
        if "email" in data:
            user.username = data["email"]
        for key, value in data.items():
            setattr(user, key, value)
        if password:
            user.set_password(password)
        user.save()
        return user


# --- Conexiones --------------------------------------------------------------


class ConnectionParamsSerializer(serializers.Serializer):
    """Parámetros de conexión (para probar una conexión sin guardarla)."""

    db_type = serializers.ChoiceField(choices=Connection.DbType.choices)
    host = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    port = serializers.IntegerField(min_value=1, max_value=65535, required=False, allow_null=True, default=None)
    database = serializers.CharField(max_length=500)
    username = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    password = serializers.CharField(max_length=500, required=False, allow_blank=True, default="", trim_whitespace=False)
    connection_id = serializers.IntegerField(required=False, allow_null=True, default=None)

    def validate(self, attrs):
        return validate_connection_params(attrs)


def validate_connection_params(attrs: dict) -> dict:
    db_type = attrs.get("db_type")
    if db_type == Connection.DbType.SQLITE:
        try:
            resolve_sqlite_path(attrs.get("database", ""))
        except ExternalDbError as exc:
            raise serializers.ValidationError({"database": str(exc)})
        attrs["host"], attrs["port"], attrs["username"] = "", None, ""
    else:
        if not attrs.get("host"):
            raise serializers.ValidationError({"host": "El host es obligatorio."})
        if not attrs.get("port"):
            attrs["port"] = DEFAULT_PORTS.get(db_type)
    return attrs


class ConnectionSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, allow_blank=True, trim_whitespace=False)
    has_password = serializers.SerializerMethodField()
    conversation_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Connection
        fields = ["id", "name", "db_type", "host", "port", "database", "username", "password",
                  "has_password", "extra_info", "conversation_count", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_has_password(self, obj):
        return bool(obj.password_encrypted)

    def validate_name(self, value):
        value = value.strip()
        owner = self.context["request"].user
        qs = Connection.objects.filter(owner=owner, name__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Ya tienes una conexión con este nombre.")
        return value

    def validate(self, attrs):
        merged = {
            "db_type": attrs.get("db_type", getattr(self.instance, "db_type", None)),
            "host": attrs.get("host", getattr(self.instance, "host", "")),
            "port": attrs.get("port", getattr(self.instance, "port", None)),
            "database": attrs.get("database", getattr(self.instance, "database", "")),
            "username": attrs.get("username", getattr(self.instance, "username", "")),
        }
        merged = validate_connection_params(merged)
        attrs.update(merged)
        return attrs

    def create(self, data):
        password = data.pop("password", "")
        conn = Connection(owner=self.context["request"].user, **data)
        conn.password = password
        conn.save()
        return conn

    def update(self, conn, data):
        password = data.pop("password", None)
        for key, value in data.items():
            setattr(conn, key, value)
        if password:  # Vacío = mantener la contraseña actual
            conn.password = password
        conn.save()
        return conn


# --- Chat --------------------------------------------------------------------


class ChatMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChatMessage
        fields = ["id", "role", "content", "sql", "sql_kind", "sql_status", "result", "chart", "error", "created_at"]


class ConversationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Conversation
        fields = ["id", "connection", "title", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_connection(self, conn):
        if conn.owner_id != self.context["request"].user.id:
            raise serializers.ValidationError("Conexión no encontrada.")
        return conn


class ConversationDetailSerializer(ConversationSerializer):
    messages = ChatMessageSerializer(many=True, read_only=True)

    class Meta(ConversationSerializer.Meta):
        fields = ConversationSerializer.Meta.fields + ["messages"]


class AskSerializer(serializers.Serializer):
    content = serializers.CharField(max_length=4000, trim_whitespace=True)


class DemoHistoryItem(serializers.Serializer):
    role = serializers.ChoiceField(choices=["user", "assistant"])
    content = serializers.CharField(max_length=6000, allow_blank=True)
    sql = serializers.CharField(max_length=6000, required=False, allow_blank=True, default="")
    sql_status = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")


class DemoAskSerializer(AskSerializer):
    history = DemoHistoryItem(many=True, required=False, default=list)
    dataset = serializers.CharField(max_length=30, required=False, allow_blank=True, default="")
    upload = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")

    def validate_history(self, value):
        return value[-12:]


# --- Admin -------------------------------------------------------------------


class QueryLogSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source="user.email", read_only=True, default=None)

    class Meta:
        model = QueryLog
        fields = ["id", "user_email", "connection_name", "sql", "kind", "success", "error",
                  "row_count", "duration_ms", "executed_at"]
