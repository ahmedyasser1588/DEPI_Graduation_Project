from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from app.enums import MessageSender


class ConversationCreateRequest(BaseModel):
    hired_agent_id: str = Field(..., description="Hired AI employee ID to start a thread with")
    title: Optional[str] = Field(default="New Conversation", description="Conversation thread title")


class ConversationUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=120, description="Updated thread title")
    is_pinned: Optional[bool] = Field(default=None, description="Pin conversation to top of sidebar")


class ConversationResponse(BaseModel):
    id: str
    workspace_id: str
    hired_agent_id: str
    title: str
    is_pinned: bool
    created_at: datetime
    updated_at: datetime


class ChatMessageSendRequest(BaseModel):
    content: str = Field(..., min_length=1, description="User prompt message")


class ChatMessageResponse(BaseModel):
    id: str
    conversation_id: str
    workspace_id: str
    sender: MessageSender
    sender_name: str
    content: str
    thought_process: Optional[str] = None
    deliverable_ids: List[str] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ChatTurnResponse(BaseModel):
    user_message: ChatMessageResponse
    assistant_message: ChatMessageResponse
    deliverable: Optional[Dict[str, Any]] = None
    pending_approval: Optional[Dict[str, Any]] = None
    sentiment_analysis: Optional[Dict[str, Any]] = None
    marketplace_upsell: Optional[Dict[str, Any]] = None
    marketplace_upsells: List[Dict[str, Any]] = Field(default_factory=list)
    conversation_title: Optional[str] = None
    sources: List[Dict[str, Any]] = Field(default_factory=list)
    follow_up_suggestions: List[str] = Field(default_factory=list)
