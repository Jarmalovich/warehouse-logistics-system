"""Идемпотентно создаёт демо-пользователей для ролей кладовщика и менеджера."""

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from accounts.roles import (
    ROLE_MANAGER,
    ROLE_STOREKEEPER,
    assign_role,
    ensure_role_groups,
)


DEMO_USERS = (
    ("storekeeper", ROLE_STOREKEEPER, "WEARTRACK_STOREKEEPER_PASSWORD", "Кладовщик"),
    ("manager", ROLE_MANAGER, "WEARTRACK_MANAGER_PASSWORD", "Менеджер"),
)


class Command(BaseCommand):
    help = (
        "Создаёт демо-пользователей storekeeper и manager из переменных "
        "WEARTRACK_STOREKEEPER_PASSWORD и WEARTRACK_MANAGER_PASSWORD."
    )

    def handle(self, *args, **options):
        ensure_role_groups()
        user_model = get_user_model()
        for username, role_code, env_name, display_name in DEMO_USERS:
            password = os.getenv(env_name, "")
            if not password:
                self.stdout.write(
                    self.style.WARNING(
                        f"{env_name} не задан — пользователь {username} не создаётся."
                    )
                )
                continue
            user = user_model.objects.filter(username=username).first()
            if user is None:
                user = user_model(username=username, email=f"{username}@localhost")
                user.set_unusable_password()
                user.first_name = display_name
                user.save()
                user.set_password(password)
                user.save(update_fields=["password"])
                self.stdout.write(
                    self.style.SUCCESS(f"Создан пользователь {username} ({display_name}).")
                )
            else:
                self.stdout.write(
                    f"Пользователь {username} уже существует — пароль не меняю."
                )
            assign_role(user, role_code)
