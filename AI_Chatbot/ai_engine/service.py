"""Generation orchestrator shared by the streaming and non-streaming endpoints.
generate_reply() is a generator of (event, data) tuples and always persists the
assistant message: complete, error (with partial text kept) or stopped (client left)."""
import logging

from django.conf import settings
from django.utils import timezone

from .context import build_context
from .models import UsageRecord
from .providers import ProviderError, get_provider

logger = logging.getLogger(__name__)


def _save(msg, status, content, error="", tin=None, tout=None):
    msg.status, msg.content, msg.error_message = status, content, error
    msg.input_tokens, msg.output_tokens = tin, tout
    msg.save(update_fields=["status", "content", "error_message", "input_tokens", "output_tokens"])
    type(msg.conversation).objects.filter(pk=msg.conversation_id).update(updated_at=timezone.now())


def generate_reply(conversation, assistant_message, provider=None):
    provider = provider or get_provider()
    model = conversation.model_name or settings.AI_DEFAULT_MODEL
    yield "start", {"message_id": assistant_message.id, "model": model,
                    "provider": provider.name, "mock_mode": provider.is_mock}
    parts, tin, tout = [], None, None
    try:
        messages = build_context(conversation, assistant_message.id, provider, model)
        for ev in provider.stream(messages, model, max_tokens=settings.AI_MAX_OUTPUT_TOKENS):
            if ev.text:
                parts.append(ev.text)
                yield "delta", {"text": ev.text}
            tin = ev.input_tokens if ev.input_tokens is not None else tin
            tout = ev.output_tokens if ev.output_tokens is not None else tout
        content = "".join(parts)
        if not content.strip():
            raise ProviderError("server", "The AI provider returned an empty response.")
    except ProviderError as exc:
        logger.warning("Provider error kind=%s provider=%s", exc.kind, provider.name)
        _save(assistant_message, "error", "".join(parts), exc.message)
        yield "error", {"code": exc.kind, "message": exc.message, "retry_after": exc.retry_after,
                        "status": exc.status_code}
        return
    except GeneratorExit:
        _save(assistant_message, "stopped", "".join(parts))
        raise
    _save(assistant_message, "complete", content, "", tin, tout)
    if not provider.is_mock:
        UsageRecord.objects.create(user=conversation.user, conversation=conversation,
                                   provider=provider.name, model=model,
                                   input_tokens=tin, output_tokens=tout)
    yield "done", {"message_id": assistant_message.id,
                   "input_tokens": tin, "output_tokens": tout, "status": "complete"}
