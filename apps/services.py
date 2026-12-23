from datetime import timedelta, datetime, date
from calendar import monthrange
from bisect import bisect_left, bisect_right
from collections import defaultdict
from decimal import Decimal
from io import BytesIO
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Q
from django.forms.models import model_to_dict
from django.utils import timezone as tz
from django.utils.translation import gettext as _
from apps.users.models import User
from apps.audit.models import AuditLog
from apps.academics.models import (
    Group,
    Enrollment,
    Lesson,
    Attendance,
    Homework,
    HomeworkSubmission,
    Review,
    LessonRating,
    LessonRatingVote,
    Certificate,
    Room,
    MockTestResult,
)
from apps.finance.models import Payment
from apps.crm.models import Lead, AdminTask, TrialLesson
from apps.notifications.models import Notification
from apps.notifications.services import notify_admins, notify_user


def store(obj):
    obj.full_clean()
    obj.save()
    return obj


def log(actor, action, obj, old, new):
    AuditLog.objects.create(
        actor=actor,
        action=action,
        target=f"{obj.__class__.__name__} #{obj.pk}",
        old=old,
        new=new,
    )


def times(value):
    dt_val = datetime.fromisoformat(value)
    if tz.is_naive(dt_val):
        return tz.make_aware(dt_val)
    return dt_val


def recalculate_teacher_rating(teacher):
    C = 5
    center_avg = LessonRating.objects.aggregate(avg=Avg("stars"))["avg"]
    m = float(center_avg) if center_avg is not None else 4.0
    agg = LessonRating.objects.filter(teacher=teacher).aggregate(
        v=Count("id"), avg=Avg("stars")
    )
    v = agg["v"] or 0
    if v > 0:
        r = float(agg["avg"] or 0)
        bayes = (v * r + C * m) / (v + C)
        att = Attendance.objects.filter(lesson__actual_teacher=teacher).aggregate(
            total=Count("id"), present=Count("id", filter=Q(present=True))
        )
        att_score = 5.0 * (att["present"] / att["total"]) if att["total"] else 4.0
        final = round(0.70 * bayes + 0.30 * att_score, 2)
        teacher.rating = Decimal(str(final))
        teacher.rating_count = v
    else:
        rev = Review.objects.filter(teacher=teacher).aggregate(
            v=Count("id"), avg=Avg("stars")
        )
        rv = rev["v"] or 0
        if rv > 0:
            rev_center = Review.objects.aggregate(avg=Avg("stars"))["avg"] or 4.0
            bayes = (rv * float(rev["avg"] or 0) + C * float(rev_center)) / (rv + C)
            teacher.rating = Decimal(str(round(bayes, 2)))
            teacher.rating_count = rv
        else:
            teacher.rating = Decimal("0.00")
            teacher.rating_count = 0
    teacher.save(update_fields=["rating", "rating_count"])
    return teacher.rating


def recalculate_student_score(student):
    att_vals = list(
        Attendance.objects.filter(student=student, grade__gt=0).values_list(
            "grade", flat=True
        )
    )
    hw_vals = list(
        HomeworkSubmission.objects.filter(
            student=student, status=HomeworkSubmission.Status.GRADED, score__isnull=False
        ).values_list("score", flat=True)
    )
    all_vals = att_vals + hw_vals
    avg = sum(all_vals) / len(all_vals) if all_vals else 0.0
    student.score = Decimal(str(round(avg, 2)))
    student.save(update_fields=["score"])
    return student.score


def month_end(day):
    return day.replace(day=monthrange(day.year, day.month)[1])


def cost(group, day, discount):
    price = (group.price * (100 - discount) + 50) // 100
    if group.plan == "package":
        return price, group.size, group.size
    slots = group.lessons.filter(
        start__date__range=(day.replace(day=1), month_end(day))
    )
    count = slots.count() or group.size
    left = (
        slots.filter(start__date__gte=day, done=False).count()
        if slots.exists()
        else count
    )
    return (price * left + count // 2) // count, count, left


def refresh(student):
    active = student.enrollments.filter(end=None).select_related("group").first()
    if not active:
        return
    day = tz.localdate()
    group = active.group
    if student.balance < 0:
        student.due = min(student.due or day, day)
    else:
        available = student.balance
        due = None
        schedule = list(
            group.lessons.order_by("start").values_list("start", "done")
        )
        starts = [start for start, _ in schedule]
        monthly_starts = defaultdict(list)
        for start in starts:
            local_day = tz.localdate(start)
            monthly_starts[(local_day.year, local_day.month)].append(start)
        future = [
            start
            for start, done in schedule
            if not done and tz.localdate(start) >= active.start
        ]
        price = (group.price * (100 - student.discount) + 50) // 100
        for start in future:
            d = tz.localdate(start)
            if group.plan == "monthly":
                month_slots = monthly_starts[(d.year, d.month)]
                count = len(month_slots) or group.size
                index = len(month_slots) - bisect_right(month_slots, start)
            else:
                count = group.size
                index = bisect_left(starts, start) % count
            charge = ((index + 1) * price + count // 2) // count - (
                index * price + count // 2
            ) // count
            available -= charge
            if available < 0:
                due = d
                break
        student.due = due or (
            day if not student.balance else month_end(day) + timedelta(days=1)
        )
    student.save(update_fields=["balance", "discount", "due"])


def unit_price(group, day, discount, lesson):
    price = (group.price * (100 - discount) + 50) // 100
    if group.plan == "monthly":
        slots = group.lessons.filter(
            start__date__range=(day.replace(day=1), month_end(day))
        )
        count = slots.count() or group.size
        index = slots.filter(start__gt=lesson.start).count()
    else:
        count = group.size
        index = group.lessons.filter(start__lt=lesson.start).count() % count
    return ((index + 1) * price + count // 2) // count - (
        index * price + count // 2
    ) // count


@transaction.atomic
def transfer(actor, student, group):
    today = tz.localdate()
    old = student.enrollments.filter(end=None).first()
    if old:
        if old.group == group:
            raise ValidationError("invalid")
        old.end = today
        old.save()
    quote = cost(group, today, student.discount)[0]
    new = store(Enrollment(student=student, group=group, start=today, quote=quote))
    refresh(student)
    log(
        actor,
        "move",
        student,
        {"group": old.group_id if old else None},
        model_to_dict(new),
    )


@transaction.atomic
def substitute(actor, lesson, teacher):
    if lesson.done:
        raise ValidationError("invalid")
    prev = lesson.actual_teacher_id
    lesson.actual_teacher = teacher
    lesson.save()
    log(actor, "substitute", lesson, prev, teacher.pk)
    if prev != teacher.pk:
        local_start = tz.localtime(lesson.start).strftime("%d.%m %H:%M")
        notify_user(
            teacher,
            _("Назначена замена"),
            _("Вы назначены на урок группы %(group)s (%(dt)s)")
            % {"group": lesson.group.name, "dt": local_start},
            category=Notification.Category.LESSON,
            action_url="#schedule",
        )
        for enr in Enrollment.objects.filter(
            group=lesson.group, end=None, student__is_active=True
        ).select_related("student"):
            notify_user(
                enr.student,
                _("Замена преподавателя"),
                _("Сегодняшний урок группы %(group)s проведёт %(teacher)s")
                % {"group": lesson.group.name, "teacher": str(teacher)},
                category=Notification.Category.LESSON,
                action_url="#schedule",
            )


@transaction.atomic
def payment(actor, student, p, existing=None, remove=False):
    request_id = p.get("request_id") or None
    if existing is None and request_id:
        duplicate = Payment.objects.filter(request_id=request_id).first()
        if duplicate:
            if duplicate.student_id != student.pk:
                raise ValidationError("invalid")
            return duplicate
    before = model_to_dict(existing) if existing else None
    obj = existing or Payment(
        student=student, date=tz.localdate(), request_id=request_id
    )
    student.balance -= obj.amount or 0
    if remove:
        log(actor, "remove", obj, before, None)
        obj.delete()
    else:
        obj.method = p["method"]
        obj.amount = int(p["amount"])
        try:
            with transaction.atomic():
                store(obj)
        except IntegrityError:
            duplicate = (
                Payment.objects.filter(request_id=request_id).first()
                if request_id
                else None
            )
            if duplicate and duplicate.student_id == student.pk:
                return duplicate
            raise
        student.balance += obj.amount
        log(actor, "payment", obj, before, model_to_dict(obj))
    student.save(update_fields=["balance"])
    refresh(student)
    if not remove:
        notify_user(
            student,
            _("Поступила оплата"),
            _("Получен платёж: %(amount)s сум") % {"amount": obj.amount},
            category=Notification.Category.PAYMENT,
            action_url="#payments",
            deduplication_key=f"payment:{obj.pk}",
        )


@transaction.atomic
def conduct(actor, lesson):
    if lesson.done or lesson.start > tz.now():
        raise ValidationError("invalid")
    group = lesson.group
    day = tz.localdate(lesson.start)
    lesson.done = True
    lesson.earned = group.wage
    lesson.save()
    for member in group.members.filter(end=None, start__lte=day).select_related(
        "student"
    ):
        s = member.student
        charge = unit_price(group, day, s.discount, lesson)
        Attendance.objects.create(student=s, lesson=lesson, charge=charge, grade=0)
        s.balance -= charge
        refresh(s)
        notify_user(
            s,
            _("Оцените прошедший урок"),
            _("Поставьте оценку уроку группы %(group)s (1–5 ★)")
            % {"group": group.name},
            category=Notification.Category.RATING,
            action_url=f"#rate-lesson:{lesson.pk}",
            deduplication_key=f"rate_prompt:{lesson.pk}:{s.pk}",
        )
    log(
        actor,
        "conduct",
        lesson,
        None,
        {"teacher": lesson.actual_teacher_id, "earned": lesson.earned},
    )


@transaction.atomic
def rate_lesson(actor, lesson, stars, comment=""):
    if actor.role != "student":
        raise PermissionDenied
    stars = int(stars)
    if not 1 <= stars <= 5:
        raise ValidationError("invalid")
    if not Attendance.objects.filter(
        lesson=lesson, student=actor, present=True
    ).exists():
        raise ValidationError("attendanceRequired")
    try:
        with transaction.atomic():
            LessonRatingVote.objects.create(lesson=lesson, student=actor)
    except IntegrityError:
        raise ValidationError("alreadyRated")
    rating_obj = store(
        LessonRating(
            lesson=lesson,
            teacher=lesson.actual_teacher,
            stars=stars,
            comment=(comment or "").strip(),
        )
    )
    new_rating = recalculate_teacher_rating(lesson.actual_teacher)
    notify_user(
        lesson.actual_teacher,
        _("Новая оценка урока"),
        _("Новый анонимный отзыв (%(stars)s ★). Текущий рейтинг: %(rating)s")
        % {"stars": stars, "rating": new_rating},
        category=Notification.Category.RATING,
        action_url="#home",
    )
    if stars <= 2:
        notify_admins(
            _("Критический отзыв об уроке"),
            _("Урок %(group)s (%(teacher)s) получил оценку %(stars)s ★")
            % {
                "group": lesson.group.name,
                "teacher": str(lesson.actual_teacher),
                "stars": stars,
            },
            category=Notification.Category.RATING,
            action_url="#teachers",
        )
    return rating_obj


@transaction.atomic
def create_homework(
    actor,
    group,
    title,
    description,
    deadline,
    lesson=None,
    attachment=None,
    request_id=None,
):
    request_id = request_id or None
    if request_id:
        duplicate = Homework.objects.filter(request_id=request_id).first()
        if duplicate:
            if duplicate.group_id != group.pk:
                raise ValidationError("invalid")
            return duplicate
    deadline_dt = (
        times(deadline + "T23:59")
        if isinstance(deadline, str) and len(deadline) == 10
        else times(deadline)
        if isinstance(deadline, str)
        else deadline
    )
    title_str = (title or "").strip()
    desc_str = (description or "").strip()
    if not title_str and desc_str:
        title_str = desc_str.splitlines()[0][:160]
    if not title_str:
        raise ValidationError("invalid")
    try:
        with transaction.atomic():
            hw = store(
                Homework(
                    request_id=request_id,
                    group=group,
                    lesson=lesson,
                    teacher=actor if actor.role == "teacher" else group.teacher,
                    title=title_str,
                    description=desc_str or title_str,
                    text=desc_str or title_str,
                    attachment=attachment,
                    deadline=deadline_dt,
                )
            )
    except IntegrityError:
        duplicate = (
            Homework.objects.filter(request_id=request_id).first()
            if request_id
            else None
        )
        if duplicate and duplicate.group_id == group.pk:
            return duplicate
        raise
    enrollments = list(
        Enrollment.objects.filter(group=group, end=None, student__is_active=True)
        .select_related("student")
    )
    HomeworkSubmission.objects.bulk_create(
        [
            HomeworkSubmission(
                homework=hw,
                student=enr.student,
                status=HomeworkSubmission.Status.ASSIGNED,
            )
            for enr in enrollments
        ]
    )
    for enr in enrollments:
        notify_user(
            enr.student,
            _("Новое домашнее задание"),
            f"{group.name}: {hw.title}",
            category=Notification.Category.HOMEWORK,
            action_url="#homework",
            deduplication_key=f"hw_new:{hw.pk}:{enr.student_id}",
        )
    return hw


@transaction.atomic
def submit_homework(actor, homework, student_comment="", attachment=None):
    if actor.role != "student":
        raise PermissionDenied
    if not actor.enrollments.filter(group=homework.group, end=None).exists():
        raise PermissionDenied
    sub = HomeworkSubmission.objects.get_or_create(
        homework=homework, student=actor
    )[0]
    sub.status = HomeworkSubmission.Status.SUBMITTED
    sub.submitted_at = tz.now()
    if student_comment is not None:
        sub.student_comment = student_comment.strip()
    if attachment is not None:
        sub.attachment = attachment
    store(sub)
    homework.completed.add(actor)
    target_teacher = homework.teacher or homework.group.teacher
    notify_user(
        target_teacher,
        _("Студент сдал ДЗ"),
        _("%(student)s сдал(а) задание «%(title)s»")
        % {"student": str(actor), "title": homework.title or homework.text[:60]},
        category=Notification.Category.HOMEWORK,
        action_url="#homework",
    )
    return sub


@transaction.atomic
def grade_homework(actor, submission, score_val, teacher_comment=""):
    if actor.role == "teacher":
        if (
            submission.homework.group.teacher_id != actor.pk
            and submission.homework.teacher_id != actor.pk
        ):
            raise PermissionDenied
    elif actor.role not in ("admin", "superadmin"):
        raise PermissionDenied
    score_int = int(score_val)
    if not 0 <= score_int <= 100:
        raise ValidationError("invalid")
    submission.status = HomeworkSubmission.Status.GRADED
    submission.score = score_int
    submission.teacher_comment = (teacher_comment or "").strip()
    submission.graded_at = tz.now()
    store(submission)
    recalculate_student_score(submission.student)
    notify_user(
        submission.student,
        _("Домашнее задание проверено"),
        _("%(title)s — оценка: %(score)s/100")
        % {
            "title": submission.homework.title or submission.homework.text[:60],
            "score": score_int,
        },
        category=Notification.Category.HOMEWORK,
        action_url="#homework",
    )
    return submission


def account(p, role):
    u = User.objects.filter(pk=p.get("id"), role=role).first() if p.get("id") else None
    u = u or User(role=role)
    username = p.get("username", u.username).strip()
    u.username = username
    u.first_name = p.get("name", u.first_name).strip()
    u.phone = p.get("phone", u.phone)
    if not u.first_name:
        raise ValidationError("invalid")
    if User.objects.filter(username=u.username).exclude(pk=u.pk).exists():
        raise ValidationError("usernameTaken")
    if p.get("password"):
        u.set_password(p["password"])
    try:
        with transaction.atomic():
            return store(u)
    except IntegrityError:
        if User.objects.filter(username=u.username).exists():
            raise ValidationError("usernameTaken")
        raise


def manager(actor, a, p):
    # Administrators can work with students and record incoming payments, but
    # financial reports and payment history remain a superadmin area.
    if actor.role == "admin" and a in ("remove",):
        raise PermissionDenied
    if actor.role == "admin" and a == "payment" and p.get("id"):
        raise PermissionDenied
    if a in ("teacher", "admin", "student"):
        if a == "admin" and actor.role != "superadmin":
            raise PermissionDenied
        u = account(p, a)
        if a == "student" and p.get("group"):
            transfer(actor, u, Group.objects.get(pk=p["group"]))
    elif a == "room":
        store(Room(name=p["name"]))
    elif a == "group":
        group = Group.objects.filter(pk=p.get("id")).first() if p.get("id") else None
        store(
            Group(
                **({"pk": group.pk} if group else {}),
                name=p["name"],
                teacher_id=p["teacher"],
                language=p["language"],
                price=p["price"],
                size=p["size"],
                plan=p["plan"],
                wage=p["wage"],
            )
        )
    elif a == "delete_group":
        group = Group.objects.get(pk=p["id"])
        if group.lessons.exists() or group.members.exists():
            raise ValidationError("groupInUse")
        group.delete()
    elif a in ("delete_student", "delete_teacher"):
        target_role = "student" if a == "delete_student" else "teacher"
        user = User.objects.get(pk=p["id"], role=target_role)
        user.is_active = False
        user.save(update_fields=["is_active"])
    elif a == "lesson":
        g = Group.objects.get(pk=p["group"])
        start = times(p["start"])
        end = times(p["end"])
        repeat = int(p.get("repeat", 1))
        if not 1 <= repeat <= 52:
            raise ValidationError("invalid")
        for i in range(repeat):
            offset = timedelta(weeks=i)
            Lesson.objects.create(
                group=g,
                room_id=p["room"],
                original_teacher=g.teacher,
                actual_teacher=g.teacher,
                start=start + offset,
                end=end + offset,
            )
        for m in g.members.filter(end=None):
            refresh(m.student)
    elif a == "substitute":
        substitute(
            actor,
            Lesson.objects.get(pk=p["id"]),
            User.objects.get(pk=p["teacher"], role="teacher"),
        )
    elif a in ("payment", "remove"):
        pay = Payment.objects.get(pk=p["id"]) if p.get("id") else None
        if not pay and a == "remove":
            raise ValidationError("invalid")
        payment(
            actor,
            pay.student if pay else User.objects.get(role="student", pk=p["student"]),
            p,
            pay,
            a == "remove",
        )
    elif a in ("discount", "move", "issue"):
        s = User.objects.get(role="student", pk=p.get("id") or p["student"])
        if a == "move":
            transfer(actor, s, Group.objects.get(pk=p["group"]))
        elif a == "issue":
            store(Certificate(student=s, level=p["level"]))
        else:
            old = s.discount
            s.discount = int(p["discount"])
            store(s)
            refresh(s)
            log(actor, a, s, old, s.discount)
    elif a == "lead":
        request_id = p.get("request_id") or None
        lead_values = {
            "name": p["name"],
            "source": p["source"],
            "phone": p["phone"],
        }
        if request_id:
            lead, created = Lead.objects.get_or_create(
                request_id=request_id, defaults=lead_values
            )
            if not created:
                return lead
        else:
            lead = store(Lead(**lead_values))
        AdminTask.objects.create(lead=lead, kind="callback", due=tz.now())
        notify_admins(
            _("Новый лид в CRM"),
            f"{lead.name} ({lead.phone})",
            category=Notification.Category.CRM,
            action_url="#leads",
            deduplication_prefix=f"new_lead:{lead.pk}",
        )
    elif a == "task":
        AdminTask.objects.filter(pk=p["id"]).update(done=True)
    elif a in ("lost", "booked", "attended", "paid"):
        lead = Lead.objects.get(pk=p["id"])
        if lead.status in ("lost", "paid") or (
            a != "lost"
            and {"booked": "new", "attended": "booked", "paid": "attended"}[a]
            != lead.status
        ):
            raise ValidationError("invalid")
        lead.admintask_set.update(done=True)
        if a == "lost":
            lead.reason = p["reason"]
        if a == "booked":
            trial = store(
                TrialLesson(lead=lead, start=times(p["start"]), price=p["price"])
            )
            AdminTask.objects.create(
                lead=lead, kind="remind", due=trial.start - timedelta(hours=2)
            )
            if trial.start <= tz.now() + timedelta(hours=2):
                notify_admins(
                    _("Напомнить о пробном за 2 часа"),
                    f"{lead.name} ({lead.phone})",
                    category=Notification.Category.CRM,
                    action_url="#tasks",
                    deduplication_prefix=f"trial_soon:{lead.pk}",
                )
        if a == "paid":
            s = account(dict(p, name=lead.name, phone=lead.phone), "student")
            lead.student = s
            transfer(actor, s, Group.objects.get(pk=p["group"]))
            payment(actor, s, p)
        lead.status = a
        store(lead)
    else:
        raise PermissionDenied


@transaction.atomic
def run(uid, p):
    actor = User.objects.get(pk=uid, is_active=True)
    a = p["action"]
    role = actor.role
    if role in ("admin", "superadmin"):
        return manager(actor, a, p)
    if role == "student":
        g = actor.enrollments.get(end=None).group
        if a == "complete":
            hw = Homework.objects.get(pk=p["id"], group=g)
            submit_homework(
                actor,
                hw,
                student_comment=p.get("student_comment", ""),
                attachment=p.get("_attachment"),
            )
        elif a == "rate_lesson":
            lesson = Lesson.objects.get(pk=p["lesson_id"], group=g)
            rate_lesson(actor, lesson, p["stars"], p.get("comment", ""))
        elif a == "vote":
            month = tz.localdate().replace(day=1)
            if actor.voted_month == month:
                raise ValidationError("voted")
            store(
                Review(
                    month=month,
                    teacher=g.teacher,
                    stars=p["stars"],
                    comment=p.get("comment", ""),
                )
            )
            recalculate_teacher_rating(g.teacher)
            actor.voted_month = month
            actor.save(update_fields=["voted_month"])
        else:
            raise PermissionDenied
    elif role == "teacher":
        if a == "conduct":
            conduct(actor, actor.assigned.get(pk=p["id"]))
        elif a == "grade":
            row = Attendance.objects.get(pk=p["id"], lesson__actual_teacher=actor)
            old = model_to_dict(row)
            row.grade = int(p["grade"])
            row.present = p["present"] == "yes"
            store(row)
            recalculate_student_score(row.student)
            log(actor, a, row, old, model_to_dict(row))
            notify_user(
                row.student,
                _("Выставлена оценка за урок"),
                _("%(group)s: оценка %(grade)s")
                % {"group": row.lesson.group.name, "grade": row.grade},
                category=Notification.Category.LESSON,
                action_url="#schedule",
            )
            if row.present:
                notify_user(
                    row.student,
                    _("Оцените прошедший урок"),
                    _("Поставьте оценку уроку группы %(group)s (1–5 ★)")
                    % {"group": row.lesson.group.name},
                    category=Notification.Category.RATING,
                    action_url=f"#rate-lesson:{row.lesson_id}",
                    deduplication_key=f"rate_prompt:{row.lesson_id}:{row.student_id}",
                )
        elif a == "homework":
            group = actor.courses.get(pk=p["group"])
            lesson = (
                Lesson.objects.filter(pk=p["lesson"], group=group).first()
                if p.get("lesson")
                else None
            )
            create_homework(
                actor,
                group,
                p.get("title") or p.get("text", ""),
                p.get("description") or p.get("text", ""),
                p["deadline"],
                lesson=lesson,
                attachment=p.get("_attachment"),
                request_id=p.get("request_id"),
            )
        elif a == "grade_homework":
            sub = HomeworkSubmission.objects.select_related("homework", "student").get(
                pk=p["id"]
            )
            grade_homework(actor, sub, p["score"], p.get("teacher_comment", ""))
        elif a == "test":
            e = Enrollment.objects.get(
                student_id=p["student"], end=None, group__teacher=actor
            )
            test_obj = store(
                MockTestResult(
                    group=e.group,
                    student=e.student,
                    date=tz.localdate(),
                    **{
                        k: p[k] for k in ("speaking", "listening", "reading", "writing")
                    },
                )
            )
            notify_user(
                e.student,
                _("Новые результаты Mock Test"),
                _("Общий балл: %(overall)s") % {"overall": test_obj.overall},
                category=Notification.Category.LESSON,
                action_url="#tests",
            )
        else:
            raise PermissionDenied
    else:
        raise PermissionDenied


def certificate_pdf(cert, url):
    import qrcode
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from django.conf import settings

    from pathlib import Path
    import os
    import reportlab

    font_name = "Helvetica"
    for candidate in (
        settings.BASE_DIR / "static/DejaVuSans.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts/arial.ttf",
        Path(reportlab.__file__).resolve().parent / "fonts/Vera.ttf",
    ):
        if candidate.is_file():
            pdfmetrics.registerFont(TTFont("Sans", str(candidate)))
            font_name = "Sans"
            break
    out = BytesIO()
    c = Canvas(out, pagesize=(842, 595))
    c.setFillColorRGB(0.06, 0.09, 0.16)
    c.rect(30, 30, 782, 535)
    for text, y, size in [
        ("UPGRADE LANGUAGES ACADEMY   /   CERTIFICATE", 500, 18),
        (str(cert.student), 370, 38),
        (cert.level, 290, 24),
        (cert.issued.isoformat(), 245, 14),
        (str(cert.code), 60, 10),
    ]:
        c.setFont(
            font_name,
            min(
                size,
                size * 720 / max(1, pdfmetrics.stringWidth(text, font_name, size)),
            ),
        )
        c.drawCentredString(421, y, text)
    c.drawImage(ImageReader(qrcode.make(url).get_image()), 354, 85, 134, 134)
    c.save()
    return out.getvalue()
