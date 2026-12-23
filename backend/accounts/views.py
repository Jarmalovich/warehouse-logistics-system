"""Сессионная аутентификация для интерфейса WareTrack."""

import json

from django.contrib.auth import authenticate, login, logout
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .roles import get_user_role_code, user_payload


def _read_json(request):
    try:
        return json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError, TypeError):
        return None


@require_GET
@ensure_csrf_cookie
@never_cache
def me(request):
    """Состояние входа; анонимный запрос получает 200 и authenticated=false."""
    if not request.user.is_authenticated:
        return JsonResponse({"authenticated": False})
    return JsonResponse(user_payload(request.user))


@require_POST
@csrf_protect
@never_cache
def login_view(request):
    data = _read_json(request)
    if not isinstance(data, dict):
        return JsonResponse({"detail": "Ожидается JSON-объект."}, status=400)

    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    if not username or not password:
        return JsonResponse({"detail": "Введите логин и пароль."}, status=400)

    user = authenticate(request, username=username, password=password)
    if user is None:
        return JsonResponse({"detail": "Неверный логин или пароль."}, status=401)
    if get_user_role_code(user) is None:
        return JsonResponse(
            {"detail": "Учётной записи не назначена роль WareTrack."},
            status=403,
        )

    login(request, user)
    return JsonResponse(user_payload(user))


@require_POST
@csrf_protect
@never_cache
def logout_view(request):
    logout(request)
    return JsonResponse({"authenticated": False})
