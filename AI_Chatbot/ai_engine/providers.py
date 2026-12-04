"""LLM provider abstraction. Any OpenAI-compatible API (Groq, OpenAI, OpenRouter,
Ollama...) works through OpenAICompatProvider; other vendors can add an adapter by
subclassing BaseProvider. Real provider failures are raised, never papered over."""
import logging
from dataclasses import dataclass
from typing import Iterator, Optional

from django.conf import settings

logger = logging.getLogger(__name__)

MOCK_LABEL = "[MOCK MODE - this is NOT real AI output]"


class ProviderError(Exception):
    STATUS = {"config": 503, "auth": 502, "rate_limit": 429, "timeout": 504,
              "invalid_request": 400, "connection": 502, "server": 502}

    def __init__(self, kind, message, retry_after=None):
        super().__init__(message)
        self.kind, self.message, self.retry_after = kind, message, retry_after

    @property
    def status_code(self):
        return self.STATUS.get(self.kind, 502)


@dataclass
class StreamEvent:
    text: str = ""
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None


class BaseProvider:
    name = "base"
    is_mock = False

    def stream(self, messages, model, temperature=None, max_tokens=None) -> Iterator[StreamEvent]:
        raise NotImplementedError

    def complete(self, messages, model, **kw):
        """Non-streaming helper built on stream(). Returns (text, input_tokens, output_tokens)."""
        parts, tin, tout = [], None, None
        for ev in self.stream(messages, model, **kw):
            parts.append(ev.text)
            tin = ev.input_tokens if ev.input_tokens is not None else tin
            tout = ev.output_tokens if ev.output_tokens is not None else tout
        return "".join(parts), tin, tout


def _usage_from_chunk(chunk):
    usage = getattr(chunk, "usage", None)
    if usage is None:  # Groq reports usage under x_groq in the final chunk
        extra = getattr(chunk, "model_extra", None) or {}
        usage = (extra.get("x_groq") or {}).get("usage")
    if usage is None:
        return None, None
    get = (lambda k: usage.get(k)) if isinstance(usage, dict) else (lambda k: getattr(usage, k, None))
    return get("prompt_tokens"), get("completion_tokens")


class OpenAICompatProvider(BaseProvider):
    def __init__(self, name, api_key, base_url, timeout, stream_usage=True):
        import openai
        self._openai = openai
        self.name = name
        self.stream_usage = stream_usage
        self.client = openai.OpenAI(api_key=api_key, base_url=base_url,
                                    timeout=timeout, max_retries=1)

    def _wrap(self, exc):
        o = self._openai
        if isinstance(exc, o.APITimeoutError):
            return ProviderError("timeout", "The AI provider timed out. Please try again.")
        if isinstance(exc, o.APIConnectionError):
            return ProviderError("connection", "Could not reach the AI provider. Check your network and AI_BASE_URL.")
        if isinstance(exc, (o.AuthenticationError, o.PermissionDeniedError)):
            return ProviderError("auth", "The AI provider rejected the API key. Check AI_API_KEY.")
        if isinstance(exc, o.RateLimitError):
            retry = None
            try:
                retry = exc.response.headers.get("retry-after")
            except Exception:
                pass
            return ProviderError("rate_limit", "The AI provider rate limit was reached. Please wait and retry.", retry)
        if isinstance(exc, (o.BadRequestError, o.UnprocessableEntityError, o.NotFoundError)):
            return ProviderError("invalid_request", f"The provider rejected the request: {getattr(exc, 'message', exc)}")
        return ProviderError("server", "The AI provider returned an unexpected error.")

    def stream(self, messages, model, temperature=None, max_tokens=None):
        kwargs = {"model": model, "messages": messages, "stream": True}
        if temperature is not None:
            kwargs["temperature"] = temperature
        if max_tokens:
            kwargs["max_tokens"] = max_tokens
        use_usage = self.stream_usage
        for _ in range(2):
            if use_usage:
                kwargs["stream_options"] = {"include_usage": True}
            else:
                kwargs.pop("stream_options", None)
            try:
                for chunk in self.client.chat.completions.create(**kwargs):
                    if chunk.choices:
                        text = chunk.choices[0].delta.content
                        if text:
                            yield StreamEvent(text=text)
                    tin, tout = _usage_from_chunk(chunk)
                    if tin is not None or tout is not None:
                        yield StreamEvent(input_tokens=tin, output_tokens=tout)
                return
            except self._openai.BadRequestError as exc:
                if use_usage and "stream_options" in str(exc):
                    use_usage = False  # this model/provider doesn't support it: retry once
                    continue
                raise self._wrap(exc) from exc
            except ProviderError:
                raise
            except Exception as exc:
                raise self._wrap(exc) from exc


class MockProvider(BaseProvider):
    """Dev/test-only. Always labelled; never reports token usage."""
    name = "mock"
    is_mock = True

    def __init__(self, reason=""):
        self.reason = reason

    def stream(self, messages, model, temperature=None, max_tokens=None):
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        note = f" ({self.reason})" if self.reason else ""
        text = f"{MOCK_LABEL}{note}\n\nYou said: {last[:500]}"
        for word in text.split(" "):
            yield StreamEvent(text=word + " ")


def get_provider():
    name = settings.AI_PROVIDER
    if name == "mock":
        return MockProvider("AI_PROVIDER=mock")
    if not settings.AI_API_KEY:
        return MockProvider(f"No AI_API_KEY configured for provider '{name}'. Add it to .env")
    return OpenAICompatProvider(name, settings.AI_API_KEY, settings.AI_BASE_URL,
                                settings.AI_TIMEOUT_SECONDS, settings.AI_STREAM_USAGE)


def provider_status():
    """Safe to expose: never includes the key."""
    configured = settings.AI_PROVIDER != "mock" and bool(settings.AI_API_KEY)
    return {"name": settings.AI_PROVIDER, "configured": configured, "mock_mode": not configured,
            "base_url": settings.AI_BASE_URL, "default_model": settings.AI_DEFAULT_MODEL}
