from django.conf import settings
from django.conf.urls.static import static
from django.urls import path
from apps import views

urlpatterns = [
    path("", views.home),
    path("admin", views.management),
    path("admin/", views.management),
    path("api/erp", views.api),
    path("logout", views.signout),
    path("verify/<uuid:code>", views.verify),
    path("manifest.json", views.manifest),
    path("service-worker.js", views.service_worker),
    path("sw.js", views.service_worker),
    path("api/push/subscribe", views.push_subscribe),
    path("api/push/unsubscribe", views.push_unsubscribe),
    path("partials/notifications", views.notifications_partial),
    path("api/notifications/<int:pk>/read", views.notification_read),
    path("api/notifications/read-all", views.notification_read_all),
    path("partials/rate-lesson/<int:lesson_id>", views.rate_lesson_partial),
    path("partials/homework", views.homework_partial),
    path("partials/homework/<int:hw_id>/submit", views.homework_submit_partial),
    path("partials/homework/<int:hw_id>/submissions", views.homework_submissions_partial),
    path("partials/homework/grade/<int:sub_id>", views.homework_grade_partial),
]

if settings.MEDIA_URL and settings.MEDIA_ROOT:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
