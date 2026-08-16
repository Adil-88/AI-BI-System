import enum
from datetime import datetime

from app import db


class UserRole(enum.Enum):
    business_owner = "business_owner"
    sales_manager = "sales_manager"
    inventory_manager = "inventory_manager"
    financial_analyst = "financial_analyst"


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.Enum(UserRole, name="user_role"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    # Bumped whenever this account's role/credentials change (see
    # app.utils.auth.generate_token/token_required). Embedded in every JWT
    # issued for this user; a mismatch means the token predates the change
    # and is rejected, forcing a fresh login instead of continuing to run
    # with a stale role for up to TOKEN_EXP_HOURS.
    token_version = db.Column(db.Integer, nullable=False, default=0)
    # Soft-delete flag: a deactivated user is blocked from logging in (see
    # routes/auth.py:login) but the row and every record referencing it
    # (sales, expenses, activity_log, ...) stay exactly as they were.
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    sales = db.relationship("Sale", back_populates="user")
    expenses = db.relationship("Expense", back_populates="user")
    stock_movements = db.relationship("StockMovement", back_populates="user")
    activity_logs = db.relationship("ActivityLog", back_populates="user")
