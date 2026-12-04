from django.test import TestCase

from conversations.models import Conversation, Message
from .helpers import client_for, make_user


class ConversationApiTests(TestCase):
    def setUp(self):
        self.alice, self.bob = make_user("alice"), make_user("bob")
        self.c = client_for(self.alice)

    def test_create_list_rename_pin_archive_delete(self):
        r = self.c.post("/api/conversations/", {"title": "Plan", "mode": "coding"}, format="json")
        self.assertEqual(r.status_code, 201)
        cid = r.data["id"]
        r = self.c.patch(f"/api/conversations/{cid}/", {"title": "Renamed", "is_pinned": True}, format="json")
        self.assertEqual((r.data["title"], r.data["is_pinned"]), ("Renamed", True))
        self.assertEqual(self.c.get("/api/conversations/").data["count"], 1)
        self.c.patch(f"/api/conversations/{cid}/", {"is_archived": True}, format="json")
        self.assertEqual(self.c.get("/api/conversations/").data["count"], 0)
        self.assertEqual(self.c.get("/api/conversations/?archived=true").data["count"], 1)
        self.assertEqual(self.c.delete(f"/api/conversations/{cid}/").status_code, 204)
        self.assertFalse(Conversation.objects.exists())

    def test_validation(self):
        self.assertEqual(self.c.post("/api/conversations/", {"mode": "bogus"}, format="json").status_code, 400)
        self.assertEqual(self.c.post("/api/conversations/", {"model_name": "not-a-model"}, format="json").status_code, 400)
        self.assertEqual(self.c.post("/api/conversations/", {"title": "   "}, format="json").status_code, 400)

    def test_ownership_isolation(self):
        conv = Conversation.objects.create(user=self.bob, title="secret")
        m = Message.objects.create(conversation=conv, role="assistant", content="x")
        for method, url in [("get", f"/api/conversations/{conv.id}/"), ("patch", f"/api/conversations/{conv.id}/"),
                            ("delete", f"/api/conversations/{conv.id}/"), ("get", f"/api/conversations/{conv.id}/messages/"),
                            ("post", f"/api/conversations/{conv.id}/messages/"), ("post", f"/api/messages/{m.id}/regenerate/"),
                            ("post", f"/api/messages/{m.id}/feedback/")]:
            self.assertEqual(getattr(self.c, method)(url, {"content": "hi", "rating": 1}, format="json").status_code, 404, url)
        self.assertEqual(self.c.get("/api/conversations/").data["count"], 0)
        self.assertTrue(Conversation.objects.filter(pk=conv.pk).exists())

    def test_search_by_title_and_message_content_only_own(self):
        a = Conversation.objects.create(user=self.alice, title="Recipes")
        b = Conversation.objects.create(user=self.alice, title="Other")
        Message.objects.create(conversation=b, role="user", content="how to bake a quiche")
        Conversation.objects.create(user=self.bob, title="quiche")
        ids = {x["id"] for x in self.c.get("/api/conversations/?q=quiche").data["results"]}
        self.assertEqual(ids, {b.id})
        self.assertEqual({x["id"] for x in self.c.get("/api/conversations/?q=recip").data["results"]}, {a.id})

    def test_pinned_first_and_message_count(self):
        Conversation.objects.create(user=self.alice, title="old")
        p = Conversation.objects.create(user=self.alice, title="pinned", is_pinned=True)
        Message.objects.create(conversation=p, role="user", content="hi")
        res = self.c.get("/api/conversations/").data["results"]
        self.assertEqual(res[0]["id"], p.id)
        self.assertEqual(res[0]["message_count"], 1)
