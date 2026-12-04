from django.test import TestCase
from django.urls import reverse

from conversations.models import Conversation
from .helpers import make_user


class PageTests(TestCase):
    def test_landing_renders_with_brand_copy(self):
        r = self.client.get("/")
        self.assertContains(r, "Intelligence That")
        self.assertContains(r, "Beyond Conversations. Into Intelligence.")

    def test_chat_requires_login(self):
        r = self.client.get("/chat/")
        self.assertRedirects(r, "/accounts/login/?next=/chat/")

    def test_register_logs_in_and_redirects(self):
        r = self.client.post("/accounts/register/", {"username": "zed", "email": "z@x.com",
                             "password1": "Str0ng-pass-123!", "password2": "Str0ng-pass-123!"})
        self.assertRedirects(r, "/chat/")
        self.assertEqual(self.client.get("/chat/").status_code, 200)

    def test_register_errors_shown(self):
        r = self.client.post("/accounts/register/", {"username": "zed", "password1": "123", "password2": "123"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "form-error")

    def test_login_logout_flow(self):
        make_user("amy", "Str0ng-pass-123!")
        r = self.client.post("/accounts/login/", {"username": "amy", "password": "Str0ng-pass-123!"})
        self.assertRedirects(r, "/chat/")
        r = self.client.post("/accounts/logout/")
        self.assertRedirects(r, "/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/chat/").status_code, 302)

    def test_chat_page_has_composer_and_sets_csrf_cookie(self):
        make_user("amy", "Str0ng-pass-123!")
        self.client.login(username="amy", password="Str0ng-pass-123!")
        r = self.client.get("/chat/")
        self.assertContains(r, 'id="input"')
        self.assertIn("csrftoken", r.cookies)

    def test_cannot_open_other_users_conversation_page(self):
        other = make_user("bob")
        conv = Conversation.objects.create(user=other)
        make_user("amy", "Str0ng-pass-123!")
        self.client.login(username="amy", password="Str0ng-pass-123!")
        self.assertEqual(self.client.get(f"/chat/{conv.id}/").status_code, 404)

    def test_session_api_requires_csrf_but_works_with_it(self):
        from rest_framework.test import APIClient
        u = make_user("amy", "Str0ng-pass-123!")
        c = APIClient(enforce_csrf_checks=True)
        c.login(username="amy", password="Str0ng-pass-123!")
        self.assertEqual(c.post("/api/conversations/", {}, format="json").status_code, 403)
        c.get("/chat/")  # sets cookie via ensure_csrf_cookie
        token = c.cookies["csrftoken"].value
        self.assertEqual(c.post("/api/conversations/", {}, format="json", HTTP_X_CSRFTOKEN=token).status_code, 201)
