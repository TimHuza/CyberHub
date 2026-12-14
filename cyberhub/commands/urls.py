from django.urls import path

from . import views

app_name = "commands"

urlpatterns = [
    path("", views.library, name="library"),
    path("favorites/", views.favorites, name="favorites"),
    path("<int:pk>/", views.tab_detail, name="tab_detail"),
    path("details/<int:pk>/opened/", views.command_detail_opened, name="command_detail_opened"),
    path("details/<int:pk>/favorite/", views.set_favorite, name="set_favorite"),
]
