from pathlib import Path

from django.conf import settings
from django.http import FileResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET


FRONTEND_DIR = Path(settings.BASE_DIR).parent / "frontend"


@require_GET
@ensure_csrf_cookie
def frontend_index(request):
    """Отдать статический интерфейс приложения и установить CSRF-cookie."""
    return FileResponse(
        open(FRONTEND_DIR / "index.html", "rb"),
        content_type="text/html; charset=utf-8",
    )


@require_GET
def health(request):
    """Проверка доступности приложения и базы данных."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse(
            {"status": "error", "service": "weartrack", "database": "unavailable"},
            status=503,
        )
    return JsonResponse(
        {"status": "ok", "service": "weartrack", "database": "ok"}
    )
