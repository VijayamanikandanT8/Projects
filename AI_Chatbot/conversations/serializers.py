from django.conf import settings
from rest_framework import serializers

from ai_engine.modes import MODE_CHOICES

from .models import Conversation, Message


class MessageSerializer(serializers.ModelSerializer):
    token_usage = serializers.IntegerField(read_only=True)

    class Meta:
        model = Message
        fields = ["id", "role", "content", "status", "error_message", "token_usage", "created_at"]


class ConversationSerializer(serializers.ModelSerializer):
    message_count = serializers.IntegerField(read_only=True, default=0)
    mode = serializers.ChoiceField(choices=MODE_CHOICES, required=False)

    class Meta:
        model = Conversation
        fields = ["id", "title", "mode", "model_name", "is_pinned", "is_archived",
                  "message_count", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_title(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Title cannot be blank.")
        return value

    def validate_model_name(self, value):
        if value and value not in settings.AI_AVAILABLE_MODELS:
            raise serializers.ValidationError(
                f"Unknown model. Choose one of: {', '.join(settings.AI_AVAILABLE_MODELS)}")
        return value


class ConversationDetailSerializer(ConversationSerializer):
    messages = MessageSerializer(many=True, read_only=True)

    class Meta(ConversationSerializer.Meta):
        fields = ConversationSerializer.Meta.fields + ["messages"]


class MessageCreateSerializer(serializers.Serializer):
    content = serializers.CharField(max_length=settings.MAX_MESSAGE_CHARS, trim_whitespace=True)
    stream = serializers.BooleanField(default=False)


class FeedbackSerializer(serializers.Serializer):
    rating = serializers.ChoiceField(choices=[1, -1])
    feedback_text = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")
