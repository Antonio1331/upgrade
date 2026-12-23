from django.utils.timezone import localdate, now
import uuid
from django.db import models as m, transaction
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.utils.translation import gettext_lazy as _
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
    request_id = m.UUIDField(null=True, blank=True, unique=True)
    group = m.ForeignKey(Group, on_delete=m.PROTECT, related_name="homeworks")
    lesson = m.ForeignKey(
        Lesson, on_delete=m.SET_NULL, null=True, blank=True, related_name="homeworks"
    )
    teacher = person("teacher", related_name="given_homeworks", null=True, blank=True)
    title = m.CharField(max_length=160, blank=True, default="")
    description = m.TextField(blank=True, default="")
    text = m.TextField(blank=True, default="")
    attachment = m.FileField(upload_to="homework/tasks/", null=True, blank=True)
    deadline = m.DateTimeField()
    created_at = m.DateTimeField(default=now)
    completed = m.ManyToManyField(User, blank=True)

    def save(self, *args, **kwargs):
        if not self.title and self.text:
            self.title = self.text.splitlines()[0][:160]
        if not self.description and self.text:
            self.description = self.text
        if not self.text:
            self.text = self.description or self.title
        if not self.teacher_id and self.group_id:
            self.teacher_id = self.group.teacher_id
        super().save(*args, **kwargs)


class HomeworkSubmission(m.Model):
    class Status(m.TextChoices):
        ASSIGNED = "assigned", _("Выдано")
        SUBMITTED = "submitted", _("Сдано")
        GRADED = "graded", _("Проверено")

    homework = m.ForeignKey(
        Homework, on_delete=m.CASCADE, related_name="submissions"
    )
    student = person("student", related_name="homework_submissions")
    status = m.CharField(
        max_length=12, choices=Status, default=Status.ASSIGNED, db_index=True
    )
    student_comment = m.TextField(blank=True)
    attachment = m.FileField(upload_to="homework/submissions/", null=True, blank=True)
    score = m.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MaxValueValidator(100)]
    )
    teacher_comment = m.TextField(blank=True)
    submitted_at = m.DateTimeField(null=True, blank=True)
    graded_at = m.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["homework", "student"], name="unique_homework_submission"
            )
        ]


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


class LessonRating(m.Model):
    lesson = m.ForeignKey(Lesson, on_delete=m.CASCADE, related_name="ratings")
    teacher = person("teacher", related_name="lesson_ratings")
    stars = m.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = m.TextField(blank=True)
    created_at = m.DateTimeField(auto_now_add=True, db_index=True)


class LessonRatingVote(m.Model):
    lesson = m.ForeignKey(Lesson, on_delete=m.CASCADE, related_name="rating_votes")
    student = person("student", related_name="lesson_rating_votes")
    created_at = m.DateTimeField(default=now)

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["lesson", "student"], name="unique_lesson_rating_vote"
            )
        ]


class Certificate(m.Model):
    code = m.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    student = person("student")
    level = m.CharField(max_length=80)
    issued = m.DateField(auto_now_add=True)
