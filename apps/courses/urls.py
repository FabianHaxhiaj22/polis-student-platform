from django.urls import path

from . import views

app_name = "courses"

urlpatterns = [
    path("", views.course_list, name="list"),
    path("<int:pk>/", views.course_detail, name="detail"),
    path("materials/<int:pk>/", views.material_link, name="material"),
    path("files/<str:token>/", views.material_file, name="material_file"),
]
