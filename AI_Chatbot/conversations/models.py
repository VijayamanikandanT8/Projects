from django.conf import settings
from django.db import models

from ai_engine.modes import MODE_CHOICES


class Conversation(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conversations")
    title = models.CharField(max_length=200, default="New chat")
    mode = models.CharField(max_length=20, choices=MODE_CHOICES, default="general")
    model_name = models.CharField(max_length=100, blank=True)
    is_pinned = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)
    summary = models.TextField(blank=True)  # rolling summary of older turns
    summary_upto_id = models.BigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_pinned", "-updated_at"]
        indexes = [models.Index(fields=["user", "-updated_at"]),
                   models.Index(fields=["user", "is_pinned"])]

    def __str__(self):
        return f"{self.title} ({self.user_id})"


class Message(models.Model):
    ROLES = [("user", "User"), ("assistant", "Assistant")]
    STATUSES = [("complete", "Complete"), ("streaming", "Streaming"),
                ("error", "Error"), ("stopped", "Stopped")]
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=10, choices=ROLES)
    content = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="complete")
    error_message = models.CharField(max_length=500, blank=True)
    input_tokens = models.PositiveIntegerField(null=True, blank=True)
    output_tokens = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["conversation", "id"])]

    @property
    def token_usage(self):
        if self.input_tokens is None and self.output_tokens is None:
            return None
        return (self.input_tokens or 0) + (self.output_tokens or 0)


class MessageFeedback(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="feedback")
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="feedback")
    rating = models.SmallIntegerField(choices=[(1, "Helpful"), (-1, "Not helpful")])
    feedback_text = models.CharField(max_length=1000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "message"], name="one_feedback_per_user_message")]
