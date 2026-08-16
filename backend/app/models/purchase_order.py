import enum
from datetime import datetime

from app import db
from app.models.sale import PaymentMethod, PaymentStatus


class PurchaseOrderStatus(enum.Enum):
    pending = "pending"
    received = "received"
    cancelled = "cancelled"


class PurchaseOrder(db.Model):
    __tablename__ = "purchase_orders"

    id = db.Column(db.Integer, primary_key=True)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    order_date = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    status = db.Column(
        db.Enum(PurchaseOrderStatus, name="purchase_order_status"),
        nullable=False,
        default=PurchaseOrderStatus.pending,
    )
    notes = db.Column(db.Text, nullable=True)
    received_at = db.Column(db.DateTime, nullable=True)
    # True only for orders the low-stock auto-reorder scheduled job created
    # (app/services/scheduler.py) - never set by the manual form or the
    # chatbot's create_purchase_order tool. Lets PurchaseOrders.jsx badge
    # these visibly and lets the job itself find "is there already a
    # pending auto-order covering this product" without string-matching
    # notes text.
    is_auto_generated = db.Column(db.Boolean, nullable=False, default=False)
    # Whether we've paid the supplier for this order - entirely independent
    # of `status` above (a PO can be pending-and-unpaid, pending-and-paid
    # if paid upfront, received-and-unpaid, etc.), the same way a Sale's
    # payment_status never depends on any other Sale field. Reuses Sale's
    # own PaymentStatus/PaymentMethod enums rather than defining near-
    # identical ones here - "paid"/"unpaid" and the four payment methods
    # mean exactly the same thing for money owed to a supplier as for
    # money owed by a customer.
    payment_status = db.Column(
        db.Enum(PaymentStatus, name="payment_status"), nullable=False, default=PaymentStatus.unpaid
    )
    # Cash is a valid value on Sale but is deliberately never offered for a
    # PO (see routes/purchase_orders.py's PO_MARK_PAID_METHODS) - a
    # supplier payment is always one of the other three, in this app's
    # business model - so this column only ever actually holds card,
    # cheque, or bank_transfer in practice, even though the column type
    # itself doesn't need its own separate enum to express that.
    payment_method = db.Column(db.Enum(PaymentMethod, name="payment_method"), nullable=True)
    payment_reference = db.Column(db.String(100), nullable=True)

    supplier = db.relationship("Supplier")
    user = db.relationship("User")
    items = db.relationship(
        "PurchaseOrderItem", back_populates="purchase_order", cascade="all, delete-orphan"
    )


class PurchaseOrderItem(db.Model):
    __tablename__ = "purchase_order_items"

    id = db.Column(db.Integer, primary_key=True)
    purchase_order_id = db.Column(db.Integer, db.ForeignKey("purchase_orders.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_cost = db.Column(db.Numeric(10, 2), nullable=False)

    purchase_order = db.relationship("PurchaseOrder", back_populates="items")
    product = db.relationship("Product")
