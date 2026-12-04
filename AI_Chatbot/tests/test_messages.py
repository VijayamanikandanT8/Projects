import json
from unittest.mock import patch

from django.test import TestCase, override_settings

from ai_engine.models import UsageRecord
from ai_engine.providers import MOCK_LABEL, ProviderError
from ai_engine.service import generate_reply
from conversations.models import Conversation, Message, MessageFeedback
from .helpers import FakeProvider, client_for, make_user

PATCH = "ai_engine.service.get_provider"


def parse_sse(raw):
    events = []
    for block in raw.strip().split("\n\n"):
        name, data = block.split("\n")
        events.append((name[7:], json.loads(data[6:])))
    return events


class MessageTests(TestCase):
    def setUp(self):
        self.user = make_user("alice")
        self.c = client_for(self.user)
        self.conv = Conversation.objects.create(user=self.user)
        self.url = f"/api/conversations/{self.conv.id}/messages/"

    def test_non_streaming_reply_usage_and_title(self):
        fake = FakeProvider()
        with patch(PATCH, return_value=fake):
            r = self.c.post(self.url, {"content": "What is Django?"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["assistant_message"]["content"], "Hello world")
        self.assertEqual(r.data["assistant_message"]["token_usage"], 12)
        self.conv.refresh_from_db()
        self.assertEqual(self.conv.title, "What is Django?")
        self.assertEqual(UsageRecord.objects.get().input_tokens, 10)
        self.assertEqual(fake.calls[0][0]["role"], "system")
        self.assertEqual(fake.calls[0][-1], {"role": "user", "content": "What is Django?"})

    def test_context_includes_previous_turns(self):
        fake = FakeProvider()
        with patch(PATCH, return_value=fake):
            self.c.post(self.url, {"content": "first"}, format="json")
            self.c.post(self.url, {"content": "second"}, format="json")
        roles = [m["role"] for m in fake.calls[1]]
        self.assertEqual(roles, ["system", "user", "assistant", "user"])

    def test_streaming_sse(self):
        with patch(PATCH, return_value=FakeProvider(chunks=("A", "B", "C"))):
            r = self.c.post(self.url, {"content": "hi", "stream": True}, format="json")
            raw = b"".join(r.streaming_content).decode()
        self.assertEqual(r["Content-Type"], "text/event-stream")
        names = [n for n, _ in parse_sse(raw)]
        self.assertEqual(names, ["user_message", "start", "delta", "delta", "delta", "done"])
        self.assertEqual(Message.objects.get(role="assistant").content, "ABC")

    def test_provider_failure_is_surfaced_not_faked(self):
        err = ProviderError("rate_limit", "Rate limit hit", retry_after="7")
        with patch(PATCH, return_value=FakeProvider(error=err)):
            r = self.c.post(self.url, {"content": "hi"}, format="json")
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r["Retry-After"], "7")
        self.assertEqual(r.data["error"]["code"], "rate_limit")
        a = Message.objects.get(role="assistant")
        self.assertEqual((a.status, a.content), ("error", ""))
        self.assertFalse(UsageRecord.objects.exists())

    def test_failure_status_mapping(self):
        for kind, code in [("timeout", 504), ("invalid_request", 400), ("auth", 502), ("connection", 502)]:
            conv = Conversation.objects.create(user=self.user)
            with patch(PATCH, return_value=FakeProvider(error=ProviderError(kind, "x"))):
                r = self.c.post(f"/api/conversations/{conv.id}/messages/", {"content": "hi"}, format="json")
            self.assertEqual(r.status_code, code, kind)

    def test_midstream_failure_keeps_partial_and_emits_error_event(self):
        prov = FakeProvider(chunks=("part", "ial", "!"), error=ProviderError("connection", "dropped"), fail_after=2)
        with patch(PATCH, return_value=prov):
            r = self.c.post(self.url, {"content": "hi", "stream": True}, format="json")
            events = parse_sse(b"".join(r.streaming_content).decode())
        self.assertEqual(events[-1][0], "error")
        a = Message.objects.get(role="assistant")
        self.assertEqual((a.status, a.content), ("error", "partial"))

    def test_client_disconnect_saves_partial_as_stopped(self):
        a = Message.objects.create(conversation=self.conv, role="assistant", status="streaming")
        gen = generate_reply(self.conv, a, FakeProvider(chunks=("one", "two", "three")))
        next(gen); next(gen)  # start + first delta
        gen.close()
        a.refresh_from_db()
        self.assertEqual((a.status, a.content), ("stopped", "one"))

    def test_input_validation(self):
        for body in [{}, {"content": ""}, {"content": "   "}, {"content": "x" * 20001}]:
            self.assertEqual(self.c.post(self.url, body, format="json").status_code, 400)
        self.assertFalse(Message.objects.exists())

    def test_busy_conversation_rejected(self):
        Message.objects.create(conversation=self.conv, role="assistant", status="streaming")
        self.assertEqual(self.c.post(self.url, {"content": "hi"}, format="json").status_code, 409)

    def test_message_list_paginated(self):
        for i in range(25):
            Message.objects.create(conversation=self.conv, role="user", content=str(i))
        r = self.c.get(self.url)
        self.assertEqual((r.data["count"], len(r.data["results"])), (25, 20))

    def test_regenerate_latest_only(self):
        with patch(PATCH, return_value=FakeProvider(chunks=("v1",))):
            r = self.c.post(self.url, {"content": "hi"}, format="json")
        aid = r.data["assistant_message"]["id"]
        with patch(PATCH, return_value=FakeProvider(chunks=("v2",))):
            r2 = self.c.post(f"/api/messages/{aid}/regenerate/", {}, format="json")
        self.assertEqual(r2.data["assistant_message"]["content"], "v2")
        self.assertEqual(Message.objects.filter(role="assistant").count(), 1)
        uid = r.data["user_message"]["id"]
        self.assertEqual(self.c.post(f"/api/messages/{uid}/regenerate/", {}, format="json").status_code, 400)
        with patch(PATCH, return_value=FakeProvider()):
            self.c.post(self.url, {"content": "again"}, format="json")
        self.assertEqual(self.c.post(f"/api/messages/{aid}/regenerate/", {}, format="json").status_code, 400)

    def test_feedback_upsert_and_validation(self):
        a = Message.objects.create(conversation=self.conv, role="assistant", content="x")
        u = Message.objects.create(conversation=self.conv, role="user", content="y")
        self.assertEqual(self.c.post(f"/api/messages/{a.id}/feedback/", {"rating": 1}, format="json").status_code, 201)
        r = self.c.post(f"/api/messages/{a.id}/feedback/", {"rating": -1, "feedback_text": "meh"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(MessageFeedback.objects.get().rating, -1)
        self.assertEqual(self.c.post(f"/api/messages/{a.id}/feedback/", {"rating": 5}, format="json").status_code, 400)
        self.assertEqual(self.c.post(f"/api/messages/{u.id}/feedback/", {"rating": 1}, format="json").status_code, 400)

    def test_delete_conversation_cascades(self):
        with patch(PATCH, return_value=FakeProvider()):
            r = self.c.post(self.url, {"content": "hi"}, format="json")
        self.c.post(f"/api/messages/{r.data['assistant_message']['id']}/feedback/", {"rating": 1}, format="json")
        self.c.delete(f"/api/conversations/{self.conv.id}/")
        self.assertEqual((Message.objects.count(), MessageFeedback.objects.count()), (0, 0))
        self.assertEqual(UsageRecord.objects.get().conversation, None)  # usage kept for analytics

    @override_settings(AI_PROVIDER="groq", AI_API_KEY="")
    def test_missing_key_uses_clearly_labelled_mock(self):
        r = self.c.post(self.url, {"content": "hello"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertIn(MOCK_LABEL, r.data["assistant_message"]["content"])
        self.assertIn("AI_API_KEY", r.data["assistant_message"]["content"])
        self.assertFalse(UsageRecord.objects.exists())
        self.assertTrue(self.c.get("/api/health/").data["provider"]["mock_mode"])


class ContextWindowTests(TestCase):
    @override_settings(AI_CONTEXT_TOKEN_BUDGET=300)
    def test_old_turns_summarized_and_recent_kept(self):
        user = make_user("alice")
        c = client_for(user)
        conv = Conversation.objects.create(user=user)
        for i in range(6):
            Message.objects.create(conversation=conv, role="user", content=f"old-{i} " + "z" * 400)
            Message.objects.create(conversation=conv, role="assistant", content="ans " + "z" * 400)
        fake = FakeProvider(chunks=("ok",))
        orig = fake.stream

        def stream(messages, model, **kw):  # summarization call returns a summary
            if "Summarize the conversation" in messages[0]["content"]:
                return iter([__import__("ai_engine.providers", fromlist=["StreamEvent"]).StreamEvent(text="SUMMARY-TEXT")])
            return orig(messages, model, **kw)
        fake.stream = stream
        with patch(PATCH, return_value=fake):
            c.post(f"/api/conversations/{conv.id}/messages/", {"content": "latest question"}, format="json")
        conv.refresh_from_db()
        self.assertEqual(conv.summary, "SUMMARY-TEXT")
        sent = fake.calls[-1]
        self.assertIn("SUMMARY-TEXT", sent[0]["content"])
        self.assertEqual(sent[-1]["content"], "latest question")
        self.assertLess(len(sent), 14)
