from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone as tz
from django.utils.translation import gettext as _
from apps.academics.models import Attendance, Enrollment, Lesson
from apps.crm.models import AdminTask
from apps.notifications.models import Notification
from apps.notifications.services import notify_admins, notify_user
from apps.users.models import User


class Command(BaseCommand):
    help = "Send scheduled payment, lesson, attendance, and CRM notifications."

    def handle(self, *args, **options):
        now = tz.now()
        today = tz.localdate()
        sent = 0

        def track(res):
            nonlocal sent
            if res[1]:
                sent += 1

        # 1. Students: payment reminder 3 days before due date
        due_soon_date = today + timedelta(days=3)
        for s in User.objects.filter(
            role="student", is_active=True, due__gt=today, due__lte=due_soon_date
        ):
            days_left = (s.due - today).days
            track(
                notify_user(
                    s,
                    _("Напоминание об оплате"),
                    _("Срок оплаты за обучение наступит через %(days)s дн. (%(due)s)")
                    % {"days": days_left, "due": s.due.strftime("%d.%m.%Y")},
                    category=Notification.Category.PAYMENT,
                    action_url="#home",
                    deduplication_key=f"pay_due_soon:{s.pk}:{s.due.isoformat()}",
                )
            )

        # 2. Students & Admins: payment due today / debtor today
        for s in User.objects.filter(
            role="student", is_active=True, due__lte=today, balance__lte=0
        ):
            if s.due == today:
                track(
                    notify_user(
                        s,
                        _("Срок оплаты истёк сегодня"),
                        _("Пожалуйста, внесите оплату за обучение сегодня."),
                        category=Notification.Category.PAYMENT,
                        action_url="#home",
                        deduplication_key=f"pay_due_today:{s.pk}:{today.isoformat()}",
                    )
                )
            if s.balance < 0 or s.due == today:
                for res in notify_admins(
                    _("Новый должник"),
                    _("%(student)s: срок оплаты %(due)s, баланс %(balance)s")
                    % {
                        "student": str(s),
                        "due": s.due.strftime("%d.%m.%Y") if s.due else "—",
                        "balance": s.balance,
                    },
                    category=Notification.Category.PAYMENT,
                    action_url="#debtors",
                    deduplication_prefix=f"new_debtor:{s.pk}:{today.isoformat()}",
                ):
                    track(res)

        # 3. Students: lesson reminder 1-2 hours before start
        student_window_end = now + timedelta(hours=2)
        for lesson in Lesson.objects.filter(
            done=False, start__gt=now, start__lte=student_window_end
        ).select_related("group", "room"):
            local_start = tz.localtime(lesson.start).strftime("%H:%M")
            for enr in Enrollment.objects.filter(
                group=lesson.group, end=None, student__is_active=True
            ).select_related("student"):
                track(
                    notify_user(
                        enr.student,
                        _("Скоро начнётся урок"),
                        _("%(group)s в %(time)s (кабинет %(room)s)")
                        % {
                            "group": lesson.group.name,
                            "time": local_start,
                            "room": lesson.room.name,
                        },
                        category=Notification.Category.LESSON,
                        action_url="#schedule",
                        deduplication_key=f"lesson_soon_student:{lesson.pk}:{enr.student_id}",
                    )
                )

        # 4. Teachers: lesson reminder 30 minutes before start
        teacher_window_end = now + timedelta(minutes=35)
        for lesson in Lesson.objects.filter(
            done=False, start__gt=now, start__lte=teacher_window_end
        ).select_related("group", "room", "actual_teacher"):
            local_start = tz.localtime(lesson.start).strftime("%H:%M")
            track(
                notify_user(
                    lesson.actual_teacher,
                    _("Урок через 30 минут"),
                    _("%(group)s в %(time)s (кабинет %(room)s). Откройте журнал посещаемости.")
                    % {
                        "group": lesson.group.name,
                        "time": local_start,
                        "room": lesson.room.name,
                    },
                    category=Notification.Category.LESSON,
                    action_url="#schedule",
                    deduplication_key=f"lesson_soon_teacher:{lesson.pk}:{lesson.actual_teacher_id}",
                )
            )

        # 5. Teachers: unmarked attendance 1 hour after lesson end
        missed_cutoff = now - timedelta(hours=1)
        for lesson in Lesson.objects.filter(
            done=False, end__lte=missed_cutoff, end__gte=now - timedelta(days=2)
        ).select_related("group", "actual_teacher"):
            if not Attendance.objects.filter(lesson=lesson).exists():
                track(
                    notify_user(
                        lesson.actual_teacher,
                        _("Не отмечена посещаемость"),
                        _("Урок %(group)s завершился более часа назад, но журнал пуст.")
                        % {"group": lesson.group.name},
                        category=Notification.Category.LESSON,
                        action_url="#schedule",
                        deduplication_key=f"attendance_missing:{lesson.pk}:{lesson.actual_teacher_id}",
                    )
                )

        # 6. Admins: CRM tasks due
        for task in AdminTask.objects.filter(
            done=False, due__lte=now + timedelta(minutes=30)
        ).select_related("lead"):
            if task.kind == "callback":
                title = _("Перезвонить сегодня")
            else:
                title = _("Напомнить о пробном за 2 часа")
            body = f"{task.lead.name} ({task.lead.phone})"
            for res in notify_admins(
                title,
                body,
                category=Notification.Category.CRM,
                action_url="#tasks",
                deduplication_prefix=f"crm_task:{task.pk}",
            ):
                track(res)

        self.stdout.write(self.style.SUCCESS(f"Dispatched {sent} scheduled notifications."))
