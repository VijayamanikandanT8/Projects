import json

from django.db.models import Count, Q
from django.http import StreamingHttpResponse
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from ai_engine.service import generate_reply

from .models import Conversation, Message, MessageFeedback
from .serializers import (ConversationDetailSerializer, ConversationSerializer, FeedbackSerializer,
                          MessageCreateSerializer, MessageSerializer)
from .throttles import GenerationThrottle


def _bool(value):
    return str(value).lower() in ("1", "true", "yes")


class ConversationListCreateView(generics.ListCreateAPIView):
    serializer_class = ConversationSerializer

    def get_queryset(self):
        p = self.request.query_params
        qs = Conversation.objects.filter(user=self.request.user)
        qs = qs.filter(is_archived=_bool(p.get("archived", "false")))
        if _bool(p.get("pinned", "false")):
            qs = qs.filter(is_pinned=True)
        q = p.get("q", "").strip()
        if q:
            hits = Message.objects.filter(conversation__user=self.request.user,
                                          content__icontains=q).values("conversation_id")
            qs = qs.filter(Q(title__icontains=q) | Q(id__in=hits))
        return qs.annotate(message_count=Count("messages")).order_by("-is_pinned", "-updated_at")

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class ConversationDetailView(generics.RetrieveUpdateDestroyAPIView):
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_serializer_class(self):
        return ConversationSerializer if self.request.method == "PATCH" else ConversationDetailSerializer

    def get_queryset(self):  # other users' ids simply 404: no existence leak
        return Conversation.objects.filter(user=self.request.user).prefetch_related("messages")


def _sse(event, data):
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _respond(conversation, user_msg, assistant_msg, stream):
    events = generate_reply(conversation, assistant_msg)
    if stream:
        def body():
            if user_msg is not None:
                yield _sse("user_message", MessageSerializer(user_msg).data)
            try:
                for name, data in events:
                    yield _sse(name, data)
            finally:
                events.close()  # client disconnect -> partial reply saved as "stopped"
        resp = StreamingHttpResponse(body(), content_type="text/event-stream")
        resp["Cache-Control"] = "no-cache"
        resp["X-Accel-Buffering"] = "no"
        return resp

    error = None
    for name, data in events:
        if name == "error":
            error = data
    assistant_msg.refresh_from_db()
    payload = {"assistant_message": MessageSerializer(assistant_msg).data}
    if user_msg is not None:
        payload["user_message"] = MessageSerializer(user_msg).data
    if error:
        payload["error"] = {"code": error["code"], "message": error["message"], "details": None}
        resp = Response(payload, status=error["status"])
        if error.get("retry_after"):
            resp["Retry-After"] = str(error["retry_after"])
        return resp
    return Response(payload, status=status.HTTP_201_CREATED)


class MessageListCreateView(generics.ListAPIView):
    serializer_class = MessageSerializer
    throttle_classes = [GenerationThrottle]
    throttle_scope = "messages"

    def _conversation(self):
        return generics.get_object_or_404(Conversation, pk=self.kwargs["pk"], user=self.request.user)

    def get_queryset(self):
        return Message.objects.filter(conversation=self._conversation())

    def post(self, request, pk):
        conversation = self._conversation()
        ser = MessageCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        content = ser.validated_data["content"]
        if conversation.messages.filter(status="streaming").exists():
            return Response({"error": {"code": "busy", "message": "A response is still being generated.",
                                       "details": None}}, status=status.HTTP_409_CONFLICT)
        user_msg = Message.objects.create(conversation=conversation, role="user", content=content)
        assistant_msg = Message.objects.create(conversation=conversation, role="assistant",
                                               status="streaming")
        if conversation.title == "New chat":
            conversation.title = (content.strip().splitlines()[0].lstrip("#*>-` ").replace("**", "").strip() or "New chat")[:60]
            conversation.save(update_fields=["title", "updated_at"])
        return _respond(conversation, user_msg, assistant_msg, ser.validated_data["stream"])


class RegenerateView(APIView):
    throttle_classes = [GenerationThrottle]
    throttle_scope = "messages"

    def post(self, request, pk):
        msg = generics.get_object_or_404(Message.objects.select_related("conversation"),
                                         pk=pk, conversation__user=request.user)
        conv = msg.conversation
        if msg.role != "assistant":
            return Response({"error": {"code": "invalid", "message": "Only assistant messages can be regenerated.",
                                       "details": None}}, status=400)
        if conv.messages.order_by("-id").values_list("id", flat=True).first() != msg.id:
            return Response({"error": {"code": "invalid", "message": "Only the latest response can be regenerated.",
                                       "details": None}}, status=400)
        if msg.status == "streaming":
            return Response({"error": {"code": "busy", "message": "A response is still being generated.",
                                       "details": None}}, status=409)
        msg.status, msg.content, msg.error_message = "streaming", "", ""
        msg.input_tokens = msg.output_tokens = None
        msg.save(update_fields=["status", "content", "error_message", "input_tokens", "output_tokens"])
        return _respond(conv, None, msg, _bool(request.data.get("stream", False)))


class FeedbackView(APIView):
    def post(self, request, pk):
        msg = generics.get_object_or_404(Message, pk=pk, conversation__user=request.user)
        if msg.role != "assistant":
            return Response({"error": {"code": "invalid", "message": "Feedback applies to assistant messages.",
                                       "details": None}}, status=400)
        ser = FeedbackSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        fb, created = MessageFeedback.objects.update_or_create(
            user=request.user, message=msg, defaults=ser.validated_data)
        return Response({"id": fb.id, "rating": fb.rating, "feedback_text": fb.feedback_text},
                        status=201 if created else 200)
