from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from ai_engine.providers import BaseProvider, StreamEvent


class FakeProvider(BaseProvider):
    name = "fake"
    is_mock = False

    def __init__(self, chunks=("Hello", " world"), usage=(10, 2), error=None, fail_after=None):
        self.chunks, self.usage, self.error, self.fail_after = chunks, usage, error, fail_after
        self.calls = []

    def stream(self, messages, model, temperature=None, max_tokens=None):
        self.calls.append(messages)
        if self.error and self.fail_after is None:
            raise self.error
        for i, c in enumerate(self.chunks):
            if self.error and i == self.fail_after:
                raise self.error
            yield StreamEvent(text=c)
        if self.usage:
            yield StreamEvent(input_tokens=self.usage[0], output_tokens=self.usage[1])


def make_user(username="alice", password="Str0ng-pass-123!"):
    return get_user_model().objects.create_user(username=username, password=password)


def client_for(user):
    c = APIClient()
    c.force_authenticate(user)
    return c
