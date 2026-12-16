from django.contrib import admin

from .models import ChatMessage, ChatSession

admin.site.register(ChatSession)


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ("session", "role", "created_at")
