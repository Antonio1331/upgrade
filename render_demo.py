"""Create disposable, fictional accounts for the public Render demo."""

import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from django.db import transaction
from apps.demo import seed
from apps.users.models import User


PASSWORD = os.environ.get("DEMO_PASSWORD", "PreviewOnly-2026!")
DEMO_ACCOUNTS = (
    ("superadmin", "demo-owner"),
    ("admin", "demo-admin"),
    ("teacher", "demo-teacher"),
    ("student", "demo-student"),
)


with transaction.atomic():
    if not User.objects.exists():
        seed()

    for role, username in DEMO_ACCOUNTS:
        user = User.objects.filter(role=role).order_by("pk").first()
        if user is None:
            raise RuntimeError(f"Demo seed did not create a {role} account")
        user.username = username
        user.is_active = True
        user.set_password(PASSWORD)
        user.save(update_fields=("username", "is_active", "password"))

print("Public demo accounts are ready.")
