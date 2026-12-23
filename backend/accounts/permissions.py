from rest_framework.permissions import BasePermission

from .roles import ROLE_ADMIN, ROLE_STOREKEEPER, get_user_role_code


class HasWareTrackRole(BasePermission):
    """Доступ только вошедшему пользователю с назначенной ролью."""

    message = "Требуется вход в систему и назначенная роль WareTrack."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and get_user_role_code(request.user) is not None
        )


class CanManageDocuments(BasePermission):
    """Создание, проведение, отмена и удаление документов."""

    message = "Работа с документами доступна администратору и кладовщику."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and get_user_role_code(request.user) in (ROLE_ADMIN, ROLE_STOREKEEPER)
        )
