from django.contrib.auth.models import AbstractUser
from django.db import models as m
from django.core.validators import MaxValueValidator


class User(AbstractUser):
    class Role(m.TextChoices):
        SUPER = "superadmin"
        ADMIN = "admin"
        TEACHER = "teacher"
        STUDENT = "student"

    role = m.CharField(max_length=12, choices=Role, default=Role.STUDENT, db_index=True)
    phone = m.CharField(max_length=30, blank=True)
    avatar = m.PositiveIntegerField(default=0)
    balance = m.BigIntegerField(default=0)
    discount = m.PositiveSmallIntegerField(
        default=0, validators=[MaxValueValidator(100)]
    )
    due = m.DateField(null=True, blank=True, db_index=True)
    voted_month = m.DateField(null=True, blank=True)
    rating = m.DecimalField(max_digits=4, decimal_places=2, default=0)
    rating_count = m.PositiveIntegerField(default=0)
    score = m.DecimalField(max_digits=5, decimal_places=2, default=0)

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = self.Role.SUPER
        super().save(*args, **kwargs)

    def __str__(self):
        return self.get_full_name() or self.username
