from datetime import datetime

from flask import Blueprint, g, jsonify, request

from app import db
from app.models.activity_log import ActivitySource
from app.models.product import Product
from app.models.purchase_order import PurchaseOrder, PurchaseOrderItem, PurchaseOrderStatus
from app.models.sale import PaymentMethod, PaymentStatus
from app.models.stock_movement import StockChangeType, StockMovement
from app.models.supplier import Supplier
from app.models.user import User
from app.routes.sales import validate_payment_reference
from app.utils.activity_log import log_activity
from app.utils.auth import roles_required

purchase_orders_bp = Blueprint("purchase_orders", __name__)

# sales_manager has NO access at all here, not even view - deliberately
# excluded from both tuples below. inventory_manager has full access,
# financial_analyst is view-only. business_owner is included explicitly
# since roles_required() has no implicit owner bypass.
VIEW_ROLES = ("business_owner", "inventory_manager", "financial_analyst")
MUTATE_ROLES = ("business_owner", "inventory_manager")
# Marking a PO paid is a narrower action than the full MUTATE_ROLES access
# above (creating, receiving, cancelling) - financial_analyst (Finance
# Manager) can do this even though they can't touch a PO any other way,
# same reasoning and same pattern as Sale's own MARK_PAID_ROLES
# (routes/sales.py): recording that a supplier got paid is a finance task,
# not an inventory one. Kept as its own tuple rather than folded into
# MUTATE_ROLES so this addition never widens create/receive/cancel access.
MARK_PAID_ROLES = MUTATE_ROLES + ("financial_analyst",)
# Cash is never offered for a supplier payment in this app's business model
# (unlike a Sale, which allows all four methods) - only card, cheque, or
# bank transfer make sense for paying a supplier.
PO_MARK_PAID_METHODS = ("card", "cheque", "bank_transfer")

DEFAULT_PER_PAGE = 25
MAX_PER_PAGE = 100
VALID_STATUSES = tuple(s.value for s in PurchaseOrderStatus)


def serialize_purchase_order(po):
    return {
        "id": po.id,
        "supplier_id": po.supplier_id,
        "supplier_name": po.supplier.name if po.supplier else None,
        "user_id": po.user_id,
        "user_name": po.user.name if po.user else None,
        "order_date": po.order_date.isoformat() if po.order_date else None,
        "status": po.status.value,
        "notes": po.notes,
        "received_at": po.received_at.isoformat() if po.received_at else None,
        "is_auto_generated": po.is_auto_generated,
        "payment_status": po.payment_status.value,
        "payment_method": po.payment_method.value if po.payment_method else None,
        "payment_reference": po.payment_reference,
        "items": [serialize_purchase_order_item(item) for item in po.items],
    }


def serialize_purchase_order_item(item):
    return {
        "id": item.id,
        "product_id": item.product_id,
        "product_name": item.product.name if item.product else None,
        "quantity": item.quantity,
        "unit_cost": float(item.unit_cost),
        "subtotal": float(item.unit_cost) * item.quantity,
    }


def _parse_positive_int(value):
    """Parse a strictly-whole-number positive quantity. Returns (int, error).

    Deliberately stricter than bare int(value): int(2.9) truncates to 2
    with no error, which would silently record a fractional quantity a
    client never actually asked for. Accepts ints, whole-number
    floats/strings ("5", 5.0), rejects anything with a fractional part.
    """
    if isinstance(value, bool):
        return None, "must be an integer"
    try:
        as_float = float(value)
    except (TypeError, ValueError):
        return None, "must be an integer"
    if not as_float.is_integer():
        return None, "must be a whole number, not a fraction"
    parsed = int(as_float)
    if parsed <= 0:
        return None, "must be a positive integer"
    return parsed, None


def validate_and_build_purchase_order(data):
    """Validate the incoming payload and resolve all referenced rows.

    Returns (error_message, context) where context is populated only when
    error_message is None. The order is always attributed to the
    authenticated caller (g.current_user) - a client-supplied user_id in
    the request body is never trusted for this.
    """
    if data.get("supplier_id") in (None, ""):
        return "Missing required field: supplier_id", None
    supplier = Supplier.query.get(data["supplier_id"])
    if not supplier:
        return f"supplier_id {data['supplier_id']} does not exist", None

    user = User.query.get(g.current_user["id"])

    items = data.get("items")
    if not isinstance(items, list) or len(items) == 0:
        return "items must be a non-empty list", None

    resolved_items = []
    for index, raw_item in enumerate(items):
        if not isinstance(raw_item, dict):
            return f"items[{index}] must be an object", None

        product_id = raw_item.get("product_id")
        if product_id is None:
            return f"items[{index}]: product_id is required", None
        product = Product.query.get(product_id)
        if not product:
            return f"items[{index}]: product_id {product_id} does not exist", None

        quantity, error = _parse_positive_int(raw_item.get("quantity"))
        if error:
            return f"items[{index}].quantity {error}", None

        unit_cost = raw_item.get("unit_cost")
        try:
            unit_cost = float(unit_cost)
        except (TypeError, ValueError):
            return f"items[{index}].unit_cost must be a number", None
        if unit_cost <= 0:
            return f"items[{index}].unit_cost must be a positive number", None

        resolved_items.append({"product": product, "quantity": quantity, "unit_cost": unit_cost})

    context = {
        "supplier": supplier,
        "user": user,
        "notes": data.get("notes"),
        "items": resolved_items,
    }
    return None, context


def _parse_pagination():
    """Returns (page, per_page, error_response_or_None)."""
    try:
        page = int(request.args.get("page", 1))
    except (TypeError, ValueError):
        return None, None, (jsonify({"error": "page must be an integer"}), 400)
    if page < 1:
        return None, None, (jsonify({"error": "page must be >= 1"}), 400)

    try:
        per_page = int(request.args.get("per_page", DEFAULT_PER_PAGE))
    except (TypeError, ValueError):
        return None, None, (jsonify({"error": "per_page must be an integer"}), 400)
    if per_page < 1:
        return None, None, (jsonify({"error": "per_page must be >= 1"}), 400)
    per_page = min(per_page, MAX_PER_PAGE)

    return page, per_page, None


@purchase_orders_bp.route("", methods=["GET"])
@roles_required(*VIEW_ROLES)
def list_purchase_orders():
    # Newest first - matches the ordering PurchaseOrders.jsx has always
    # displayed (previously applied as a client-side sort on top of the
    # id-ordered list; now applied server-side since results are paginated).
    query = PurchaseOrder.query.order_by(PurchaseOrder.order_date.desc(), PurchaseOrder.id.desc())

    status = request.args.get("status")
    if status:
        if status not in VALID_STATUSES:
            return jsonify({"error": f"status must be one of: {', '.join(VALID_STATUSES)}"}), 400
        query = query.filter(PurchaseOrder.status == PurchaseOrderStatus(status))

    search = request.args.get("search")
    if search:
        query = query.join(Supplier, PurchaseOrder.supplier_id == Supplier.id).filter(
            Supplier.name.ilike(f"%{search}%")
        )

    # Pagination is opt-in: callers that don't pass `page` at all (e.g.
    # Header.jsx's/Reports.jsx's purchase-order checks, which need the full
    # list) keep getting the plain array they've always gotten.
    if "page" not in request.args:
        return jsonify([serialize_purchase_order(o) for o in query.all()])

    page, per_page, error = _parse_pagination()
    if error:
        return error

    total = query.count()
    total_pages = max(1, (total + per_page - 1) // per_page)
    orders = query.offset((page - 1) * per_page).limit(per_page).all()

    return jsonify(
        {
            "items": [serialize_purchase_order(o) for o in orders],
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
        }
    )


@purchase_orders_bp.route("/<int:po_id>", methods=["GET"])
@roles_required(*VIEW_ROLES)
def get_purchase_order(po_id):
    po = PurchaseOrder.query.get(po_id)
    if not po:
        return jsonify({"error": f"Purchase order {po_id} not found"}), 404
    return jsonify(serialize_purchase_order(po))


def create_purchase_order_core(context, source=ActivitySource.manual):
    """Create the PurchaseOrder/PurchaseOrderItem rows for an
    already-validated `context` (see validate_and_build_purchase_order) and
    log it. Returns the created PurchaseOrder. Shared by the REST route
    below and the chatbot's create_purchase_order tool (chatbot_tools.py) -
    caller must have already run validate_and_build_purchase_order
    successfully, this doesn't re-validate.
    """
    try:
        po = PurchaseOrder(
            supplier_id=context["supplier"].id,
            user_id=context["user"].id,
            status=PurchaseOrderStatus.pending,
            notes=context["notes"],
        )
        db.session.add(po)
        db.session.flush()  # assign po.id for items

        for item in context["items"]:
            db.session.add(
                PurchaseOrderItem(
                    purchase_order_id=po.id,
                    product_id=item["product"].id,
                    quantity=item["quantity"],
                    unit_cost=item["unit_cost"],
                )
            )

        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    log_activity(
        user_id=context["user"].id,
        action="purchase_order.created",
        details=f"Created purchase order #{po.id} for '{po.supplier.name if po.supplier else 'Unknown supplier'}'",
        source=source,
    )
    return po


@purchase_orders_bp.route("", methods=["POST"])
@roles_required(*MUTATE_ROLES)
def create_purchase_order():
    data = request.get_json(silent=True) or {}

    error, context = validate_and_build_purchase_order(data)
    if error:
        return jsonify({"error": error}), 400

    po = create_purchase_order_core(context)

    return jsonify(serialize_purchase_order(po)), 201


def receive_purchase_order_core(po, user_id, source=ActivitySource.manual):
    """Shared mutation behind "receive" - the REST route below and the
    chatbot's receive_purchase_order tool (chatbot_tools.py) both call
    this rather than each applying the stock increments themselves.

    Caller must already have confirmed the PO exists and is pending - this
    function doesn't re-check either.
    """
    try:
        for item in po.items:
            product = item.product
            previous_stock = product.stock_quantity
            new_stock = previous_stock + item.quantity
            product.stock_quantity = new_stock

            db.session.add(
                StockMovement(
                    product_id=product.id,
                    change_type=StockChangeType.restock,
                    quantity_change=item.quantity,
                    previous_stock=previous_stock,
                    new_stock=new_stock,
                    user_id=user_id,
                )
            )

        po.status = PurchaseOrderStatus.received
        po.received_at = datetime.utcnow()
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    log_activity(
        user_id=user_id,
        action="purchase_order.received",
        details=f"Received purchase order #{po.id} from '{po.supplier.name if po.supplier else 'Unknown supplier'}'",
        source=source,
    )


@purchase_orders_bp.route("/<int:po_id>/receive", methods=["PUT"])
@roles_required(*MUTATE_ROLES)
def receive_purchase_order(po_id):
    po = PurchaseOrder.query.get(po_id)
    if not po:
        return jsonify({"error": f"Purchase order {po_id} not found"}), 404

    if po.status != PurchaseOrderStatus.pending:
        return (
            jsonify(
                {
                    "error": f"Purchase order {po_id} is {po.status.value}; "
                    "only pending orders can be received"
                }
            ),
            400,
        )

    receive_purchase_order_core(po, g.current_user["id"])

    return jsonify(serialize_purchase_order(po))


@purchase_orders_bp.route("/<int:po_id>/cancel", methods=["PUT"])
@roles_required(*MUTATE_ROLES)
def cancel_purchase_order(po_id):
    po = PurchaseOrder.query.get(po_id)
    if not po:
        return jsonify({"error": f"Purchase order {po_id} not found"}), 404

    if po.status != PurchaseOrderStatus.pending:
        return (
            jsonify(
                {
                    "error": f"Purchase order {po_id} is {po.status.value}; "
                    "only pending orders can be cancelled"
                }
            ),
            400,
        )

    po.status = PurchaseOrderStatus.cancelled
    db.session.commit()

    # Attributed to whoever actually cancelled it (the authenticated
    # caller), not po.user_id - that's the order's original creator, who
    # may well not be the same person performing this action.
    log_activity(
        user_id=g.current_user["id"],
        action="purchase_order.cancelled",
        details=f"Cancelled purchase order #{po.id} from '{po.supplier.name if po.supplier else 'Unknown supplier'}'",
    )

    return jsonify(serialize_purchase_order(po))


def mark_purchase_order_paid_core(po, user_id, payment_method, payment_reference, source=ActivitySource.manual):
    """Shared mutation behind "mark as paid" for a purchase order - the
    REST route below and the chatbot's mark_po_paid tool (chatbot_tools.py)
    both call this rather than each applying the field changes themselves.

    payment_method is a PaymentMethod enum member, always card, cheque, or
    bank_transfer (never cash - see PO_MARK_PAID_METHODS - and never None,
    marking a PO paid always records how, same as Sale's own mark-paid).
    payment_reference is whatever validate_payment_reference resolved it to.

    Callers must already have confirmed the PO exists, isn't already paid,
    isn't cancelled, and have validated payment_method/payment_reference via
    validate_payment_reference - this function doesn't re-check any of that.
    """
    po.payment_status = PaymentStatus.paid
    po.payment_method = payment_method
    po.payment_reference = payment_reference
    db.session.commit()

    log_activity(
        user_id=user_id,
        action="purchase_order.marked_paid",
        details=f"Marked purchase order #{po.id} as paid via {payment_method.value}",
        source=source,
    )


@purchase_orders_bp.route("/<int:po_id>/mark-paid", methods=["PUT"])
@roles_required(*MARK_PAID_ROLES)
def mark_purchase_order_paid(po_id):
    po = PurchaseOrder.query.get(po_id)
    if not po:
        return jsonify({"error": f"Purchase order {po_id} not found"}), 404

    if po.payment_status == PaymentStatus.paid:
        return jsonify({"error": f"Purchase order {po_id} is already paid"}), 400

    # Paying for an order that was never actually placed doesn't make
    # sense - matches receive/cancel's own precondition of only ever
    # acting on a real, still-open order.
    if po.status == PurchaseOrderStatus.cancelled:
        return jsonify({"error": f"Purchase order {po_id} is cancelled and cannot be marked paid"}), 400

    data = request.get_json(silent=True) or {}
    payment_method = data.get("payment_method")
    if payment_method not in PO_MARK_PAID_METHODS:
        return jsonify({"error": f"payment_method must be one of: {', '.join(PO_MARK_PAID_METHODS)}"}), 400

    payment_reference, error = validate_payment_reference(payment_method, data.get("payment_reference"))
    if error:
        return jsonify({"error": f"payment_reference {error}"}), 400

    mark_purchase_order_paid_core(po, g.current_user["id"], PaymentMethod(payment_method), payment_reference)

    return jsonify(serialize_purchase_order(po))
