from datetime import date, timedelta
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone as tz
from django.utils.translation import gettext, override
from apps.services import (
    Group,
    Room,
    User,
    Lesson,
    Attendance,
    Homework,
    HomeworkSubmission,
    Payment,
    Enrollment,
    AuditLog,
    Review,
    Lead,
    AdminTask,
    Certificate,
    run,
    cost,
    unit_price,
    refresh,
    certificate_pdf,
)
from apps.views import state


class Workflows(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("manager", role="admin")
        cls.teacher = User.objects.create_user("teacher", role="teacher")
        cls.sub = User.objects.create_user("teacher2", role="teacher")
        cls.s = User.objects.create_user("student", role="student")
        cls.room = Room.objects.create(name="101")
        cls.g = Group.objects.create(
            name="A2",
            language="en",
            teacher=cls.teacher,
            plan="package",
            size=12,
            price=600000,
        )
        cls.other = Group.objects.create(
            name="B1", language="ru", teacher=cls.sub, plan="monthly", price=500000
        )
        run(cls.admin.id, dict(action="move", id=cls.s.id, group=cls.g.id))

    def slot(self, start, g=None, room=None):
        g = g or self.g
        return Lesson.objects.create(
            start=start,
            end=start + timedelta(hours=1),
            room=room or self.room,
            group=g,
            original_teacher=g.teacher,
            actual_teacher=g.teacher,
        )

    def test_overlap(self):
        start = tz.now()
        self.slot(start)
        with self.assertRaises(ValidationError):
            self.slot(start + timedelta(minutes=30), self.other)
        self.slot(start + timedelta(hours=1), self.other)
        other = Room.objects.create(name="102")
        self.slot(start, self.other, other)
        with self.assertRaises(ValidationError):
            run(
                self.admin.id,
                dict(
                    action="substitute",
                    id=Lesson.objects.first().id,
                    teacher=self.sub.id,
                ),
            )

    def test_prorate(self):
        for day in (1, 6, 10, 16, 29):
            self.slot(tz.make_aware(tz.datetime(2027, 1, day, 15)), self.other)
        self.assertEqual(cost(self.other, date(2027, 1, 13), 10)[0], 180000)

    def test_balance_refresh_uses_one_schedule_query(self):
        start = tz.now()
        for offset in range(1, 31):
            self.slot(start + timedelta(days=offset))
        self.s.balance = 275000
        self.s.save(update_fields=["balance"])

        available = self.s.balance
        expected_due = None
        slots = list(self.g.lessons.filter(done=False).order_by("start"))
        for lesson in slots:
            available -= unit_price(
                self.g, tz.localdate(lesson.start), self.s.discount, lesson
            )
            if available < 0:
                expected_due = tz.localdate(lesson.start)
                break

        with CaptureQueriesContext(connection) as queries:
            refresh(self.s)

        self.s.refresh_from_db()
        self.assertEqual(self.s.due, expected_due)
        self.assertLessEqual(len(queries), 4)

    def test_billing_transfer(self):
        lesson = self.slot(tz.now() - timedelta(seconds=1))
        run(
            self.admin.id,
            dict(action="payment", student=self.s.pk, amount=150000, method="cash"),
        )
        run(self.admin.pk, dict(action="substitute", id=lesson.id, teacher=self.sub.id))
        run(self.sub.id, dict(action="conduct", id=lesson.id))
        with self.assertRaises(ValidationError):
            run(self.sub.id, dict(action="conduct", id=lesson.id))
        row = Attendance.objects.get()
        self.assertEqual(row.charge, 50000)
        run(self.sub.id, dict(action="grade", id=row.id, present="yes", grade=99))
        self.assertEqual(state(self.sub)["earned"], self.g.wage)
        run(self.admin.pk, dict(action="move", id=self.s.pk, group=self.other.pk))
        self.s.refresh_from_db()
        self.assertEqual(self.s.balance, 100000)
        self.assertEqual(Attendance.objects.get().grade, 99)
        self.assertEqual(Enrollment.objects.count(), 2)
        self.assertEqual(AuditLog.objects.filter(action="grade").count(), 1)
        payment_id = Payment.objects.get().id
        with self.assertRaises(PermissionDenied):
            run(self.admin.pk, dict(action="remove", id=payment_id))
        owner = User.objects.create_superuser(
            "payment-owner", password="temporary-test-password"
        )
        run(owner.pk, dict(action="remove", id=payment_id))
        self.s.refresh_from_db()
        self.assertEqual(self.s.balance, -50000)

    def test_trial_and_conversion(self):
        run(
            self.admin.pk,
            dict(action="lead", name="Test", phone="123", source="Instagram"),
        )
        lead = Lead.objects.get()
        self.assertEqual(AdminTask.objects.count(), 1)
        with self.assertRaises(ValidationError):
            run(self.admin.pk, dict(action="lost", id=lead.pk, reason=""))
        run(
            self.admin.pk,
            dict(action="booked", id=lead.pk, start="2027-05-07T14:00", price=0),
        )
        self.assertEqual(tz.localtime(AdminTask.objects.get(done=False).due).hour, 12)
        run(self.admin.pk, dict(action="attended", id=lead.id))
        run(
            self.admin.pk,
            dict(
                action="paid",
                id=lead.id,
                group=self.g.id,
                amount=450000,
                method="cash",
                username="test-user",
                password="X9!7Kftu2i",
            ),
        )
        self.assertEqual(Lead.objects.get().student.balance, 450000)

    def test_anonymous_review(self):
        run(self.s.pk, dict(action="vote", stars=5, comment="good"))
        with self.assertRaises(ValidationError):
            run(self.s.pk, dict(action="vote", stars=1))
        self.assertFalse(hasattr(Review.objects.get(), "student_id"))
        self.assertNotIn("audit", state(self.admin))
        with self.assertRaises(PermissionDenied):
            run(self.s.pk, dict(action="payment"))
        self.assertNotIn("payments", state(self.teacher))

    def test_login_and_certificate(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/").status_code, 200)
        run(
            self.admin.pk,
            dict(action="issue", id="", student=self.s.id, level="Русский B1"),
        )
        obj = Certificate.objects.get()
        path = f"/verify/{obj.code}"
        pdf = self.client.get(path + "?pdf=1")
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.client.logout()
        self.assertContains(self.client.get(path), "Русский B1")
        self.assertEqual(self.client.get("/api/erp").status_code, 302)

    def test_teacher_and_student_login_homework_and_rating(self):
        self.teacher.set_password("teacher-test-password")
        self.teacher.save(update_fields=["password"])
        self.s.set_password("student-test-password")
        self.s.save(update_fields=["password"])

        deadline = (tz.localdate() + timedelta(days=3)).isoformat()
        run(
            self.teacher.pk,
            {
                "action": "homework",
                "group": self.g.pk,
                "title": "Unit 5 practice",
                "description": "Complete exercises 1–3",
                "deadline": deadline,
            },
        )
        homework = Homework.objects.get(title="Unit 5 practice")

        response = self.client.post(
            "/",
            {"username": self.s.username, "password": "student-test-password"},
        )
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/api/erp").json()["me"]["role"], "student")
        response = self.client.post(
            f"/partials/homework/{homework.pk}/submit",
            {"student_comment": "Finished"},
        )
        self.assertEqual(response.status_code, 200)
        submission = HomeworkSubmission.objects.get(homework=homework, student=self.s)
        self.assertEqual(submission.status, HomeworkSubmission.Status.SUBMITTED)
        self.client.post("/logout")

        response = self.client.post(
            "/",
            {"username": self.teacher.username, "password": "teacher-test-password"},
        )
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/api/erp").json()["me"]["role"], "teacher")
        response = self.client.post(
            f"/partials/homework/grade/{submission.pk}",
            {"score": "88", "teacher_comment": "Good work"},
        )
        self.assertEqual(response.status_code, 200)
        submission.refresh_from_db()
        self.assertEqual(submission.status, HomeworkSubmission.Status.GRADED)
        self.assertEqual(submission.score, 88)

        lesson = self.slot(tz.now() - timedelta(hours=2))
        Attendance.objects.create(student=self.s, lesson=lesson, present=True, grade=0)
        self.client.post("/logout")
        self.client.post(
            "/",
            {"username": self.s.username, "password": "student-test-password"},
        )
        response = self.client.post(
            f"/partials/rate-lesson/{lesson.pk}",
            {"stars": "5", "comment": "Helpful"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["saved"])

    def test_roles_and_admin_gate(self):
        owner=User.objects.create_superuser('owner',password='temporary-test-password')
        for user in [owner,self.admin,self.teacher,self.s]:
            self.client.force_login(user)
            manager=user.role in ('admin','superadmin')
            for path in ['/admin','/admin/']:
                self.assertEqual(self.client.get(path).status_code,200 if manager else 403)
            data=self.client.get('/api/erp').json()
            self.assertEqual(data['me']['role'],user.role)
            self.assertEqual('audit' in data,user==owner)
            self.assertEqual('leads' in data,manager)
            if not manager:
                self.assertIn('error', self.client.post('/api/erp',{'action':'room','name':'403'}).json())
            self.client.post('/logout')
            self.assertEqual(self.client.get('/api/erp').status_code,302)

    def test_admin_creation_restricted(self):
        args=dict(action='admin',name='Operator',username='operator',password='test-only-random-987')
        with self.assertRaises(PermissionDenied): run(self.admin.id,args)
        owner=User.objects.create_superuser('owner',password='temporary-test-password')
        run(owner.id,args)
        self.assertEqual(User.objects.get(username='operator').role,'admin')

    def test_unassigned_student(self):
        new=User.objects.create_user('new')
        self.assertEqual([s['id'] for s in state(new)['students']],[new.id])

    def test_localized_notification_catalogs(self):
        translations = {
            "uz": "O‘rinbosar tayinlandi",
            "ru": "Назначена замена",
            "en": "Substitute assigned",
        }
        for language, expected in translations.items():
            with self.subTest(language=language), override(language):
                self.assertEqual(gettext("Назначена замена"), expected)
