from random import Random
from datetime import datetime, time, timedelta
from django.utils import timezone as tz
from apps.services import (
    User,
    Group,
    Room,
    Lesson,
    Homework,
    Attendance,
    Enrollment,
    Payment,
    Review,
    Lead,
    AdminTask,
    MockTestResult,
    TrialLesson,
)


def seed():
    rnd = Random(62)
    today = tz.localdate()
    now = tz.localtime()

    def day(i):
        return today - timedelta(days=i)

    def hour(i, h):
        return tz.make_aware(datetime.combine(day(i), time(h)))

    def user(name, role, photo, **kw):
        return User(
            first_name=name,
            username=role + str(rnd.randrange(100000000)),
            password="!",
            role=role,
            avatar=photo,
            **kw,
        )

    User.objects.bulk_create(
        [user("Aziz Karimov", "superadmin", 12), user("Madina Akbarova", "admin", 32)]
    )
    rooms = Room.objects.bulk_create([Room(name=f"{i+101}") for i in range(5)])
    teachers = User.objects.bulk_create(
        [
            user(name, "teacher", img)
            for name, img in zip(
                [
                    "Malika Karimova",
                    "Jasur Tursunov",
                    "Dilnoza Aliyeva",
                    "Sardor Rahimov",
                    "Nargiza Sobirova",
                    "Akmal Saidov",
                    "Nigora Saidova",
                    "Aziz Qodirov",
                ],
                [47, 11, 32, 14, 49, 33, 16, 60],
            )
        ]
    )
    Review.objects.bulk_create(
        [
            Review(teacher=t, stars=5 - int(j < i + 1), month=today.replace(day=1))
            for i, t in enumerate(teachers)
            for j in range(20)
        ]
    )
    groups = []
    slots = []
    for i in range(24):
        g = Group.objects.create(
            created=day(120 if i < 22 else (23 if i == 22 else 8)),
            name=[
                "English A2",
                "IELTS",
                "Русский B1",
                "English B2",
                "Русский A1",
                "English B1",
            ][i % 6]
            + f" — {i+1:02}",
            teacher=teachers[i % 8],
            language="ru" if i % 6 in (2, 4) else "en",
            plan="package" if i % 2 else "monthly",
            price=600000,
        )
        groups.append(g)
        for d in range(-28, 9, 2):
            start = hour(d, 8 + 2 * (i // 4))
            slots.append(
                Lesson(
                    group=g,
                    room=rooms[i % 4],
                    original_teacher=g.teacher,
                    actual_teacher=g.teacher,
                    start=start,
                    end=start + timedelta(minutes=90),
                    done=d > 0,
                    earned=g.wage if d > 0 else 0,
                )
            )
    Lesson.objects.bulk_create(slots)
    names = [
        "Azizbek Aliyev",
        "Madina Usmonova",
        "Javohir Karimov",
        "Sevara Rahimova",
        "Bekzod Akbarov",
        "Shahnoza Olimova",
    ]
    students = []
    for i in range(248):
        name = (
            names[i]
            if i < 6
            else [
                "Said",
                "Dilnoza",
                "Kamol",
                "Sardor",
                "Nodira",
                "Diyor",
                "Amir",
                "Mansur",
                "Malika",
                "Olim",
                "Jasur",
                "Shaxzod",
                "Temur",
                "Alisher",
                "Yusuf",
                "Madina",
            ][i % 16]
            + " "
            + [
                "Sharipov",
                "G‘ulomov",
                "Rahimov",
                "Karimov",
                "Sobirov",
                "Aliyev",
                "Saidov",
                "Umarov",
                "Rustamov",
                "Rasulov",
                "Akbarov",
                "Qodirov",
                "Hakimov",
                "Toirov",
                "Azimov",
                "Nazarov",
            ][i // 16]
            + ("a" if i % 16 in (1, 4, 8, 15) else "")
        )
        students.append(
            user(
                name,
                "student",
                [33, 49, 60, 23, 51, 16][i % 6] if i < 6 else 0,
                balance=(
                    [-450000, -320000, 20000, -500000, 25000][i % 5]
                    if i < 12
                    else 600000
                ),
                due=day([5, 3, -1, 1, -2, -3][i % 6] if i < 12 else -24),
                phone="+998 90 " + str(1112233 + i),
            )
        )
    User.objects.bulk_create(students)
    Enrollment.objects.bulk_create(
        [
            Enrollment(
                student=s,
                group=groups[i % 24],
                start=day(120 if i < 230 else 1 + (i * 13) % 29),
                quote=600000,
            )
            for i, s in enumerate(students)
        ]
    )
    Attendance.objects.bulk_create(
        [
            Attendance(
                student=s,
                lesson=slots[i % 24 * 19 + 15],
                grade=rnd.randint(66, 100),
                charge=50000,
            )
            for i, s in enumerate(students)
        ]
    )
    MockTestResult.objects.bulk_create(
        [
            MockTestResult(
                student=students[0],
                group=groups[0],
                date=day(7 * (6 - j)),
                speaking=50 + j * 6,
                writing=60 + j * 4,
                listening=58 + j * 5,
                reading=72 + j * 3,
            )
            for j in range(7)
        ]
    )
    Homework.objects.create(
        group=groups[0], text="Student’s Book • Unit 4, exercises 1–5", deadline=day(-3)
    )
    payments = []
    for i in range(730):
        n = (
            [
                9,
                8,
                11,
                10,
                7,
                8,
                12,
                13,
                10,
                9,
                11,
                15,
                13,
                10,
                8,
                9,
                12,
                13,
                16,
                14,
                11,
                10,
                12,
                16,
                18,
                15,
                13,
                14,
                16,
                19,
            ][29 - i]
            if i < 30
            else rnd.randint(5, 13)
        )
        for j in range(n):
            payments.append(
                Payment(
                    student=rnd.choice(students),
                    date=day(i),
                    amount=rnd.choice([250000, 300000, 350000, 400000, 450000]),
                    method=rnd.choices(
                        ["cash", "Uzcard/Humo", "Payme", "Click", "transfer"],
                        [36, 27, 18, 12, 7],
                    )[0],
                )
            )
    Payment.objects.bulk_create(payments)
    for i, name in enumerate(
        [
            "Alina Kim",
            "Umid Sobirov",
            "Ali Valiyev",
            "Saida Azimova",
            "Amir Yusufov",
            "Asal Rahimova",
            "Elena Petrova",
            "Doniyor Ergashev",
        ]
    ):
        l = Lead.objects.create(
            created=day(i),
            name=name,
            phone=f"+998 93 456 78 0{i}",
            status="new" if i < 4 else "booked",
            source=["Instagram", "Telegram", "call", "walk"][i % 4],
        )
        due = now + timedelta(hours=i)
        if i >= 4:
            TrialLesson.objects.create(lead=l, start=due + timedelta(hours=2))
        AdminTask.objects.create(
            lead=l, due=due, kind="callback" if i < 4 else "remind"
        )
    for i in range(60):
        Lead.objects.create(
            name=str(students[i + 20]),
            phone=students[i + 20].phone,
            source="Instagram",
            status="lost",
            reason="—",
            created=day(1 + (i * 17 + 3 * (i % 5)) % 29 if i < 29 else i + 1),
        )
