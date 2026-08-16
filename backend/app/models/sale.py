import enum
from datetime import datetime

from app import db


class PaymentStatus(enum.Enum):
    paid = "paid"
    unpaid = "unpaid"


class SaleChannel(enum.Enum):
    in_store = "in_store"
    online = "online"


class PaymentMethod(enum.Enum):
    cash = "cash"
    card = "card"
    cheque = "cheque"
    bank_transfer = "bank_transfer"


class Sale(db.Model):
    __tablename__ = "sales"

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id"), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    sale_date = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    # total_amount = subtotal (sum of sale_item subtotals) - discount_amount
    total_amount = db.Column(db.Numeric(10, 2), nullable=False)
    discount_amount = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    payment_status = db.Column(db.Enum(PaymentStatus, name="payment_status"), nullable=False)
    payment_method = db.Column(db.Enum(PaymentMethod, name="payment_method"), nullable=True)
    # Structured proof/traceability for payment_method, validated per-method
    # (see routes/sales.py's validate_payment_reference): exactly 4 digits
    # for card, a cheque number for cheque, a transaction/reference number
    # for bank_transfer, or optional free text for cash. One flexible column
    # rather than a column per method - payment_method itself already says
    # which shape applies, so a separate "reference type" column would just
    # duplicate it.
    payment_reference = db.Column(db.String(100), nullable=True)
    due_date = db.Column(db.Date, nullable=True)
    channel = db.Column(db.Enum(SaleChannel, name="sale_channel"), nullable=False)

    customer = db.relationship("Customer", back_populates="sales")
    user = db.relationship("User", back_populates="sales")
    sale_items = db.relationship(
        "SaleItem", back_populates="sale", cascade="all, delete-orphan"
    )
