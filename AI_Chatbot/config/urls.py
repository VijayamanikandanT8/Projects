from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from core import pages

urlpatterns = [
    path("", pages.landing, name="landing"),
    path("accounts/login/", auth_views.LoginView.as_view(template_name="accounts/login.html",
                                                          redirect_authenticated_user=True), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/register/", pages.register, name="register"),
    path("chat/", pages.chat, name="chat"),
    path("chat/<int:pk>/", pages.chat, name="chat-detail"),
    path("admin/", admin.site.urls),
    path("api/auth/", include("accounts.urls")),
    path("api/", include("core.urls")),
    path("api/", include("conversations.urls")),
]
