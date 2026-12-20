from django.db.models import Avg, Sum, Count, Q, Min
from django.core.exceptions import ValidationError, ObjectDoesNotExist, PermissionDenied
from django.db import IntegrityError
from django.http import JsonResponse, HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone as tz
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.cache import never_cache
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from apps.services import (
    run,
    certificate_pdf,
    User,
    Group,
    Enrollment,
    Attendance,
    Review,
    AdminTask,
    Lead,
    TrialLesson,
    Homework,
    Lesson,
    MockTestResult,
    Room,
    Payment,
    AuditLog,
    Certificate,
)


def management(request):
    return home(request, management_only=True)


def person(u):
    return dict(id=u.pk, name=str(u), avatar=u.avatar, role=u.role)


def state(u):
    today = tz.localdate()
    admin = u.role in ("admin", "superadmin")
    student = u.role == "student"
    teacher = u.role == "teacher"
    result = dict(
        me=person(u),
        today=today,
        now=tz.localtime().isoformat(),
        voted=u.voted_month == today.replace(day=1),
    )
    groups = Group.objects.all()
    lessons = Lesson.objects.all()
    students = User.objects.filter(role="student")
    teachers = User.objects.filter(role="teacher")
    if student:
        groups = groups.filter(members__student=u, members__end=None)
        students = students.filter(Q(enrollments__group__in=groups, enrollments__end=None) | Q(pk=u.pk)).distinct()
        lessons = lessons.filter(group__in=groups)
        ranking = list(
            User.objects.filter(role="student")
            .annotate(avg=Avg("attendance__grade"))
            .order_by("-avg", "pk")
            .values_list("pk", flat=True)
        )
        result["rank"] = ranking.index(u.pk) + 1
    if teacher:
        groups = u.courses.all()
        lessons = u.assigned.all()
        students = students.filter(enrollments__group__in=groups, enrollments__end=None)
        result["earned"] = lessons.aggregate(s=Sum("earned"))["s"] or 0
        result["attendance"] = list(
            Attendance.objects.filter(lesson__in=lessons)
            .order_by("-lesson__start")
            .values("id", "lesson_id", "student__first_name", "grade", "present")
        )
    if not admin:
        teachers = teachers.filter(
            Q(pk__in=groups.values("teacher_id"))
            | Q(pk__in=lessons.values("actual_teacher_id"))
            | Q(pk=u.pk)
        )
    result["teachers"] = [
        dict(**person(t), rating=round(t.avg or 0, 2), reviews=t.n)
        for t in teachers.annotate(
            avg=Avg("reviews__stars"), n=Count("reviews")
        ).order_by("-avg", "pk")
    ]
    enroll = {
        x.student_id: x
        for x in Enrollment.objects.filter(end=None, student__in=students)
    }
    result["students"] = []
    for s in students.annotate(
        first_join=Min("enrollments__start"), avg=Avg("attendance__grade")
    ).order_by("-avg", "id"):
        e = enroll.get(s.pk)
        row = dict(
            **person(s), score=round(s.avg or 0, 1), group=e.group_id if e else None
        )
        if admin or s.pk == u.pk:
            row.update(
                phone=s.phone,
                balance=s.balance,
                due=s.due,
                discount=s.discount,
                quote=e.quote if e else 0,
                start=s.first_join,
            )
        result["students"].append(row)
    result["groups"] = list(
        groups.values(
            *(
                ["id", "name", "teacher_id"]
                if teacher
                else ["id", "name", "teacher_id", "plan", "price", "created"]
            )
        )
    )
    result["rooms"] = list(Room.objects.values())
    result["lessons"] = list(
        lessons.order_by("start").values(
            "id",
            "group_id",
            "room_id",
            "actual_teacher_id",
            "original_teacher_id",
            "done",
            "start",
            "end",
        )
    )
    result["tests"] = (
        [
            dict(
                id=t.pk,
                student=t.student_id,
                date=t.date,
                speaking=t.speaking,
                listening=t.listening,
                reading=t.reading,
                writing=t.writing,
                overall=t.overall,
            )
            for t in MockTestResult.objects.filter(student=u).order_by("date", "pk")
        ]
        if student
        else list(
            MockTestResult.objects.filter(student__in=students)
            .order_by("date", "pk")
            .values(
                "id",
                "student_id",
                "date",
                "speaking",
                "listening",
                "reading",
                "writing",
            )
        )
    )
    done = set(u.homework_set.values_list("id", flat=True))
    result["homework"] = [
        dict(
            id=h.pk,
            text=h.text,
            group=h.group_id,
            deadline=h.deadline,
            done=h.pk in done,
        )
        for h in Homework.objects.filter(group__in=groups).order_by("-deadline")
    ]
    if admin or student:
        result["certs"] = list(
            Certificate.objects.filter(student__in=students if admin else [u])
            .order_by("-pk")
            .values()
        )
        result["payments"] = list(
            Payment.objects.filter(student__in=students if admin else [u])
            .order_by("-date", "-id")
            .values()
        )
    if admin:
        result["leads"] = list(Lead.objects.order_by("-pk").values())
        result["trials"] = list(TrialLesson.objects.order_by("start").values())
        result["tasks"] = list(AdminTask.objects.order_by("done", "due").values())
    if u.role == "superadmin":
        result["audit"] = list(
            AuditLog.objects.order_by("-pk").values(
                "id", "actor__first_name", "action", "target", "created", "old", "new"
            )
        )
    return result


def dispatch(user, p):
    try:
        if p:
            run(user.pk, p)
            user.refresh_from_db()
        return state(user)
    except ValidationError as exc:
        return {
            "error": exc.messages[0] if not hasattr(exc, "error_dict") else "invalid"
        }
    except (
        IntegrityError,
        ObjectDoesNotExist,
        PermissionDenied,
        KeyError,
        TypeError,
        ValueError,
        OverflowError,
    ):
        return {"error": "invalid"}


@never_cache
@ensure_csrf_cookie
def home(request, management_only=False):
    if request.method == "POST":
        user = authenticate(
            request,
            username=request.POST.get("username"),
            password=request.POST.get("password"),
        )
        if user:
            manager = user.role in ("admin", "superadmin")
            if manager or not management_only:
                login(request, user)
                return redirect("/admin" if manager else "/")
    context = {"failed": request.method == "POST"}
    if request.user.is_authenticated:
        manager = request.user.role in ("admin", "superadmin")
        if management_only and not manager:
            return HttpResponse("Доступ только для администрации", status=403)
        context["dashboard"] = state(request.user)
    return render(request, "base.html", context)


@never_cache
@login_required(login_url="/")
def api(request):
    return JsonResponse(
        dispatch(request.user, request.POST.dict() if request.method == "POST" else {})
    )


@require_POST
def signout(request):
    logout(request)
    return redirect("/")


def verify(request, code):
    obj = get_object_or_404(Certificate, code=code)
    if (
        request.GET.get("pdf")
        and request.user.is_authenticated
        and (
            request.user == obj.student or request.user.role in ("admin", "superadmin")
        )
    ):
        return HttpResponse(
            certificate_pdf(obj, request.build_absolute_uri(request.path)),
            content_type="application/pdf",
        )
    return render(request, "verify.html", {"cert": obj})
