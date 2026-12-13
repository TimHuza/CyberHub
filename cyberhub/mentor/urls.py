from django.urls import path

from . import views

app_name = "mentor"

urlpatterns = [
    path("", views.chat, name="chat"),
    path("<int:conversation_id>/", views.chat, name="conversation"),
    path("<int:conversation_id>/rename/", views.rename_conversation, name="rename_conversation"),
    path("<int:conversation_id>/delete/", views.delete_conversation, name="delete_conversation"),
]
