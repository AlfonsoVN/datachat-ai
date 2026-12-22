from django.conf import settings
from django.contrib import admin
from django.http import FileResponse, Http404
from django.urls import include, path, re_path


def spa_index(request):
    """Devuelve index.html de Angular para cualquier ruta del frontend (/chat/demo, etc.)."""
    if not settings.FRONTEND_DIST:
        raise Http404
    return FileResponse(open(f"{settings.FRONTEND_DIST}/index.html", "rb"), content_type="text/html")


urlpatterns = [path("api/", include("api.urls"))]
if not settings.DEMO_ONLY:
    urlpatterns.append(path("django-admin/", admin.site.urls))
if settings.FRONTEND_DIST:
    urlpatterns.append(re_path(r"^(?!api/|static/).*$", spa_index))
