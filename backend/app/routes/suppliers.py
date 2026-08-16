from flask import Blueprint, g, jsonify, request

from app import db
from app.models.activity_log import ActivitySource
from app.models.product_supplier import ProductSupplier
from app.models.purchase_order import PurchaseOrder, PurchaseOrderStatus
from app.models.supplier import Supplier
from app.routes.auth import EMAIL_RE
from app.utils.activity_log import log_activity
from app.utils.auth import roles_required
from app.utils.validation import validate_field_lengths, validate_required_not_blanked

suppliers_bp = Blueprint("suppliers", __name__)

# email/phone are required at creation (and can't be blanked out on an
# update either, same as name - see validate_required_not_blanked).
# contact_person and address are genuinely optional - not asked for via
# REQUIRED_FIELDS presence, but the chatbot's propose_create_supplier still
# explicitly asks about both rather than silently skipping them (see
# chatbot_tools.py).
REQUIRED_FIELDS = ("name", "email", "phone")

DEFAULT_PER_PAGE = 25
MAX_PER_PAGE = 100

# sales_manager and financial_analyst are view-only; inventory_manager has
# full access. business_owner is included explicitly since roles_required()
# has no implicit owner bypass.
VIEW_ROLES = ("business_owner", "sales_manager", "inventory_manager", "financial_analyst")
MUTATE_ROLES = ("business_owner", "inventory_manager")


def serialize_supplier(supplier):
    return {
        "id": supplier.id,
        "name": supplier.name,
        "contact_person": supplier.contact_person,
        "email": supplier.email,
        "phone": supplier.phone,
        "address": supplier.address,
    }


def validate_supplier_payload(data, partial=False):
    """Return an error message string, or None if the payload is valid."""
    error = validate_required_not_blanked(data, REQUIRED_FIELDS, partial)
    if error:
        return error

    if data.get("email"):
        if not EMAIL_RE.match(data["email"]):
            return "email must be a valid email address"

    return validate_field_lengths(
        data,
        {"name": 150, "contact_person": 150, "email": 120, "phone": 30, "address": 255},
    )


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


@suppliers_bp.route("", methods=["GET"])
@roles_required(*VIEW_ROLES)
def list_suppliers():
    query = Supplier.query.order_by(Supplier.id)

    search = request.args.get("search")
    if search:
        like = f"%{search}%"
        query = query.filter(
            db.or_(Supplier.name.ilike(like), Supplier.contact_person.ilike(like), Supplier.email.ilike(like))
        )

    # Pagination is opt-in: callers that don't pass `page` at all (e.g.
    # Products.jsx's/PurchaseOrders.jsx's supplier dropdowns, which need the
    # full list) keep getting the plain array they've always gotten.
    if "page" not in request.args:
        return jsonify([serialize_supplier(s) for s in query.all()])

    page, per_page, error = _parse_pagination()
    if error:
        return error

    total = query.count()
    total_pages = max(1, (total + per_page - 1) // per_page)
    suppliers = query.offset((page - 1) * per_page).limit(per_page).all()

    return jsonify(
        {
            "items": [serialize_supplier(s) for s in suppliers],
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
        }
    )


@suppliers_bp.route("/<int:supplier_id>", methods=["GET"])
@roles_required(*VIEW_ROLES)
def get_supplier(supplier_id):
    supplier = Supplier.query.get(supplier_id)
    if not supplier:
        return jsonify({"error": f"Supplier {supplier_id} not found"}), 404
    return jsonify(serialize_supplier(supplier))


def compute_supplier_summary(supplier):
    """Lifetime spend/paid/outstanding for a single supplier, plus a
    lightweight per-order list for the frontend to bucket into this
    month/last month (Suppliers.jsx's summary popup). Mirrors
    compute_customer_summary (routes/customers.py) exactly, on the
    accounts-payable side instead of accounts-receivable:
      - a cancelled order was never fulfilled and represents no real
        spend, so it's excluded from every figure here - the same
        exclusion compute_payable_report already applies.
      - each order's own total (sum of quantity * unit_cost across its
        line items) is the same figure compute_payable_report and
        PurchaseOrders.jsx already use - not recomputed differently here.
      - `outstanding` is summed directly from compute_payable_report's own
        precomputed amount_owed values for this supplier's orders, not
        recomputed independently - guarantees this can never drift from
        what the payables report itself would show for the same orders.
      - `paid` is derived as total_spend - outstanding rather than summed
        separately, so "total = paid + outstanding" holds by construction.

    This month/last month is left to the frontend for the same reason as
    compute_customer_summary - the app's "this month" convention buckets
    by the viewer's own local calendar day, which only the frontend can
    compute - so this returns per-order {order_date, amount} pairs for the
    popup to bucket the same way Dashboard.jsx already does.
    """
    # Imported here, not at module level, to avoid a circular import -
    # mirrors compute_aging_report's own note in routes/reports.py.
    from app.routes.reports import compute_payable_report

    orders = (
        PurchaseOrder.query.filter_by(supplier_id=supplier.id)
        .filter(PurchaseOrder.status != PurchaseOrderStatus.cancelled)
        .all()
    )
    po_ids = {po.id for po in orders}

    total_spend = 0.0
    orders_data = []
    for po in orders:
        amount = sum(float(item.unit_cost) * item.quantity for item in po.items)
        total_spend += amount
        orders_data.append(
            {
                "po_id": po.id,
                "order_date": po.order_date.isoformat() if po.order_date else None,
                "amount": round(amount, 2),
                "payment_status": po.payment_status.value if po.payment_status else None,
            }
        )

    payable = compute_payable_report()
    outstanding = sum(
        row["amount_owed"]
        for bucket in payable["buckets"]
        for row in bucket["orders"]
        if row["po_id"] in po_ids
    )

    total_spend = round(total_spend, 2)
    outstanding = round(outstanding, 2)
    paid = round(total_spend - outstanding, 2)

    return {
        "supplier_id": supplier.id,
        "total_spend": total_spend,
        "paid": paid,
        "outstanding": outstanding,
        "po_count": len(orders),
        "purchase_orders": orders_data,
    }


@suppliers_bp.route("/<int:supplier_id>/summary", methods=["GET"])
@roles_required(*VIEW_ROLES)
def get_supplier_summary(supplier_id):
    supplier = Supplier.query.get(supplier_id)
    if not supplier:
        return jsonify({"error": f"Supplier {supplier_id} not found"}), 404
    return jsonify(compute_supplier_summary(supplier))


def create_supplier_core(data, user_id, source=ActivitySource.manual):
    """Validate `data` the same way the REST route does and, if valid,
    create the supplier and log it. Returns (supplier, error) - exactly
    one is None. Shared by the REST route below and the chatbot's
    create_supplier tool (chatbot_tools.py).
    """
    error = validate_supplier_payload(data)
    if error:
        return None, error

    supplier = Supplier(
        name=data["name"],
        contact_person=data.get("contact_person"),
        email=data.get("email"),
        phone=data.get("phone"),
        address=data.get("address"),
    )

    db.session.add(supplier)
    db.session.commit()

    log_activity(
        user_id=user_id,
        action="supplier.created",
        details=f"Created supplier '{supplier.name}'",
        source=source,
    )

    return supplier, None


@suppliers_bp.route("", methods=["POST"])
@roles_required(*MUTATE_ROLES)
def create_supplier():
    data = request.get_json(silent=True) or {}

    supplier, error = create_supplier_core(data, g.current_user["id"])
    if error:
        return jsonify({"error": error}), 400

    return jsonify(serialize_supplier(supplier)), 201


def update_supplier_core(supplier, data, user_id, source=ActivitySource.manual):
    """Validate `data` (partial) the same way the REST route does and, if
    valid, apply the changes to `supplier` and log it. Returns an error
    message, or None on success. Shared by the REST route below and the
    chatbot's edit_supplier tool (chatbot_tools.py).
    """
    error = validate_supplier_payload(data, partial=True)
    if error:
        return error

    for field in ("name", "contact_person", "email", "phone", "address"):
        if field in data:
            setattr(supplier, field, data[field])

    db.session.commit()

    log_activity(
        user_id=user_id,
        action="supplier.updated",
        details=f"Updated supplier '{supplier.name}'",
        source=source,
    )

    return None


@suppliers_bp.route("/<int:supplier_id>", methods=["PUT"])
@roles_required(*MUTATE_ROLES)
def update_supplier(supplier_id):
    supplier = Supplier.query.get(supplier_id)
    if not supplier:
        return jsonify({"error": f"Supplier {supplier_id} not found"}), 404

    data = request.get_json(silent=True) or {}

    error = update_supplier_core(supplier, data, g.current_user["id"])
    if error:
        return jsonify({"error": error}), 400

    return jsonify(serialize_supplier(supplier))


def check_supplier_deletable(supplier):
    """Return an error message if `supplier` has dependent purchase
    orders, or None if it's safe to delete. Purchase orders are historical
    records of real transactions with this supplier - deleting the
    supplier out from under them would corrupt that history, the same
    reasoning products.py already applies to sale_items/stock_movements/PO
    items. Block deletion outright rather than letting the DB's FK
    constraint turn this into an unhandled 500 (previously: DELETE tripped
    `purchase_orders_ibfk_1` / `product_suppliers_ibfk_2` and surfaced the
    raw Werkzeug debugger).
    """
    po_count = PurchaseOrder.query.filter_by(supplier_id=supplier.id).count()
    if po_count:
        return (
            f"Cannot delete '{supplier.name}' - it still has {po_count} purchase "
            f"order{'s' if po_count != 1 else ''} on record. Suppliers with purchase "
            "order history can't be deleted, to keep that history intact."
        )
    return None


def delete_supplier_core(supplier, user_id, source=ActivitySource.manual):
    """Delete `supplier` (and its product-sourcing links) and log it.
    Caller must have already confirmed via check_supplier_deletable that
    it has no dependent purchase orders. Shared by the REST route below
    and the chatbot's delete_supplier tool (chatbot_tools.py).
    """
    # Product-supplier links are pure current-state sourcing configuration,
    # not historical records (mirrors how products.py treats its own
    # price-tier/supplier links) - safe to remove alongside the supplier.
    ProductSupplier.query.filter_by(supplier_id=supplier.id).delete()

    supplier_name = supplier.name

    db.session.delete(supplier)
    db.session.commit()

    log_activity(
        user_id=user_id,
        action="supplier.deleted",
        details=f"Deleted supplier '{supplier_name}'",
        source=source,
    )


@suppliers_bp.route("/<int:supplier_id>", methods=["DELETE"])
@roles_required(*MUTATE_ROLES)
def delete_supplier(supplier_id):
    supplier = Supplier.query.get(supplier_id)
    if not supplier:
        return jsonify({"error": f"Supplier {supplier_id} not found"}), 404

    error = check_supplier_deletable(supplier)
    if error:
        return jsonify({"error": error}), 409

    delete_supplier_core(supplier, g.current_user["id"])

    return jsonify({"message": f"Supplier {supplier_id} deleted"})
