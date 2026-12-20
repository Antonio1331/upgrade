from datetime import timedelta, datetime, date
from calendar import monthrange
from io import BytesIO
from django.core.exceptions import PermissionDenied, ValidationError
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from django.forms.models import model_to_dict
from django.utils import timezone as tz
from apps.users.models import User
from apps.audit.models import AuditLog
from apps.academics.models import (
    Group,
    Enrollment,
    Lesson,
    Attendance,
    Homework,
    Review,
    Certificate,
    Room,
    MockTestResult,
)
from apps.finance.models import Payment
from apps.crm.models import Lead, AdminTask, TrialLesson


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
    return tz.make_aware(datetime.fromisoformat(value))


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
        for slot in group.lessons.filter(
            done=False, start__date__gte=active.start
        ).order_by("start"):
            d = tz.localdate(slot.start)
            available -= unit_price(group, d, student.discount, slot)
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


@transaction.atomic
def payment(actor, student, p, existing=None, remove=False):
    before = model_to_dict(existing) if existing else None
    obj = existing or Payment(student=student, date=tz.localdate())
    student.balance -= obj.amount or 0
    if remove:
        log(actor, "remove", obj, before, None)
        obj.delete()
    else:
        obj.method = p["method"]
        obj.amount = int(p["amount"])
        store(obj)
        student.balance += obj.amount
        log(actor, "payment", obj, before, model_to_dict(obj))
    student.save(update_fields=["balance"])
    refresh(student)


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
    log(
        actor,
        "conduct",
        lesson,
        None,
        {"teacher": lesson.actual_teacher_id, "earned": lesson.earned},
    )


def account(p, role):
    u = User(
        username=p["username"].strip(),
        first_name=p["name"].strip(),
        role=role,
        phone=p.get("phone", ""),
    )
    if not u.first_name:
        raise ValidationError("invalid")
    validate_password(p["password"], u)
    u.set_password(p["password"])
    return store(u)


def manager(actor, a, p):
    if a in ("teacher", "admin", "student"):
        if a == "admin" and actor.role != "superadmin":
            raise PermissionDenied
        u = account(p, a)
        if a == "student":
            transfer(actor, u, Group.objects.get(pk=p["group"]))
    elif a == "room":
        store(Room(name=p["name"]))
    elif a == "group":
        store(
            Group(
                name=p["name"],
                teacher_id=p["teacher"],
                language=p["language"],
                price=p["price"],
                size=p["size"],
                plan=p["plan"],
                wage=p["wage"],
            )
        )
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
        lead = store(Lead(name=p["name"], source=p["source"], phone=p["phone"]))
        AdminTask.objects.create(lead=lead, kind="callback", due=tz.now())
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
            if hw.completed.filter(pk=actor.pk).exists():
                hw.completed.remove(actor)
            else:
                hw.completed.add(actor)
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
            row.grade = p["grade"]
            row.present = p["present"] == "yes"
            store(row)
            log(actor, a, row, old, model_to_dict(row))
        elif a == "homework":
            store(
                Homework(
                    group=actor.courses.get(pk=p["group"]),
                    text=p["text"],
                    deadline=p["deadline"],
                )
            )
        elif a == "test":
            e = Enrollment.objects.get(
                student_id=p["student"], end=None, group__teacher=actor
            )
            store(
                MockTestResult(
                    group=e.group,
                    student=e.student,
                    date=tz.localdate(),
                    **{
                        k: p[k] for k in ("speaking", "listening", "reading", "writing")
                    },
                )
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

    pdfmetrics.registerFont(
        TTFont("Sans", str(settings.BASE_DIR / "static/DejaVuSans.ttf"))
    )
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
            "Sans",
            min(size, size * 720 / max(1, pdfmetrics.stringWidth(text, "Sans", size))),
        )
        c.drawCentredString(421, y, text)
    c.drawImage(ImageReader(qrcode.make(url).get_image()), 354, 85, 134, 134)
    c.save()
    return out.getvalue()
