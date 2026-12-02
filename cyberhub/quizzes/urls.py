from django.urls import path

from . import views

app_name = "quizzes"

urlpatterns = [
    path("", views.quiz_list, name="list"),
    path("create/", views.quiz_create, name="create"),
    path("upload/", views.quiz_upload, name="upload"),
    path("<int:pk>/", views.quiz_detail, name="detail"),
    path("<int:pk>/pin/", views.quiz_pin, name="pin"),
    # Delete works on the request (every table row has one); its quiz, if any, goes with it.
    path("requests/<int:pk>/delete/", views.quiz_request_delete, name="delete"),
]
