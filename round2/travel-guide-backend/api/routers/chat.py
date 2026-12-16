from django.conf import settings
from fastapi import APIRouter, Depends, HTTPException, Query

from api.db import close_db
from api.deps import get_current_user, get_user_place
from api.schemas import ChatIn, ChatMessageOut, ChatReply
from apps.chat.models import ChatMessage, ChatSession
from apps.places.models import Place
from apps.users.models import User
from services import ai_client, chat as chat_service

router = APIRouter(prefix="/chat", tags=["Chat"])


def _msg(m: ChatMessage) -> ChatMessageOut:
    return ChatMessageOut(id=m.id, role=m.role, content=m.content, created_at=m.created_at)


@router.post("/{place_id}/message", response_model=ChatReply)
@close_db
def send_message(
    body: ChatIn,
    place: Place = Depends(get_user_place),
    user: User = Depends(get_current_user),
):
    """Ask a follow-up question. The AI gets the place details plus recent messages as context."""
    session, _ = ChatSession.objects.get_or_create(user=user, place=place)
    recent = list(session.messages.order_by("-created_at")[: settings.CHAT_HISTORY_LIMIT])[::-1]
    try:
        reply = chat_service.answer(place, recent, body.message)
    except ai_client.AIError as exc:
        raise HTTPException(502, f"The AI guide is unavailable right now. ({exc})")
    user_msg = ChatMessage.objects.create(session=session, role=ChatMessage.Role.USER, content=body.message)
    ai_msg = ChatMessage.objects.create(session=session, role=ChatMessage.Role.ASSISTANT, content=reply)
    return ChatReply(session_id=session.id, user_message=_msg(user_msg), assistant_message=_msg(ai_msg))


@router.get("/{place_id}/history", response_model=list[ChatMessageOut])
@close_db
def chat_history(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    place: Place = Depends(get_user_place),
    user: User = Depends(get_current_user),
):
    """Previous messages for this place, oldest first."""
    session = ChatSession.objects.filter(user=user, place=place).first()
    if session is None:
        return []
    return [_msg(m) for m in session.messages.all()[offset : offset + limit]]
