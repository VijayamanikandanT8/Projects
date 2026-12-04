from django.urls import path

from . import views

urlpatterns = [
    path("health/", views.health),
    path("models/", views.models_list),
]
