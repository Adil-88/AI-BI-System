from app import db


class BusinessSettings(db.Model):
    """Single-row global settings - not per-user."""

    __tablename__ = "business_settings"

    id = db.Column(db.Integer, primary_key=True)
    business_name = db.Column(db.String(150), nullable=True)
    address = db.Column(db.Text, nullable=True)
    contact_email = db.Column(db.String(120), nullable=True)
    contact_phone = db.Column(db.String(50), nullable=True)
    currency_symbol = db.Column(db.String(10), nullable=False, default="RM")
