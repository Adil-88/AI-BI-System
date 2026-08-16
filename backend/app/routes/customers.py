from flask import Blueprint, g, jsonify, request

from app import db
from app.models.activity_log import ActivitySource
from app.models.customer import Customer, CustomerType
from app.models.sale import Sale
from app.routes.auth import EMAIL_RE
from app.utils.activity_log import log_activity
from app.utils.auth import roles_required
from app.utils.validation import validate_field_lengths, validate_required_not_blanked

customers_bp = Blueprint("customers", __name__)

# email/phone are required at creation (and can't be blanked out on an
# update either, same as name/type - see validate_required_not_blanked).
# contact_person and address are genuinely optional - not asked for via
# REQUIRED_FIELDS presence, but the chatbot's propose_create_customer still
# explicitly asks about both rather than silently skipping them (see
# chatbot_tools.py).
REQUIRED_FIELDS = ("name", "type", "email", "phone")
VALID_TYPES = tuple(t.value for t in CustomerType)

DEFAULT_PER_PAGE = 25
MAX_PER_PAGE = 100

# sales_manager has full access; inventory_manager and financial_analyst are
# view-only. business_owner is included explicitly since roles_required()
# has no implicit owner bypass.
VIEW_ROLES = ("business_owner", "sales_manager", "inventory_manager", "financial_analyst")
MUTATE_ROLES = ("business_owner", "sales_manager")


def serialize_customer(customer):
    return {
        "id": customer.id,
        "name": customer.name,
        "type": customer.type.value,
        "contact_person": customer.contact_person,
        "email": customer.email,
        "phone": customer.phone,
        "address": customer.address,
        "created_at": customer.created_at.isoformat() if customer.created_at else None,
    }


def validate_customer_payload(data, partial=False):
    """Return an error message string, or None if the payload is valid."""
    error = validate_required_not_blanked(data, REQUIRED_FIELDS, partial)
    if error:
        return error

    if "type" in data and data["type"] is not None:
        if data["type"] not in VALID_TYPES:
            return f"type must be one of: {', '.join(VALID_TYPES)}"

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


@customers_bp.route("", methods=["GET"])
@roles_required(*VIEW_ROLES)
def list_customers():
    query = Customer.query.order_by(Customer.id)

    customer_type = request.args.get("type")
    if customer_type:
        if customer_type not in VALID_TYPES:
            return jsonify({"error": f"type must be one of: {', '.join(VALID_TYPES)}"}), 400
        query = query.filter(Customer.type == CustomerType(customer_type))

    search = request.args.get("search")
    if search:
        like = f"%{search}%"
        query = query.filter(
            db.or_(Customer.name.ilike(like), Customer.contact_person.ilike(like), Customer.email.ilike(like))
        )

    # Pagination is opt-in: callers that don't pass `page` at all (e.g.
    # Sales.jsx's customer picker, which needs the full list) keep getting
    # the plain array they've always gotten.
    if "page" not in request.args:
        return jsonify([serialize_customer(c) for c in query.all()])

    page, per_page, error = _parse_pagination()
    if error:
        return error

    total = query.count()
    total_pages = max(1, (total + per_page - 1) // per_page)
    customers = query.offset((page - 1) * per_page).limit(per_page).all()

    return jsonify(
        {
            "items": [serialize_customer(c) for c in customers],
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
        }
    )


@customers_bp.route("/<int:customer_id>", methods=["GET"])
@roles_required(*VIEW_ROLES)
def get_customer(customer_id):
    customer = Customer.query.get(customer_id)
    if not customer:
        return jsonify({"error": f"Customer {customer_id} not found"}), 404
    return jsonify(serialize_customer(customer))


def compute_customer_summary(customer):
    """Lifetime revenue/paid/outstanding/returns for a single customer,
    plus a lightweight per-sale list for the frontend to bucket into this
    month/last month (Customers.jsx's summary popup). Reuses proven
    calculation logic rather than re-deriving it:
      - each sale's own net_total (from serialize_sale - total_amount
        minus every return recorded against it) is the same "amount owed"
        figure the Sale detail view and aging report already use.
      - `outstanding` is summed directly from compute_aging_report's own
        precomputed amount_owed values for this customer's sales, not
        recomputed independently - guarantees this can never drift from
        what the aging report itself would show for the same sales.
      - `paid` is derived as total_revenue - outstanding rather than
        summed separately, so "total = paid + outstanding" holds by
        construction, not by coincidence of two filters agreeing.
      - `returns_value` is summed from serialize_sale_item_return's own
        `amount` field (unit_price * quantity) - the same per-return
        figure GET /api/sales/returns and Reports.jsx's Returns report
        already show, not a separately recomputed one.

    This month/last month is intentionally left to the frontend: the app's
    established "this month" convention (see Dashboard.jsx) buckets by the
    viewer's own local calendar day, which only the frontend can compute
    correctly - so this returns per-sale {sale_date, net_total} pairs for
    the popup to bucket the same way Dashboard.jsx already does, rather
    than a server-computed (and necessarily UTC-based) month figure that
    would use a different date window convention.
    """
    # Imported here, not at module level, to avoid a circular import -
    # mirrors compute_aging_report's own note in routes/reports.py.
    from app.models.sale_item import SaleItem
    from app.models.sale_item_return import SaleItemReturn
    from app.routes.reports import compute_aging_report
    from app.routes.sales import serialize_sale, serialize_sale_item_return

    sales = Sale.query.filter_by(customer_id=customer.id).all()
    sale_ids = {sale.id for sale in sales}

    total_revenue = 0.0
    sales_data = []
    for sale in sales:
        data = serialize_sale(sale)
        net_total = data["net_total"]
        total_revenue += net_total
        sales_data.append(
            {
                "sale_id": sale.id,
                "sale_date": data["sale_date"],
                "net_total": round(net_total, 2),
                "payment_status": data["payment_status"],
            }
        )

    aging = compute_aging_report()
    outstanding = sum(
        row["amount_owed"]
        for bucket in aging["buckets"]
        for row in bucket["sales"]
        if row["sale_id"] in sale_ids
    )

    returns = (
        SaleItemReturn.query.join(SaleItem, SaleItemReturn.sale_item_id == SaleItem.id)
        .filter(SaleItem.sale_id.in_(sale_ids))
        .all()
        if sale_ids
        else []
    )
    returns_data = [serialize_sale_item_return(r) for r in returns]
    returns_count = len(returns_data)
    returns_value = round(sum(r["amount"] for r in returns_data), 2)

    total_revenue = round(total_revenue, 2)
    outstanding = round(outstanding, 2)
    paid = round(total_revenue - outstanding, 2)

    return {
        "customer_id": customer.id,
        "total_revenue": total_revenue,
        "paid": paid,
        "outstanding": outstanding,
        "returns_count": returns_count,
        "returns_value": returns_value,
        "sale_count": len(sales),
        "sales": sales_data,
    }


@customers_bp.route("/<int:customer_id>/summary", methods=["GET"])
@roles_required(*VIEW_ROLES)
def get_customer_summary(customer_id):
    customer = Customer.query.get(customer_id)
    if not customer:
        return jsonify({"error": f"Customer {customer_id} not found"}), 404
    return jsonify(compute_customer_summary(customer))


def create_customer_core(data, user_id, source=ActivitySource.manual):
    """Validate `data` the same way the REST route does and, if valid,
    create the customer and log it. Returns (customer, error) - exactly
    one is None. Shared by the REST route below and the chatbot's
    create_customer tool (chatbot_tools.py).
    """
    error = validate_customer_payload(data)
    if error:
        return None, error

    customer = Customer(
        name=data["name"],
        type=CustomerType(data["type"]),
        contact_person=data.get("contact_person"),
        email=data.get("email"),
        phone=data.get("phone"),
        address=data.get("address"),
    )

    db.session.add(customer)
    db.session.commit()

    log_activity(
        user_id=user_id,
        action="customer.created",
        details=f"Created customer '{customer.name}'",
        source=source,
    )

    return customer, None


@customers_bp.route("", methods=["POST"])
@roles_required(*MUTATE_ROLES)
def create_customer():
    data = request.get_json(silent=True) or {}

    customer, error = create_customer_core(data, g.current_user["id"])
    if error:
        return jsonify({"error": error}), 400

    return jsonify(serialize_customer(customer)), 201


def update_customer_core(customer, data, user_id, source=ActivitySource.manual):
    """Validate `data` (partial) the same way the REST route does and, if
    valid, apply the changes to `customer` and log it. Returns an error
    message, or None on success. Shared by the REST route below and the
    chatbot's edit_customer tool (chatbot_tools.py).
    """
    error = validate_customer_payload(data, partial=True)
    if error:
        return error

    for field in ("name", "contact_person", "email", "phone", "address"):
        if field in data:
            setattr(customer, field, data[field])

    if "type" in data:
        customer.type = CustomerType(data["type"])

    db.session.commit()

    log_activity(
        user_id=user_id,
        action="customer.updated",
        details=f"Updated customer '{customer.name}'",
        source=source,
    )

    return None


@customers_bp.route("/<int:customer_id>", methods=["PUT"])
@roles_required(*MUTATE_ROLES)
def update_customer(customer_id):
    customer = Customer.query.get(customer_id)
    if not customer:
        return jsonify({"error": f"Customer {customer_id} not found"}), 404

    data = request.get_json(silent=True) or {}

    error = update_customer_core(customer, data, g.current_user["id"])
    if error:
        return jsonify({"error": error}), 400

    return jsonify(serialize_customer(customer))


def check_customer_deletable(customer):
    """Return an error message if `customer` has dependent sales, or None
    if it's safe to delete. Sales are historical records of real
    transactions with this customer - deleting the customer out from
    under them would silently null sale.customer_id (nullable, for
    walk-in sales) on every one of their past sales, making them read as
    anonymous walk-ins and losing that attribution from per-customer
    reporting. Same reasoning products.py already applies to its own
    sale_items/stock_movements/PO items, and services.py/suppliers.py now
    apply too - block deletion outright rather than letting history
    quietly evaporate.
    """
    sale_count = Sale.query.filter_by(customer_id=customer.id).count()
    if sale_count:
        return (
            f"Cannot delete '{customer.name}' - it still has {sale_count} sale"
            f"{'s' if sale_count != 1 else ''} on record. Customers with sales "
            "history can't be deleted, to keep that history intact."
        )
    return None


def delete_customer_core(customer, user_id, source=ActivitySource.manual):
    """Delete `customer` and log it. Caller must have already confirmed
    via check_customer_deletable that it has no dependent sales. Shared
    by the REST route below and the chatbot's delete_customer tool
    (chatbot_tools.py).
    """
    customer_name = customer.name

    db.session.delete(customer)
    db.session.commit()

    log_activity(
        user_id=user_id,
        action="customer.deleted",
        details=f"Deleted customer '{customer_name}'",
        source=source,
    )


@customers_bp.route("/<int:customer_id>", methods=["DELETE"])
@roles_required(*MUTATE_ROLES)
def delete_customer(customer_id):
    customer = Customer.query.get(customer_id)
    if not customer:
        return jsonify({"error": f"Customer {customer_id} not found"}), 404

    error = check_customer_deletable(customer)
    if error:
        return jsonify({"error": error}), 409

    delete_customer_core(customer, g.current_user["id"])

    return jsonify({"message": f"Customer {customer_id} deleted"})
