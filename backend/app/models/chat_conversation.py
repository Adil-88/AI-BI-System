from datetime import datetime

from app import db


class ChatConversation(db.Model):
    __tablename__ = "chat_conversations"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    title = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    # A pending write action awaiting the user's explicit confirmation, as a
    # JSON string (e.g. '{"tool": "mark_sale_as_paid", "sale_id": 49}') set
    # by a "propose_*" tool call and cleared once consumed by the matching
    # write tool - see chatbot_tools.py. NULL when nothing is pending. This
    # is the server-enforced half of the clarify -> confirm -> execute
    # flow: the write tool only succeeds if this matches what it was set to
    # *before the current turn started*, so a model can never propose and
    # execute a write in the same turn no matter what it's told to do.
    pending_action = db.Column(db.Text, nullable=True)
    # The in-progress, server-side accumulated state of a create_sale flow
    # being gathered across several turns, as a JSON string (resolved ids,
    # not names - see chatbot_tools.py's _propose_create_sale). Unlike
    # pending_action (which is only ever set once a proposal is fully
    # ready to confirm), this exists specifically so a piece of info
    # confirmed on one turn - e.g. a service attached to a product line -
    # is never lost just because a later turn's tool call was about
    # something else and didn't happen to repeat it back. NULL when no
    # create_sale gathering is in progress; cleared once the sale is
    # actually created.
    pending_sale_draft = db.Column(db.Text, nullable=True)
    # Same purpose as pending_sale_draft, for a create_purchase_order flow
    # being gathered across several turns (resolved supplier_id, items -
    # see chatbot_tools.py's _propose_create_purchase_order). A separate
    # column rather than reusing pending_sale_draft - the two flows are
    # unrelated resources and could otherwise corrupt each other's state if
    # a user somehow interleaved starting one kind of draft while the other
    # was still in progress. NULL when no create_purchase_order gathering is
    # in progress; cleared once the order is actually created.
    pending_po_draft = db.Column(db.Text, nullable=True)

    user = db.relationship("User")
    messages = db.relationship(
        "ChatMessage",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ChatMessage.id",
    )
