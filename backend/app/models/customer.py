import enum
from datetime import datetime

from app import db


class CustomerType(enum.Enum):
    walk_in = "walk_in"
    corporate = "corporate"


class Customer(db.Model):
    __tablename__ = "customers"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    type = db.Column(db.Enum(CustomerType, name="customer_type"), nullable=False)
    contact_person = db.Column(db.String(150))
    email = db.Column(db.String(120))
    phone = db.Column(db.String(30))
    address = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    sales = db.relationship("Sale", back_populates="customer")
