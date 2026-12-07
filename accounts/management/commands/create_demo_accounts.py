"""Create persistent local-only demo accounts."""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User


class Command(BaseCommand):
    help = "Create local-only admin/admin and user/user demo accounts."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo accounts can only be created when DJANGO_DEBUG=True.")

        accounts = (
            {
                "username": "admin",
                "password": "admin",
                "email": "admin@demo.local",
                "role": User.Role.ADMIN,
                "is_staff": True,
                "is_superuser": True,
            },
            {
                "username": "user",
                "password": "user",
                "email": "user@demo.local",
                "role": User.Role.EMPLOYEE,
                "is_staff": False,
                "is_superuser": False,
            },
        )

        for account_data in accounts:
            username = account_data["username"]
            password = account_data["password"]
            defaults = {
                key: value for key, value in account_data.items() if key != "password"
            }
            with transaction.atomic():
                user, created = User.objects.get_or_create(
                    username=username,
                    defaults={
                        **defaults,
                        "is_active": True,
                        "is_demo_account": True,
                        "must_change_password": True,
                    },
                )
                if created:
                    user.set_password(password)
                    user.save(update_fields=["password"])
                    self.stdout.write(self.style.SUCCESS(f"Created demo account: {username}"))
                else:
                    self.stdout.write(f"Account already exists; left unchanged: {username}")
