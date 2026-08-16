import enum
from datetime import datetime

from app import db


class ActivitySource(enum.Enum):
    manual = "manual"
    ai = "ai"
    # A scheduled background job acting with no human/AI-conversation
    # trigger (currently just the low-stock auto-reorder job, see
    # app/services/scheduler.py) - distinct from both: not a person using
    # the app, and not the chatbot acting on a user's request.
    system = "system"


class ActivityLog(db.Model):
    __tablename__ = "activity_log"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    action = db.Column(db.String(255), nullable=False)
    details = db.Column(db.Text)
    source = db.Column(db.Enum(ActivitySource, name="activity_source"), nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    user = db.relationship("User", back_populates="activity_logs")
