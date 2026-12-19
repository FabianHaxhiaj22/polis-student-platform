from django.urls import path

from . import views

app_name = "campus"

urlpatterns = [
    path("", views.campus_map, name="map"),
    path("buildings/<int:pk>/floors/<int:floor>/", views.floor, name="floor"),
    path("rooms/<int:pk>/", views.room, name="room"),
]
