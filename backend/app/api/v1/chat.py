import json
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from app.db.session import async_session_factory, get_db
from app.dependencies import get_current_user
from app.models.chat_session import ChatSession
from app.models.user import User
from app.schemas.chat import ChatRequest
from app.services.chat_service import ChatService, display_history

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/{session_id}")
async def get_session(
    session_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Messages of one of the user's chat sessions, to restore the chat after a reload."""
    result = await db.execute(
        select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user.id)
    )
    session = result.scalar_one_or_none()
    if session is None:
        raise HTTPException(status_code=404, detail="Chat session not found")
    return {
        "session_id": str(session.id),
        "title": session.title,
        "messages": display_history(session.messages or []),
    }


@router.post("")
async def chat(
    request: Request,
    body: ChatRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if body.session_id:
        result = await db.execute(
            select(ChatSession).where(
                ChatSession.id == body.session_id, ChatSession.user_id == user.id
            )
        )
        session = result.scalar_one_or_none()
        if session is None:
            raise HTTPException(status_code=404, detail="Chat session not found")
    else:
        session = ChatSession(user_id=user.id, title=body.message[:100], messages=[])
        db.add(session)
    # Commit now: the reply is saved later from a separate DB session, after streaming.
    await db.commit()
    session_id = session.id
    history = list(session.messages or [])

    locale = getattr(request.state, "locale", "zh-TW")
    service = ChatService(locale=locale)

    async def event_stream():
        async for event_type, data in service.stream_response(body.message, history):
            if event_type == "text":
                yield _sse("text", {"content": data})
            elif event_type == "status":
                yield _sse("status", data)
        await _save_history(session_id, service.history)
        yield _sse("done", {"session_id": str(session_id)})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _save_history(session_id: uuid.UUID, messages: list[dict]) -> None:
    """Persist the plain-text history in its own DB session.

    The request's session may already be closed while the response streams.
    """
    try:
        async with async_session_factory() as db:
            await db.execute(
                update(ChatSession).where(ChatSession.id == session_id).values(messages=messages)
            )
            await db.commit()
    except Exception:
        logger.exception("Failed to save chat history for session %s", session_id)
