"""Builds the message list sent to the provider within a token budget. Older turns that
no longer fit are folded into a stored rolling summary (conversation.summary)."""
import logging

from django.conf import settings
from django.db.models import Q

from .modes import system_prompt_for
from .providers import ProviderError

logger = logging.getLogger(__name__)


def estimate_tokens(text):
    return len(text) // 4 + 4  # rough heuristic; real usage comes from the provider


def _summarize(conversation, provider, model, messages):
    transcript = "\n".join(f"{m['role'].upper()}: {m['content'][:2000]}" for m in messages)
    prior = f"Existing summary:\n{conversation.summary}\n\n" if conversation.summary else ""
    prompt = [
        {"role": "system", "content": "Summarize the conversation concisely, keeping facts, "
                                      "decisions, names and open questions. Output only the summary."},
        {"role": "user", "content": f"{prior}New messages to fold in:\n{transcript}"},
    ]
    text, _, _ = provider.complete(prompt, model, max_tokens=400)
    return text.strip()


def build_context(conversation, before_message_id, provider, model):
    from conversations.models import Message
    history = list(
        Message.objects.filter(conversation=conversation, id__lt=before_message_id)
        .filter(Q(role="user") | Q(role="assistant", status="complete"))
        .exclude(content="").order_by("id").values("id", "role", "content"))

    system = system_prompt_for(conversation.mode)
    remaining = settings.AI_CONTEXT_TOKEN_BUDGET - estimate_tokens(system)
    recent, used = [], 0
    for m in reversed(history):
        cost = estimate_tokens(m["content"])
        if recent and used + cost > remaining:
            break
        recent.append(m)
        used += cost
    recent.reverse()
    older = history[:len(history) - len(recent)]

    if older and not provider.is_mock:
        done_upto = conversation.summary_upto_id or 0
        fresh = [m for m in older if m["id"] > done_upto]
        if fresh:
            try:
                conversation.summary = _summarize(conversation, provider, model, fresh)
                conversation.summary_upto_id = older[-1]["id"]
                conversation.save(update_fields=["summary", "summary_upto_id"])
            except ProviderError as exc:
                logger.warning("Summarization skipped (%s)", exc.kind)
    if older and conversation.summary and (conversation.summary_upto_id or 0) <= older[-1]["id"]:
        system += f"\n\nSummary of earlier conversation (background only):\n{conversation.summary}"

    return [{"role": "system", "content": system}] + [
        {"role": m["role"], "content": m["content"]} for m in recent]
