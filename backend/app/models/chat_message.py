import enum
from datetime import datetime

from app import db


class ChatMessageRole(enum.Enum):
    user = "user"
    assistant = "assistant"


class ChatMessage(db.Model):
    __tablename__ = "chat_messages"

    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey("chat_conversations.id"), nullable=False)
    role = db.Column(db.Enum(ChatMessageRole, name="chat_message_role"), nullable=False)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    conversation = db.relationship("ChatConversation", back_populates="messages")
