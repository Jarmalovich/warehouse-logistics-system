from django.db import migrations


ROLE_NAMES = ("Администратор", "Кладовщик", "Менеджер")


def create_roles(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    User = apps.get_model("auth", "User")
    admin_group, _ = Group.objects.get_or_create(name="Администратор")
    for name in ROLE_NAMES[1:]:
        Group.objects.get_or_create(name=name)
    for user in User.objects.filter(is_superuser=True):
        user.groups.add(admin_group)


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [
        migrations.RunPython(create_roles, migrations.RunPython.noop),
    ]
