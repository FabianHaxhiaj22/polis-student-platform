from django.urls import path

from . import views

app_name = "timetable"

urlpatterns = [
    path("today/", views.today, name="today"),
    path("timetable/", views.week, name="week"),
]
