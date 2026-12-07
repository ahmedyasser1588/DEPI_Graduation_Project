from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse

from app.controllers import ChatController
from app.core.security import get_current_user
from app.models.user import User
from app.routes.schemas import (
    ChatMessageResponse,
    ChatMessageSendRequest,
    ChatTurnResponse,
    ConversationCreateRequest,
    ConversationResponse,
    ConversationUpdateRequest,
)

chat_router = APIRouter(
    prefix="/api/v1/chat",
    tags=["Chat Studio & Streaming"],
)


@chat_router.get("/{workspace_id}/conversations", response_model=List[ConversationResponse])
async def list_conversations(
    workspace_id: str,
    hired_agent_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
):
    """List workspace chat threads, optionally filtered by a hired AI employee."""
    return await ChatController.list_conversations(workspace_id, current_user, hired_agent_id)


@chat_router.post(
    "/{workspace_id}/conversations",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(
    workspace_id: str,
    request: ConversationCreateRequest,
    current_user: User = Depends(get_current_user),
):
    """Start a new 1-on-1 conversation thread with a hired AI specialist."""
    return await ChatController.create_conversation(workspace_id, current_user, request)


@chat_router.get(
    "/{workspace_id}/conversations/{conversation_id}/messages",
    response_model=List[ChatMessageResponse],
)
async def get_conversation_messages(
    workspace_id: str,
    conversation_id: str,
    current_user: User = Depends(get_current_user),
):
    """Fetch chronological message history for a conversation thread."""
    return await ChatController.get_messages(workspace_id, conversation_id, current_user)


@chat_router.patch("/{workspace_id}/conversations/{conversation_id}", response_model=ConversationResponse)
async def update_conversation(
    workspace_id: str,
    conversation_id: str,
    request: ConversationUpdateRequest,
    current_user: User = Depends(get_current_user),
):
    """Rename or pin/unpin a conversation thread."""
    return await ChatController.update_conversation(workspace_id, conversation_id, current_user, request)


@chat_router.delete("/{workspace_id}/conversations/{conversation_id}")
async def delete_conversation(
    workspace_id: str,
    conversation_id: str,
    current_user: User = Depends(get_current_user),
):
    """Soft-delete a conversation thread."""
    return await ChatController.delete_conversation(workspace_id, conversation_id, current_user)


@chat_router.post(
    "/{workspace_id}/conversations/{conversation_id}/send",
    response_model=ChatTurnResponse,
)
async def send_message(
    workspace_id: str,
    conversation_id: str,
    request: ChatMessageSendRequest,
    current_user: User = Depends(get_current_user),
):
    """Send a message to the assigned AI employee and return complete turn response."""
    return await ChatController.send_message(
        workspace_id, conversation_id, current_user, request.content
    )


@chat_router.post("/{workspace_id}/conversations/{conversation_id}/stream")
async def stream_message(
    workspace_id: str,
    conversation_id: str,
    request: ChatMessageSendRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Stream AI employee response tokens, deliverables, approvals, and marketplace upsells
    over Server-Sent Events (SSE).
    """
    return StreamingResponse(
        ChatController.stream_message(
            workspace_id, conversation_id, current_user, request.content
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
