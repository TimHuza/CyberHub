from django.urls import path

from . import views

app_name = "quizzes"

urlpatterns = [
    path("", views.home, name="home"),
    path("list/", views.quiz_list, name="list"),
    path("list/updates/", views.quiz_list_updates, name="list-updates"),
    path("create/", views.quiz_create, name="create"),
    path("upload/", views.quiz_upload, name="upload"),
    path("<int:pk>/", views.quiz_detail, name="detail"),
    path("<int:pk>/pin/", views.quiz_pin, name="pin"),
    path("<int:pk>/start/", views.quiz_start, name="start"),
    path("<int:pk>/take/", views.quiz_take, name="take"),
    path("<int:pk>/next/", views.quiz_next, name="next"),
    path("<int:pk>/result/", views.quiz_result, name="result"),
    path("requests/<int:pk>/retry/", views.quiz_request_retry, name="retry"),
    # Delete works on the request (every table row has one) and moves it, with its quiz, to the Bin.
    path("requests/<int:pk>/delete/", views.quiz_request_delete, name="delete"),
    path("progress/", views.quiz_progress, name="progress"),
    path("settings/", views.qef_settings, name="settings"),
    path("bin/<int:pk>/restore/", views.bin_restore, name="bin_restore"),
    path("bin/<int:pk>/delete/", views.bin_delete, name="bin_delete"),
]
