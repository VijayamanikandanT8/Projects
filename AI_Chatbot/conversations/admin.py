from django.contrib import admin

from ai_engine.models import UsageRecord

from .models import Conversation, MessageFeedback


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    """Metadata only: message content and summaries are private to the user."""
    list_display = ("id", "user", "mode", "model_name", "is_pinned", "is_archived", "updated_at")
    list_filter = ("mode", "is_archived")
    fields = ("user", "mode", "model_name", "is_pinned", "is_archived", "created_at", "updated_at")
    readonly_fields = fields

    def has_add_permission(self, request):
        return False


@admin.register(MessageFeedback)
class FeedbackAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "rating", "created_at")


@admin.register(UsageRecord)
class UsageAdmin(admin.ModelAdmin):
    list_display = ("user", "provider", "model", "input_tokens", "output_tokens", "created_at")
    list_filter = ("provider", "model")
