from django.conf import settings
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from ai_engine.providers import provider_status


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    return Response({"status": "ok", "provider": provider_status()})


@api_view(["GET"])
def models_list(request):
    return Response({
        "default": settings.AI_DEFAULT_MODEL,
        "models": settings.AI_AVAILABLE_MODELS,
        "provider": provider_status(),
    })
