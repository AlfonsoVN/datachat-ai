from django.contrib import admin

from .models import ChatMessage, Connection, Conversation, QueryLog


@admin.register(Connection)
class ConnectionAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "db_type", "host", "database", "created_at")
    list_filter = ("db_type",)
    search_fields = ("name", "owner__email", "host", "database")
    exclude = ("password_encrypted",)


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "connection", "updated_at")


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ("conversation", "role", "sql_status", "created_at")
    list_filter = ("role", "sql_status")


@admin.register(QueryLog)
class QueryLogAdmin(admin.ModelAdmin):
    list_display = ("executed_at", "user", "connection_name", "kind", "success", "row_count", "duration_ms")
    list_filter = ("kind", "success")
    search_fields = ("sql", "connection_name", "user__email")
