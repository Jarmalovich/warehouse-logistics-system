"""Роли WareTrack поверх стандартных групп Django."""

from django.contrib.auth.models import Group

ROLE_ADMIN = "admin"
ROLE_STOREKEEPER = "storekeeper"
ROLE_MANAGER = "manager"

ROLE_GROUPS = {
    ROLE_ADMIN: "Администратор",
    ROLE_STOREKEEPER: "Кладовщик",
    ROLE_MANAGER: "Менеджер",
}

ROLE_DISPLAY = {
    ROLE_ADMIN: "Администратор",
    ROLE_STOREKEEPER: "Кладовщик",
    ROLE_MANAGER: "Менеджер",
}

# Если пользователь состоит сразу в нескольких группах, выбирается старшая роль.
ROLE_PRECEDENCE = (ROLE_ADMIN, ROLE_STOREKEEPER, ROLE_MANAGER)


def ensure_role_groups():
    """Создать заготовленные роли-группы. Возвращает словарь код → Group."""
    groups = {}
    for code, name in ROLE_GROUPS.items():
        group, _ = Group.objects.get_or_create(name=name)
        groups[code] = group
    return groups


def assign_role(user, role_code):
    """Добавить пользователю группу роли."""
    if role_code not in ROLE_GROUPS:
        raise ValueError(f"Неизвестная роль: {role_code}")
    group, _ = Group.objects.get_or_create(name=ROLE_GROUPS[role_code])
    user.groups.add(group)
    return group


def get_user_role_code(user):
    """Вернуть код роли пользователя или None, если роль не назначена."""
    if not getattr(user, "is_authenticated", False):
        return None
    if user.is_superuser:
        return ROLE_ADMIN

    names = set(user.groups.values_list("name", flat=True))
    for role_code in ROLE_PRECEDENCE:
        if ROLE_GROUPS[role_code] in names:
            return role_code
    return None


def get_role_display(role_code):
    return ROLE_DISPLAY.get(role_code)


def get_user_permissions(user):
    """Права для интерфейса и API, вычисленные из роли."""
    role_code = get_user_role_code(user)
    return {
        "manage_documents": role_code in (ROLE_ADMIN, ROLE_STOREKEEPER),
        "manage_references": role_code == ROLE_ADMIN,
        "open_admin": bool(getattr(user, "is_staff", False)),
    }


def user_payload(user):
    """JSON-представление текущего пользователя для frontend."""
    role_code = get_user_role_code(user)
    return {
        "authenticated": True,
        "id": user.pk,
        "username": user.get_username(),
        "full_name": user.get_full_name() or user.get_username(),
        "role": role_code,
        "role_display": get_role_display(role_code) or "Роль не назначена",
        "permissions": get_user_permissions(user),
    }
