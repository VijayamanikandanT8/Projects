from django.urls import path

from . import views

urlpatterns = [
    path("conversations/", views.ConversationListCreateView.as_view()),
    path("conversations/<int:pk>/", views.ConversationDetailView.as_view()),
    path("conversations/<int:pk>/messages/", views.MessageListCreateView.as_view()),
    path("messages/<int:pk>/regenerate/", views.RegenerateView.as_view()),
    path("messages/<int:pk>/feedback/", views.FeedbackView.as_view()),
]
