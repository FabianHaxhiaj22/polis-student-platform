from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("health/", views.health, name="health"),
    path("student/", views.student_dashboard, name="student_dashboard"),
    path("professor/", views.professor_dashboard, name="professor_dashboard"),
    path("staff/", views.staff_dashboard, name="staff_dashboard"),
]
