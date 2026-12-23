from django.db import models as m
from django.core.exceptions import ValidationError


class Payment(m.Model):
    request_id = m.UUIDField(null=True, blank=True, unique=True)
    student = m.ForeignKey(
        "users.User", on_delete=m.PROTECT, limit_choices_to={"role": "student"}
    )
    amount = m.PositiveBigIntegerField()
    method = m.CharField(
        max_length=15,
        choices=[(x, x) for x in ("cash", "Uzcard/Humo", "Payme", "Click", "transfer")],
    )
    date = m.DateField(db_index=True)

    def clean(self):
        if not self.amount or self.amount <= 0:
            raise ValidationError("invalid")

    class Meta:
        constraints = [
            m.CheckConstraint(condition=m.Q(amount__gt=0), name="positive_payment")
        ]
        indexes = [m.Index(fields=["student", "date"])]
