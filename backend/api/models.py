from django.conf import settings
from django.db import models

from . import crypto


class Connection(models.Model):
    """Una base de datos externa del usuario a la que el asistente puede consultar."""

    class DbType(models.TextChoices):
        MYSQL = "mysql", "MySQL / MariaDB"
        POSTGRESQL = "postgresql", "PostgreSQL"
        SQLITE = "sqlite", "SQLite"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="connections")
    name = models.CharField(max_length=100)
    db_type = models.CharField(max_length=20, choices=DbType.choices)
    host = models.CharField(max_length=255, blank=True)
    port = models.PositiveIntegerField(null=True, blank=True)
    database = models.CharField(max_length=500, help_text="Nombre de la BD o ruta del fichero SQLite")
    username = models.CharField(max_length=255, blank=True)
    password_encrypted = models.TextField(blank=True)
    extra_info = models.TextField(
        blank=True, help_text="Contexto de negocio que se le pasa a la IA (qué significa cada tabla, etc.)"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["owner", "name"], name="unique_connection_name_per_owner")]

    def __str__(self):
        return f"{self.name} ({self.owner})"

    @property
    def password(self) -> str:
        return crypto.decrypt(self.password_encrypted)

    @password.setter
    def password(self, value: str) -> None:
        self.password_encrypted = crypto.encrypt(value or "")


class Conversation(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conversations")
    connection = models.ForeignKey(Connection, on_delete=models.CASCADE, related_name="conversations")
    title = models.CharField(max_length=120, default="Nuevo chat")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.title


class ChatMessage(models.Model):
    class Role(models.TextChoices):
        USER = "user"
        ASSISTANT = "assistant"

    class SqlStatus(models.TextChoices):
        NONE = "none"  # Sin SQL
        EXECUTED = "executed"  # Lectura ejecutada automáticamente / escritura confirmada
        PENDING = "pending"  # Escritura a la espera de confirmación del usuario
        CANCELLED = "cancelled"
        ERROR = "error"

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=10, choices=Role.choices)
    content = models.TextField(blank=True)
    sql = models.TextField(blank=True)
    sql_kind = models.CharField(max_length=10, blank=True)  # "read" | "write"
    sql_status = models.CharField(max_length=10, choices=SqlStatus.choices, default=SqlStatus.NONE)
    result = models.JSONField(null=True, blank=True)  # {"columns": [...], "rows": [[...]], ...}
    chart = models.JSONField(null=True, blank=True)  # {"type": "bar", "x": "col", "y": "col"}
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]


class QueryLog(models.Model):
    """Auditoría de todo el SQL ejecutado contra bases de datos de usuarios."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="query_logs")
    connection = models.ForeignKey(Connection, on_delete=models.SET_NULL, null=True, blank=True)
    connection_name = models.CharField(max_length=100)
    sql = models.TextField()
    kind = models.CharField(max_length=10)  # "read" | "write"
    success = models.BooleanField(default=True)
    error = models.TextField(blank=True)
    row_count = models.IntegerField(null=True, blank=True)
    duration_ms = models.IntegerField(null=True, blank=True)
    executed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-executed_at"]
