from django.utils.timezone import localdate
import uuid
from django.db import models as m, transaction
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from apps.users.models import User


def person(role, **kw):
    return m.ForeignKey(
        User, on_delete=m.PROTECT, limit_choices_to={"role": role}, **kw
    )


def score():
    return m.PositiveSmallIntegerField(validators=[MaxValueValidator(100)])


class Group(m.Model):
    created = m.DateField(default=localdate)
    name = m.CharField(max_length=80, unique=True)
    language = m.CharField(max_length=2, choices=[("en", "English"), ("ru", "Русский")])
    teacher = person("teacher", related_name="courses")
    plan = m.CharField(
        max_length=10, choices=[("monthly", "monthly"), ("package", "package")]
    )
    price = m.PositiveIntegerField(validators=[MinValueValidator(1)])
    size = m.PositiveSmallIntegerField(default=12, validators=[MinValueValidator(1)])
    wage = m.PositiveIntegerField(default=100000)

    def __str__(self):
        return self.name


class Enrollment(m.Model):
    student = person("student", related_name="enrollments")
    group = m.ForeignKey(Group, on_delete=m.PROTECT, related_name="members")
    start = m.DateField()
    end = m.DateField(null=True, blank=True)
    quote = m.PositiveIntegerField()

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["student"], condition=m.Q(end=None), name="one_active"
            )
        ]


class Room(m.Model):
    name = m.CharField(max_length=50, unique=True)

    def __str__(self):
        return self.name


class Lesson(m.Model):
    group = m.ForeignKey(Group, on_delete=m.PROTECT, related_name="lessons")
    room = m.ForeignKey(Room, on_delete=m.PROTECT)
    start = m.DateTimeField(db_index=True)
    end = m.DateTimeField()
    original_teacher = person("teacher", related_name="planned")
    actual_teacher = person("teacher", related_name="assigned")
    done = m.BooleanField(default=False)
    earned = m.PositiveIntegerField(default=0)

    class Meta:
        indexes = [
            m.Index(fields=[x, "start"]) for x in ("room", "actual_teacher", "group")
        ]
        constraints = [
            m.CheckConstraint(
                condition=m.Q(end__gt=m.F("start")), name="positive_duration"
            )
        ]

    def clean(self):
        if not self.start or not self.end or self.start >= self.end:
            raise ValidationError("timeError")
        overlaps = Lesson.objects.exclude(pk=self.pk).filter(
            start__lt=self.end, end__gt=self.start
        )
        if overlaps.filter(
            m.Q(room_id=self.room_id)
            | m.Q(actual_teacher_id=self.actual_teacher_id)
            | m.Q(group_id=self.group_id)
        ).exists():
            raise ValidationError("conflict")

    @transaction.atomic
    def save(self, *a, **kw):
        self.full_clean()
        super().save(*a, **kw)


class Attendance(m.Model):
    lesson = m.ForeignKey(Lesson, on_delete=m.PROTECT)
    student = person("student")
    present = m.BooleanField(default=True)
    grade = score()
    charge = m.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            m.UniqueConstraint(fields=["lesson", "student"], name="unique_grade")
        ]


class Homework(m.Model):
    group = m.ForeignKey(Group, on_delete=m.PROTECT)
    text = m.TextField()
    deadline = m.DateField()
    completed = m.ManyToManyField(User, blank=True)


class MockTestResult(m.Model):
    student = person("student")
    group = m.ForeignKey(Group, on_delete=m.PROTECT)
    date = m.DateField(db_index=True)
    speaking = score()
    listening = score()
    reading = score()
    writing = score()

    @property
    def overall(self):
        return (self.speaking + self.listening + self.reading + self.writing) / 4


class Review(m.Model):
    teacher = person("teacher", related_name="reviews")
    month = m.DateField(db_index=True)
    stars = m.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = m.TextField(blank=True)


class Certificate(m.Model):
    code = m.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    student = person("student")
    level = m.CharField(max_length=80)
    issued = m.DateField(auto_now_add=True)
