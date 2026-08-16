from datetime import datetime

from app import db
from app.models.sale import PaymentMethod


class SaleItemReturn(db.Model):
    __tablename__ = "sale_item_returns"

    id = db.Column(db.Integer, primary_key=True)
    sale_item_id = db.Column(db.Integer, db.ForeignKey("sale_items.id"), nullable=False)
    # Never more than sale_item.quantity minus whatever's already been
    # returned on this same line - enforced in routes/sales.py, not the DB
    # (a cross-row sum constraint isn't expressible as a plain column
    # constraint). Support for a partial return (e.g. 2 of 5 units) is what
    # rules out a simpler boolean "was this line returned" flag on SaleItem
    # itself - a line can accumulate more than one of these rows over time.
    quantity = db.Column(db.Integer, nullable=False)
    reason = db.Column(db.String(255), nullable=False)
    # Reuses PaymentMethod (cash/card/cheque/bank_transfer) - a refund goes
    # back out through one of the same real-world channels a payment comes
    # in through, structured the same way as Sale.payment_reference (see
    # routes/sales.py's validate_payment_reference, shared by both).
    # Nullable: a return against an UNPAID sale never refunds anything (the
    # customer never paid), so there's no refund_method to record - see
    # validate_return_payload in routes/sales.py.
    refund_method = db.Column(db.Enum(PaymentMethod, name="refund_method"), nullable=True)
    refund_reference = db.Column(db.String(100), nullable=True)
    returned_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    returned_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)

    sale_item = db.relationship("SaleItem", back_populates="returns")
    returned_by_user = db.relationship("User")
