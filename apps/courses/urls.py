from django.urls import path

from . import views

app_name = "courses"

urlpatterns = [
    path("", views.course_list, name="list"),
    path("<int:pk>/", views.course_detail, name="detail"),
    path("<int:pk>/materials/new/", views.material_upload, name="material_upload"),
    path("materials/<int:pk>/", views.material_link, name="material"),
    path("materials/<int:pk>/delete/", views.material_delete, name="material_delete"),
    path("files/<str:token>/", views.material_file, name="material_file"),
]
