from django.conf import settings
from django.db import models as m
from django.utils.translation import gettext_lazy as _


class Notification(m.Model):
    class Category(m.TextChoices):
        PAYMENT = "payment", _("To‘lov")
        LESSON = "lesson", _("Dars")
        HOMEWORK = "homework", _("Uy vazifasi")
        RATING = "rating", _("Reyting")
        CRM = "crm", _("CRM")
        SYSTEM = "system", _("Tizim")

    recipient = m.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=m.CASCADE,
        related_name="notifications",
    )
    title = m.CharField(max_length=160)
    body = m.TextField()
    category = m.CharField(
        max_length=20, choices=Category, default=Category.SYSTEM, db_index=True
    )
    action_url = m.CharField(max_length=255, blank=True)
    is_read = m.BooleanField(default=False, db_index=True)
    deduplication_key = m.CharField(
        max_length=180, null=True, blank=True, db_index=True
    )
    created_at = m.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            m.UniqueConstraint(
                fields=["recipient", "deduplication_key"],
                condition=m.Q(deduplication_key__isnull=False),
                name="unique_notification_dedup",
            )
        ]

    def __str__(self):
        return f"{self.recipient_id}: {self.title}"


class PushSubscription(m.Model):
    user = m.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=m.CASCADE,
        related_name="push_subscriptions",
    )
    endpoint = m.CharField(max_length=500, unique=True)
    p256dh = m.CharField(max_length=255)
    auth = m.CharField(max_length=255)
    user_agent = m.CharField(max_length=255, blank=True)
    is_active = m.BooleanField(default=True, db_index=True)
    created_at = m.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Push({self.user_id})"
