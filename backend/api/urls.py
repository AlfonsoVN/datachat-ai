from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from . import views

router = DefaultRouter()
router.register("connections", views.ConnectionViewSet, basename="connection")
router.register("conversations", views.ConversationViewSet, basename="conversation")
router.register("admin/users", views.AdminUserViewSet, basename="admin-user")

urlpatterns = [
    path("auth/register/", views.register, name="register"),
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("auth/logout/", views.logout, name="logout"),
    path("auth/me/", views.me, name="me"),
    path("messages/<int:pk>/execute/", views.execute_message_sql, name="message_execute"),
    path("messages/<int:pk>/cancel/", views.cancel_message_sql, name="message_cancel"),
    path("demo/", views.demo_info, name="demo_info"),
    path("demo/ask/", views.demo_ask, name="demo_ask"),
    path("admin/query-logs/", views.admin_query_logs, name="admin_query_logs"),
    path("admin/stats/", views.admin_stats, name="admin_stats"),
    path("", include(router.urls)),
]
