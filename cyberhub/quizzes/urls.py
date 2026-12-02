from django.urls import path

from . import views

app_name = "quizzes"

urlpatterns = [
    path("", views.quiz_list, name="list"),
    path("create/", views.quiz_create, name="create"),
    path("upload/", views.quiz_upload, name="upload"),
    path("<int:pk>/", views.quiz_detail, name="detail"),
]
