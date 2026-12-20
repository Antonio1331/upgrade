from django.urls import path
from apps import views

urlpatterns = [
    path("", views.home),
    path("admin", views.management),
    path("admin/", views.management),
    path("api/erp", views.api),
    path("logout", views.signout),
    path("verify/<uuid:code>", views.verify),
]
