from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie

from conversations.models import Conversation


def landing(request):
    return render(request, "landing/index.html")


class RegisterForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        fields = ("username", "email")

    def clean_email(self):
        from django.contrib.auth import get_user_model
        email = self.cleaned_data.get("email", "")
        if email and get_user_model().objects.filter(email__iexact=email).exists():
            raise __import__("django.forms", fromlist=["ValidationError"]).ValidationError(
                "A user with this email already exists.")
        return email


def register(request):
    if request.user.is_authenticated:
        return redirect("chat")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, form.save())
        return redirect("chat")
    return render(request, "accounts/register.html", {"form": form})


@login_required
@ensure_csrf_cookie
def chat(request, pk=None):
    if pk is not None and not Conversation.objects.filter(pk=pk, user=request.user).exists():
        raise Http404
    return render(request, "chat/chat.html", {"conversation_id": pk or ""})
