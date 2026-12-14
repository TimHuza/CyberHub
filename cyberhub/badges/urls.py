from django.urls import path

from . import views

app_name = "badges"

urlpatterns = [
    path("", views.gallery, name="gallery"),
    path("notifications/", views.update_notifications, name="notifications"),
    path("notifications/pending/<slug:slug>/", views.pending_notification, name="pending_notification"),
    path("<slug:slug>/", views.detail, name="detail"),
    path("<slug:slug>/feature/", views.feature, name="feature"),
]
