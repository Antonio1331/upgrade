from django.utils.timezone import localdate
from django.db import models as m
from django.core.exceptions import ValidationError


class Lead(m.Model):
    request_id = m.UUIDField(null=True, blank=True, unique=True)
    created = m.DateField(default=localdate)
    name = m.CharField(max_length=120)
    phone = m.CharField(max_length=32)
    source = m.CharField(
        max_length=15,
        choices=[(x, x) for x in ("Instagram", "Telegram", "call", "walk")],
    )
    status = m.CharField(
        max_length=10,
        default="new",
        choices=[(x, x) for x in ("new", "booked", "attended", "paid", "lost")],
        db_index=True,
    )
    reason = m.TextField(blank=True)
    student = m.OneToOneField("users.User", on_delete=m.PROTECT, null=True, blank=True)

    def clean(self):
        if self.status == "lost" and not self.reason.strip():
            raise ValidationError("reason")
        if (self.status == "paid") != bool(self.student_id):
            raise ValidationError("invalid")


class TrialLesson(m.Model):
    lead = m.OneToOneField(Lead, on_delete=m.PROTECT)
    start = m.DateTimeField(db_index=True)
    price = m.PositiveIntegerField(default=0)


class AdminTask(m.Model):
    lead = m.ForeignKey(Lead, on_delete=m.CASCADE)
    kind = m.CharField(max_length=10)
    due = m.DateTimeField(db_index=True)
    done = m.BooleanField(default=False)

    class Meta:
        constraints = [m.UniqueConstraint(fields=["lead", "kind"], name="unique_task")]
