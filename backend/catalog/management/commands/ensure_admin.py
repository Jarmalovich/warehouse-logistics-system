"""Идемпотентное создание суперпользователя из переменных окружения."""

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from accounts.roles import ROLE_ADMIN, assign_role, ensure_role_groups


class Command(BaseCommand):
    help = "Создаёт суперпользователя из DJANGO_SUPERUSER_* переменных, если его ещё нет."

    def handle(self, *args, **options):
        username = os.getenv("DJANGO_SUPERUSER_USERNAME", "").strip()
        password = os.getenv("DJANGO_SUPERUSER_PASSWORD", "")
        email = os.getenv("DJANGO_SUPERUSER_EMAIL", "").strip()
        if not username or not password:
            self.stdout.write(
                "DJANGO_SUPERUSER_USERNAME/PASSWORD не заданы — администратор не создаётся."
            )
            return
        user_model = get_user_model()
        ensure_role_groups()
        if user_model.objects.filter(username=username).exists():
            user = user_model.objects.get(username=username)
            if user.is_superuser:
                assign_role(user, ROLE_ADMIN)
            self.stdout.write(f"Пользователь {username} уже существует — пропускаю.")
            return
        user = user_model.objects.create_superuser(
            username=username,
            email=email,
            password=password,
        )
        assign_role(user, ROLE_ADMIN)
        self.stdout.write(self.style.SUCCESS(f"Создан суперпользователь {username}."))
