from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from .helpers import make_user


class AuthTests(TestCase):
    def setUp(self):
        self.c = APIClient()

    def test_register_creates_user_profile_and_tokens(self):
        r = self.c.post("/api/auth/register/", {"username": "bob", "email": "b@x.com",
                                                "password": "Str0ng-pass-123!"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertIn("access", r.data["tokens"])
        self.assertTrue(get_user_model().objects.get(username="bob").profile)
        self.assertNotIn("password", r.data["user"])

    def test_register_rejects_weak_password_and_duplicates(self):
        r = self.c.post("/api/auth/register/", {"username": "bob", "password": "123"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["error"]["code"], "validation_error")
        make_user("carol")
        r = self.c.post("/api/auth/register/", {"username": "carol", "password": "Str0ng-pass-123!"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_login_me_and_logout_blacklists_refresh(self):
        make_user("dave", "Str0ng-pass-123!")
        r = self.c.post("/api/auth/login/", {"username": "dave", "password": "Str0ng-pass-123!"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
        self.assertEqual(self.c.get("/api/auth/me/").data["username"], "dave")
        self.assertEqual(self.c.post("/api/auth/logout/", {"refresh": r.data["refresh"]}, format="json").status_code, 205)
        self.c.credentials()
        self.assertEqual(self.c.post("/api/auth/refresh/", {"refresh": r.data["refresh"]}, format="json").status_code, 401)

    def test_bad_login_and_unauthenticated_access(self):
        make_user("erin")
        self.assertEqual(self.c.post("/api/auth/login/", {"username": "erin", "password": "nope"}, format="json").status_code, 401)
        self.assertEqual(self.c.get("/api/conversations/").status_code, 401)
        self.assertEqual(self.c.get("/api/health/").status_code, 200)
