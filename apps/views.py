import json
from collections import defaultdict
from django.conf import settings
from django.db.models import Avg, Sum, Count, Q, Min
from django.core.exceptions import ValidationError, ObjectDoesNotExist, PermissionDenied
from django.db import IntegrityError
from django.http import JsonResponse, HttpResponse, Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone as tz
from django.utils.translation import gettext as _
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.cache import never_cache
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from apps.services import (
    run,
    certificate_pdf,
    rate_lesson,
    submit_homework,
    grade_homework,
    User,
    Group,
    Enrollment,
    Attendance,
    Review,
    LessonRating,
    LessonRatingVote,
    AdminTask,
    Lead,
    TrialLesson,
    Homework,
    HomeworkSubmission,
    Lesson,
    MockTestResult,
    Room,
    Payment,
    AuditLog,
    Certificate,
)
from apps.notifications.models import Notification, PushSubscription


def management(request):
    return home(request, management_only=True)


def person(u):
    return dict(id=u.pk, name=str(u), avatar=u.avatar, role=u.role)


def _student_scores_map(student_ids):
    buckets = defaultdict(list)
    for sid, grade in Attendance.objects.filter(
        student_id__in=student_ids, grade__gt=0
    ).values_list("student_id", "grade"):
        buckets[sid].append(grade)
    for sid, sc in HomeworkSubmission.objects.filter(
        student_id__in=student_ids,
        status=HomeworkSubmission.Status.GRADED,
        score__isnull=False,
    ).values_list("student_id", "score"):
        buckets[sid].append(sc)
    return {
        sid: round(sum(vals) / len(vals), 1)
        for sid, vals in buckets.items()
        if vals
    }


def state(u):
    today = tz.localdate()
    admin = u.role in ("admin", "superadmin")
    owner = u.role == "superadmin"
    student = u.role == "student"
    teacher = u.role == "teacher"
    result = dict(
        me=person(u),
        today=today,
        now=tz.localtime().isoformat(),
        voted=u.voted_month == today.replace(day=1),
        vapid_public_key=getattr(settings, "VAPID_PUBLIC_KEY", ""),
    )
    groups = Group.objects.all()
    lessons = Lesson.objects.all()
    students = User.objects.filter(role="student")
    teachers = User.objects.filter(role="teacher")
    if student:
        groups = groups.filter(members__student=u, members__end=None)
        students = students.filter(
            Q(enrollments__group__in=groups, enrollments__end=None) | Q(pk=u.pk)
        ).distinct()
        lessons = lessons.filter(group__in=groups)
        ranking = list(
            User.objects.filter(
                role="student", enrollments__group__in=groups, enrollments__end=None
            )
            .distinct()
            .annotate(avg=Avg("attendance__grade"))
            .order_by("-avg", "pk")
            .values_list("pk", flat=True)
        )
        result["rank"] = ranking.index(u.pk) + 1 if u.pk in ranking else None
        students = User.objects.filter(pk=u.pk)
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
    teacher_rows = []
    for t in teachers.annotate(
        avg=Avg("reviews__stars"),
        n=Count("reviews", distinct=True),
        l_avg=Avg("lesson_ratings__stars"),
        l_n=Count("lesson_ratings", distinct=True),
    ):
        eff = (
            float(t.rating)
            if t.rating_count > 0
            else round(t.avg or 0, 2)
        )
        raw_avg = round(t.l_avg, 2) if t.l_avg is not None else round(t.avg or 0, 2)
        teacher_rows.append(
            dict(
                **person(t),
                rating=eff,
                raw_rating=raw_avg,
                reviews=t.rating_count if t.rating_count > 0 else t.n,
            )
        )
    teacher_rows.sort(key=lambda x: (-x["rating"], x["id"]))
    result["teachers"] = teacher_rows

    if owner or teacher:
        rev_qs = LessonRating.objects.select_related("lesson__group").order_by(
            "-created_at"
        )
        if teacher:
            rev_qs = rev_qs.filter(teacher=u)
        result["teacher_reviews"] = [
            dict(
                id=r.pk,
                teacher_id=r.teacher_id,
                group=r.lesson.group.name,
                stars=r.stars,
                comment=r.comment,
                created_at=r.created_at,
            )
            for r in rev_qs[:25]
        ]

    enroll = {
        x.student_id: x
        for x in Enrollment.objects.filter(end=None, student__in=students)
    }
    student_list = list(
        students.annotate(first_join=Min("enrollments__start")).order_by("id")
    )
    scores_map = _student_scores_map([s.pk for s in student_list])
    result["students"] = []
    for s in student_list:
        e = enroll.get(s.pk)
        row = dict(
            **person(s),
            score=scores_map.get(s.pk, float(s.score or 0)),
            group=e.group_id if e else None,
        )
        if admin or s.pk == u.pk:
            row["phone"] = s.phone
        if owner or s.pk == u.pk:
            row.update(
                balance=s.balance,
                due=s.due,
                discount=s.discount,
                quote=e.quote if e else 0,
                start=s.first_join,
            )
        result["students"].append(row)
    result["students"].sort(key=lambda r: (-r["score"], r["id"]))

    result["groups"] = list(
        groups.values(
            *(
                ["id", "name", "teacher_id"]
                if teacher or u.role == "admin"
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
    if student:
        present_lesson_ids = set(
            Attendance.objects.filter(
                student=u, present=True, lesson__in=lessons
            ).values_list("lesson_id", flat=True)
        )
        voted_lesson_ids = set(
            LessonRatingVote.objects.filter(student=u).values_list(
                "lesson_id", flat=True
            )
        )
        result["rateable_lessons"] = sorted(present_lesson_ids - voted_lesson_ids)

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
    hw_qs = (
        Homework.objects.filter(group__in=groups)
        .select_related("group")
        .order_by("-deadline", "-id")
    )
    sub_map = {}
    if student:
        sub_map = {
            sub.homework_id: sub
            for sub in HomeworkSubmission.objects.filter(
                student=u, homework__in=hw_qs
            )
        }
    else:
        counts = defaultdict(lambda: {"total": 0, "submitted": 0, "graded": 0})
        for hw_id, st in HomeworkSubmission.objects.filter(
            homework__in=hw_qs
        ).values_list("homework_id", "status"):
            counts[hw_id]["total"] += 1
            if st == HomeworkSubmission.Status.SUBMITTED:
                counts[hw_id]["submitted"] += 1
            elif st == HomeworkSubmission.Status.GRADED:
                counts[hw_id]["graded"] += 1
    done = set(u.homework_set.values_list("id", flat=True))
    hw_items = []
    for h in hw_qs:
        item = dict(
            id=h.pk,
            title=h.title or h.text,
            description=h.description or h.text,
            text=h.text,
            group=h.group_id,
            lesson_id=h.lesson_id,
            teacher_id=h.teacher_id or h.group.teacher_id,
            deadline=h.deadline,
            attachment_url=("/media/" + h.attachment.name) if h.attachment else "",
        )
        if student:
            sub = sub_map.get(h.pk)
            st = sub.status if sub else ("submitted" if h.pk in done else "assigned")
            item.update(
                status=st,
                done=st in ("submitted", "graded"),
                score=sub.score if sub else None,
                student_comment=sub.student_comment if sub else "",
                teacher_comment=sub.teacher_comment if sub else "",
                submission_attachment_url=(
                    "/media/" + sub.attachment.name
                )
                if sub and sub.attachment
                else "",
            )
        else:
            c = counts[h.pk]
            item.update(
                done=False,
                total_count=c["total"],
                submitted_count=c["submitted"],
                graded_count=c["graded"],
            )
        hw_items.append(item)
    result["homework"] = hw_items

    if admin or student:
        result["certs"] = list(
            Certificate.objects.filter(student__in=students if admin else [u])
            .order_by("-pk")
            .values()
        )
    if owner or student:
        result["payments"] = list(
            Payment.objects.filter(student__in=students if owner else [u])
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
    notif_qs = Notification.objects.filter(recipient=u)
    result["unread_notifications"] = notif_qs.filter(is_read=False).count()
    result["notifications"] = list(
        notif_qs[:25].values(
            "id", "title", "body", "category", "action_url", "is_read", "created_at"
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
        return {"error": exc.messages[0] if exc.messages else "invalid"}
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
    if request.method == "POST":
        payload = request.POST.dict()
        if request.FILES.get("attachment"):
            payload["_attachment"] = request.FILES["attachment"]
        return JsonResponse(dispatch(request.user, payload))
    return JsonResponse(dispatch(request.user, {}))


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


@never_cache
def manifest(request):
    path = settings.BASE_DIR / "public/ui/manifest.json"
    if not path.is_file():
        raise Http404
    return HttpResponse(
        path.read_text(encoding="utf-8"), content_type="application/manifest+json"
    )


@never_cache
def service_worker(request):
    path = settings.BASE_DIR / "public/ui/service-worker.js"
    if not path.is_file():
        raise Http404
    resp = HttpResponse(
        path.read_text(encoding="utf-8"), content_type="application/javascript"
    )
    resp["Service-Worker-Allowed"] = "/"
    return resp


@require_POST
@login_required(login_url="/")
def push_subscribe(request):
    try:
        data = json.loads(request.body.decode("utf-8"))
        endpoint = (data.get("endpoint") or "").strip()
        keys = data.get("keys") or {}
        p256dh = (keys.get("p256dh") or "").strip()
        auth = (keys.get("auth") or "").strip()
        if not endpoint or not p256dh or not auth:
            return JsonResponse({"error": "invalid"}, status=400)
    except Exception:
        return JsonResponse({"error": "invalid"}, status=400)
    PushSubscription.objects.update_or_create(
        endpoint=endpoint,
        defaults={
            "user": request.user,
            "p256dh": p256dh,
            "auth": auth,
            "user_agent": request.META.get("HTTP_USER_AGENT", "")[:255],
            "is_active": True,
        },
    )
    return JsonResponse({"ok": True})


@require_POST
@login_required(login_url="/")
def push_unsubscribe(request):
    try:
        data = json.loads(request.body.decode("utf-8"))
        endpoint = (data.get("endpoint") or "").strip()
    except Exception:
        endpoint = ""
    if endpoint:
        PushSubscription.objects.filter(
            user=request.user, endpoint=endpoint
        ).update(is_active=False)
    else:
        PushSubscription.objects.filter(user=request.user).update(is_active=False)
    return JsonResponse({"ok": True})


@never_cache
@login_required(login_url="/")
def notifications_partial(request):
    qs = Notification.objects.filter(recipient=request.user)
    return render(
        request,
        "partials/notifications_panel.html",
        {
            "notifications": qs[:25],
            "unread_count": qs.filter(is_read=False).count(),
        },
    )


@require_POST
@login_required(login_url="/")
def notification_read(request, pk):
    Notification.objects.filter(pk=pk, recipient=request.user).update(is_read=True)
    unread = Notification.objects.filter(recipient=request.user, is_read=False).count()
    return JsonResponse({"ok": True, "unread_count": unread})


@require_POST
@login_required(login_url="/")
def notification_read_all(request):
    Notification.objects.filter(recipient=request.user, is_read=False).update(
        is_read=True
    )
    if request.headers.get("HX-Request"):
        resp = notifications_partial(request)
        resp["HX-Trigger"] = "erp:refresh"
        return resp
    return JsonResponse({"ok": True, "unread_count": 0})


@never_cache
@login_required(login_url="/")
def rate_lesson_partial(request, lesson_id):
    if request.user.role != "student":
        return HttpResponse(status=403)
    lesson = get_object_or_404(
        Lesson.objects.select_related("group", "actual_teacher"), pk=lesson_id
    )
    if not Attendance.objects.filter(
        lesson=lesson, student=request.user, present=True
    ).exists():
        return HttpResponse(status=403)
    if LessonRatingVote.objects.filter(lesson=lesson, student=request.user).exists():
        return HttpResponse(
            _("Вы уже оценили этот урок."),
            content_type="text/plain; charset=utf-8",
            status=409,
        )
    context = {"lesson": lesson, "stars_range": [5, 4, 3, 2, 1]}
    if request.method == "POST":
        try:
            rate_lesson(
                request.user,
                lesson,
                request.POST.get("rating") or request.POST.get("stars", 0),
                request.POST.get("comment", ""),
            )
            context["saved"] = True
            resp = render(request, "partials/rate_lesson_modal.html", context)
            resp["HX-Trigger"] = "erp:refresh"
            return resp
        except ValidationError as exc:
            code = exc.messages[0] if exc.messages else "invalid"
            err_map = {
                "attendanceRequired": _(
                    "Оценить можно только урок, на котором вы присутствовали."
                ),
                "alreadyRated": _("Вы уже оценили этот урок."),
            }
            context["error"] = err_map.get(code, _("Проверьте данные"))
        except (PermissionDenied, ValueError, TypeError):
            context["error"] = _("Недостаточно прав или неверные данные")
    return render(request, "partials/rate_lesson_modal.html", context)


def _homework_board_context(user):
    is_student = user.role == "student"
    if is_student:
        groups = Group.objects.filter(members__student=user, members__end=None)
    elif user.role == "teacher":
        groups = user.courses.all()
    else:
        groups = Group.objects.all()
    hw_qs = Homework.objects.filter(group__in=groups).select_related("group").order_by(
        "-deadline", "-id"
    )
    items = []
    if is_student:
        subs = {
            s.homework_id: s
            for s in HomeworkSubmission.objects.filter(student=user, homework__in=hw_qs)
        }
        for hw in hw_qs:
            sub = subs.get(hw.pk) or HomeworkSubmission(
                homework=hw, student=user, status=HomeworkSubmission.Status.ASSIGNED
            )
            items.append({"hw": hw, "sub": sub})
    else:
        counts = defaultdict(lambda: {"total": 0, "submitted": 0, "graded": 0})
        for hw_id, st in HomeworkSubmission.objects.filter(
            homework__in=hw_qs
        ).values_list("homework_id", "status"):
            counts[hw_id]["total"] += 1
            if st == HomeworkSubmission.Status.SUBMITTED:
                counts[hw_id]["submitted"] += 1
            elif st == HomeworkSubmission.Status.GRADED:
                counts[hw_id]["graded"] += 1
        for hw in hw_qs:
            c = counts[hw.pk]
            items.append(
                {
                    "hw": hw,
                    "total": c["total"],
                    "submitted": c["submitted"],
                    "graded": c["graded"],
                }
            )
    return {"items": items, "is_student": is_student}


@never_cache
@login_required(login_url="/")
def homework_partial(request):
    return render(
        request, "partials/homework_board.html", _homework_board_context(request.user)
    )


@require_POST
@login_required(login_url="/")
def homework_submit_partial(request, hw_id):
    hw = get_object_or_404(Homework, pk=hw_id)
    submit_homework(
        request.user,
        hw,
        student_comment=request.POST.get("student_comment", ""),
        attachment=request.FILES.get("attachment"),
    )
    resp = render(
        request, "partials/homework_board.html", _homework_board_context(request.user)
    )
    resp["HX-Trigger"] = "erp:refresh"
    return resp


@never_cache
@login_required(login_url="/")
def homework_submissions_partial(request, hw_id):
    hw = get_object_or_404(Homework.objects.select_related("group"), pk=hw_id)
    if request.user.role == "teacher" and (
        hw.group.teacher_id != request.user.pk and hw.teacher_id != request.user.pk
    ):
        return HttpResponse(status=403)
    if request.user.role not in ("teacher", "admin", "superadmin"):
        return HttpResponse(status=403)
    enrollments = Enrollment.objects.filter(group=hw.group, end=None).select_related(
        "student"
    )
    HomeworkSubmission.objects.bulk_create(
        [
            HomeworkSubmission(
                homework=hw,
                student=enr.student,
                status=HomeworkSubmission.Status.ASSIGNED,
            )
            for enr in enrollments
        ],
        ignore_conflicts=True,
    )
    subs = HomeworkSubmission.objects.filter(homework=hw).select_related("student")
    return render(
        request, "partials/homework_submissions.html", {"homework": hw, "submissions": subs}
    )


@require_POST
@login_required(login_url="/")
def homework_grade_partial(request, sub_id):
    sub = get_object_or_404(
        HomeworkSubmission.objects.select_related("homework", "student"), pk=sub_id
    )
    grade_homework(
        request.user,
        sub,
        request.POST.get("score", 0),
        request.POST.get("teacher_comment", ""),
    )
    resp = render(request, "partials/homework_submission_row.html", {"sub": sub})
    resp["HX-Trigger"] = "erp:refresh"
    return resp
