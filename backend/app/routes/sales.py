import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from io import BytesIO
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from flask import Blueprint, g, jsonify, request, send_file
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app import db
from app.models.activity_log import ActivitySource
from app.models.business_settings import BusinessSettings
from app.models.customer import Customer
from app.models.product import Product
from app.models.product_price_tier import ProductPriceTier
from app.models.sale import PaymentMethod, PaymentStatus, Sale, SaleChannel
from app.models.sale_item import SaleItem
from app.models.sale_item_return import SaleItemReturn
from app.models.service import Service
from app.models.stock_movement import StockChangeType, StockMovement
from app.models.user import User
from app.utils.activity_log import log_activity
from app.utils.auth import roles_required

sales_bp = Blueprint("sales", __name__)

VALID_PAYMENT_STATUSES = tuple(s.value for s in PaymentStatus)
VALID_CHANNELS = tuple(c.value for c in SaleChannel)
VALID_PAYMENT_METHODS = tuple(m.value for m in PaymentMethod)

# sales_manager has full (create+view) access; inventory_manager and
# financial_analyst are view-only. business_owner is included explicitly in
# every tuple since roles_required() has no implicit owner bypass.
VIEW_ROLES = ("business_owner", "sales_manager", "inventory_manager", "financial_analyst")
CREATE_ROLES = ("business_owner", "sales_manager")
# Marking a sale paid is a narrower action than creating or returning one -
# financial_analyst (Finance Manager) can do this even though they can't
# create a sale or process a return, since recording that a payment came in
# is a finance task, not a sales one. Kept as its own tuple rather than
# folded into CREATE_ROLES so this addition never widens create_sale/
# create_sale_return's own access.
MARK_PAID_ROLES = CREATE_ROLES + ("financial_analyst",)

BUSINESS_NAME = "Pulse"

DEFAULT_PER_PAGE = 25
MAX_PER_PAGE = 100

# Invoice PDF palette - Tailwind's stock slate scale (the same neutrals
# the frontend uses unmodified for text/borders throughout). Deliberately
# no brand accent color here: a real company invoice reads as
# black/dark-grey/neutral almost everywhere, with color used sparingly
# if at all - so hierarchy (business name > INVOICE title > totals) is
# carried by size and weight, not by branding the whole document orange.
INVOICE_TEXT_DARK = colors.HexColor("#0f172a")
INVOICE_TEXT_MUTED = colors.HexColor("#475569")
INVOICE_TEXT_FAINT = colors.HexColor("#94a3b8")
INVOICE_BORDER = colors.HexColor("#e2e8f0")
INVOICE_BG_TINT = colors.HexColor("#f8fafc")
INVOICE_HEADER_BG = colors.HexColor("#f1f5f9")

# Mirrors frontend/src/utils/payments.js's PAYMENT_METHOD_LABELS/
# PAYMENT_REFERENCE_CONFIG exactly (same casing, e.g. "Bank transfer" not
# "Bank Transfer") - the invoice PDF can't literally share code with that
# file across languages, so this is kept in sync by hand. Used for both a
# sale's own payment_method/payment_reference and a return's refund_method,
# same as Sales.jsx's SaleDetailModal uses the one constant for both.
PAYMENT_METHOD_LABELS = {
    "cash": "Cash",
    "card": "Card",
    "cheque": "Cheque",
    "bank_transfer": "Bank transfer",
}
PAYMENT_REFERENCE_LABELS = {
    "card": "Last 4 digits",
    "cheque": "Cheque number",
    "bank_transfer": "Transaction / reference number",
    "cash": "Note",
}

# Assumed single business-operating timezone, for display purposes only
# (converting a stored naive-UTC clock time - sale_date, a return's
# returned_at - into a real calendar day/time to print). Mirrors the exact
# same reasoning already documented on chatbot_tools.py's own
# ACTIVITY_LOG_DISPLAY_TIMEZONE: there is no per-request timezone signal
# anywhere in this app (BusinessSettings has no timezone field, nothing
# sends the browser's own zone to the backend), and Asia/Kuala_Lumpur
# matches the RM currency and every dev/test session's assumed zone. A due
# date needs no such conversion - it's a pure calendar date with no time
# component, the same reasoning utils/timestamp.js's formatDate applies.
INVOICE_DISPLAY_TIMEZONE = ZoneInfo("Asia/Kuala_Lumpur")


def _invoice_local_datetime(dt):
    """Convert a naive-UTC datetime to this business's local time - the
    same conversion formatDate/formatDateTime (utils/timestamp.js) apply
    before the Sale Detail modal ever displays sale_date or a return's
    returned_at, so the day/time printed on the invoice always matches
    what a viewer sees on that modal for the same instant.
    """
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc).astimezone(INVOICE_DISPLAY_TIMEZONE)


def _sum_item_subtotals(items):
    """Same recursive shape as Sales.jsx's sumSaleItemSubtotals - a line's
    own subtotal plus every attached service's subtotal, recursively.
    Operates directly on serialize_sale's own "items" (each product line
    nesting its attached "services"), the exact data the Sale Detail modal
    itself sums over, rather than a second independent calculation.
    """
    total = Decimal("0")
    for item in items:
        total += Decimal(str(item["subtotal"]))
        total += _sum_item_subtotals(item["services"])
    return total


def _get_business_settings():
    return BusinessSettings.query.first()


def _parse_boundary(value):
    """Parse a date_from/date_to boundary for filtering by sale_date.

    Accepts either a bare date ("2026-08-05", naive, treated as a UTC
    calendar day - kept for backward compatibility) or a full ISO-8601
    timestamp with an offset/'Z' (what Sales.jsx now sends, having already
    converted the viewer's local day boundary to the correct UTC instant -
    same approach as routes/activity_log.py's _parse_boundary). Always
    returns a naive UTC datetime, matching how Sale.sale_date is stored.
    Returns None if `value` isn't valid ISO-8601 in either form.
    """
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _sale_returned_amount(sale):
    """Total amount returned against `sale` so far, across every line item
    (product lines and any attached service lines alike) and every return
    recorded against each - each return's own contribution is its line's
    snapshotted unit_price times the quantity returned, same as a single
    return's own "amount" (see serialize_sale_item_return). Returns a
    Decimal.
    """
    total = Decimal("0")
    for item in sale.sale_items:
        returned_qty = _returned_quantity(item)
        if returned_qty:
            total += item.unit_price * returned_qty
    return total


def serialize_sale(sale):
    returned_amount = _sale_returned_amount(sale)
    # The sale's own total_amount is never mutated by a return (see
    # create_return_core) - it stays what was actually charged at the time,
    # a historical record. net_total is what the sale is actually still
    # worth / still owed after netting out every return recorded against
    # it - what the UI displays as "Total" everywhere a sale's total is
    # shown (sale detail, sales list, reports, dashboard), so a return is
    # reflected without rewriting history. Clamped at 0 rather than going
    # negative - a heavily-discounted sale returning a line item whose full
    # (pre-discount) unit price exceeds what's left owed is an edge case
    # with no sensible negative "total" to show.
    net_total = max(Decimal("0"), sale.total_amount - returned_amount)
    return {
        "id": sale.id,
        "customer_id": sale.customer_id,
        "customer_name": sale.customer.name if sale.customer else None,
        "user_id": sale.user_id,
        "user_name": sale.user.name if sale.user else None,
        "sale_date": sale.sale_date.isoformat() if sale.sale_date else None,
        "total_amount": float(sale.total_amount),
        "total_returned_amount": float(returned_amount),
        "net_total": float(net_total),
        "discount_amount": float(sale.discount_amount),
        "payment_status": sale.payment_status.value,
        "payment_method": sale.payment_method.value if sale.payment_method else None,
        "payment_reference": sale.payment_reference,
        "due_date": sale.due_date.isoformat() if sale.due_date else None,
        "channel": sale.channel.value,
        # Only top-level lines - a service attached to a product line
        # nests under it (see serialize_sale_item) rather than appearing
        # here a second time. Every current sale's items are product
        # lines; parent_sale_item_id is null on all of them by
        # definition (only ever set on a service row) so this filter is
        # really just "not a service that's attached to something" - it
        # also happens to be what keeps a handful of rows from before
        # this column existed (an unattached service with no parent)
        # visible here instead of silently dropped.
        "items": [serialize_sale_item(item) for item in sale.sale_items if item.parent_sale_item_id is None],
    }


def _returned_quantity(sale_item):
    """How many units of `sale_item` have already been returned, across
    every SaleItemReturn row against it (there can be more than one - a
    return can be partial, e.g. 2 of 5 units, leaving room for a later
    return of more). Walks the ORM relationship rather than a separate
    query, consistent with how the rest of this module (product/service
    names, attached_services, ...) is already assembled for serialization.
    """
    return sum(r.quantity for r in sale_item.returns)


def serialize_sale_item_return(ret):
    item = ret.sale_item
    return {
        "id": ret.id,
        "sale_item_id": ret.sale_item_id,
        "sale_id": item.sale_id,
        "product_id": item.product_id,
        "product_name": item.product.name if item.product else None,
        "service_id": item.service_id,
        "service_name": item.service.name if item.service else None,
        "quantity": ret.quantity,
        # The line's own snapshotted unit_price at sale time, not the
        # product/service's current price - same "what it actually sold
        # for" snapshot serialize_sale_item itself already reports.
        "unit_price": float(item.unit_price),
        "amount": float(item.unit_price) * ret.quantity,
        "reason": ret.reason,
        # None when the sale was unpaid at the time of the return - nothing
        # was ever paid, so there's nothing to refund (see
        # validate_return_payload).
        "refund_method": ret.refund_method.value if ret.refund_method else None,
        "refund_reference": ret.refund_reference,
        "returned_at": ret.returned_at.isoformat() if ret.returned_at else None,
        "returned_by": ret.returned_by,
        "returned_by_name": ret.returned_by_user.name if ret.returned_by_user else None,
    }


def serialize_sale_item(item):
    return {
        "id": item.id,
        "product_id": item.product_id,
        "product_name": item.product.name if item.product else None,
        "service_id": item.service_id,
        "service_name": item.service.name if item.service else None,
        "quantity": item.quantity,
        "unit_price": float(item.unit_price),
        "subtotal": float(item.subtotal),
        "services": [serialize_sale_item(child) for child in item.attached_services],
        # Returns are never restored to stock (a deliberate business
        # decision - see create_return_core) so they don't affect quantity/
        # subtotal above at all; returned_quantity is exposed purely so the
        # UI can cap a new return at what's actually left un-returned.
        "returned_quantity": _returned_quantity(item),
        "returns": [
            serialize_sale_item_return(r) for r in sorted(item.returns, key=lambda r: r.returned_at or datetime.min)
        ],
    }


def _parse_due_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _resolve_product_unit_price(product, quantity):
    """Return the effective unit price for buying `quantity` of `product`.

    Uses the highest-min_quantity tier the quantity qualifies for; falls
    back to the product's normal selling_price if it has no tiers, or if
    quantity is below every tier's min_quantity.
    """
    tier = (
        ProductPriceTier.query.filter(
            ProductPriceTier.product_id == product.id,
            ProductPriceTier.min_quantity <= quantity,
        )
        .order_by(ProductPriceTier.min_quantity.desc())
        .first()
    )
    return tier.unit_price if tier else product.selling_price


def _parse_non_negative_amount(value):
    """Parse an optional non-negative amount, defaulting to 0. Returns (amount, error).

    Returns a Decimal (not float) so it can be combined with prices pulled
    from Numeric columns without a Decimal/float TypeError.
    """
    if value is None:
        return Decimal("0"), None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None, "must be a number"
    if amount < 0:
        return None, "must not be negative"
    return amount, None


_CARD_LAST4_PATTERN = re.compile(r"^\d{4}$")


def validate_payment_reference(payment_method, raw_value):
    """Validate/normalize a payment (or refund) reference against the
    structured rule for its method. Returns (value, error) - exactly one is
    None. Shared by validate_and_build_sale (Sale.payment_reference) and
    validate_return_payload (SaleItemReturn.refund_reference) below, since a
    refund is given back through the same real-world channels a payment
    comes in through and needs the same proof/traceability shape.

    payment_method may be None (no method chosen at all, e.g. an unpaid
    sale) - there's nothing to validate a reference against in that case,
    so any given value is treated the same as the cash/no-method case
    below: optional free text.
    """
    value = (raw_value or "").strip() or None
    if payment_method == "card":
        if not value or not _CARD_LAST4_PATTERN.match(value):
            return None, "must be exactly 4 digits (the card's last 4) for a card payment"
        return value, None
    if payment_method == "cheque":
        if not value:
            return None, "is required for a cheque payment (the cheque number)"
        return value, None
    if payment_method == "bank_transfer":
        if not value:
            return None, "is required for a bank transfer (the transaction/reference number)"
        return value, None
    # cash, or no method at all: optional free text, no format to enforce.
    return value, None


def _parse_positive_int(value):
    """Parse a strictly-whole-number positive quantity. Returns (int, error).

    Deliberately stricter than bare int(value): int(2.9) truncates to 2
    with no error, which would silently bill/stock-adjust a fractional
    quantity a client never actually asked for. Accepts ints, whole-number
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


def resolve_sale_items(items):
    """Resolve raw {product_id, quantity, services: [{service_id, quantity}, ...]}
    line items into rows with the actual Product/Service instances, and
    check aggregate stock availability per product (two lines for the same
    product count as one combined demand). Returns (error, parsed_items) -
    exactly one is None.

    Every top-level line is a product - a service is never a top-level
    item, only ever a member of some product line's own `services` list
    (which may be empty). That's what guarantees a sale can never end up
    with a service and no product lines at all: there's no shape in which
    a bare service could be expressed as a top-level item in the first
    place, so nothing further needs to check for that case separately.

    Extracted out of validate_and_build_sale (which still calls this as its
    first step) so it can also run standalone: the chatbot's create_sale
    tool needs to validate item existence/stock the moment items are named,
    before it necessarily knows payment_status or anything else about the
    sale - validate_and_build_sale itself can't be used for that since it
    fails fast on a missing payment_status before ever reaching items.
    """
    if not isinstance(items, list) or len(items) == 0:
        return "items must be a non-empty list", None

    parsed_items = []
    requested_qty_by_product = {}

    for index, raw_item in enumerate(items):
        if not isinstance(raw_item, dict):
            return f"items[{index}] must be an object", None

        product_id = raw_item.get("product_id")
        if product_id is None:
            return (
                f"items[{index}]: product_id is required - a service can't be sold on its "
                "own, it must be attached to a product line's services list",
                None,
            )

        quantity, error = _parse_positive_int(raw_item.get("quantity"))
        if error:
            return f"items[{index}].quantity {error}", None

        product = Product.query.get(product_id)
        if not product:
            return f"items[{index}]: product_id {product_id} does not exist", None

        raw_services = raw_item.get("services") or []
        if not isinstance(raw_services, list):
            return f"items[{index}].services must be a list", None

        parsed_services = []
        for service_index, raw_service in enumerate(raw_services):
            if not isinstance(raw_service, dict):
                return f"items[{index}].services[{service_index}] must be an object", None
            service_id = raw_service.get("service_id")
            if service_id is None:
                return f"items[{index}].services[{service_index}]: service_id is required", None
            service_quantity, error = _parse_positive_int(raw_service.get("quantity"))
            if error:
                return f"items[{index}].services[{service_index}].quantity {error}", None
            service = Service.query.get(service_id)
            if not service:
                return (
                    f"items[{index}].services[{service_index}]: service_id {service_id} does not exist",
                    None,
                )
            parsed_services.append({"service": service, "quantity": service_quantity})

        parsed_items.append({"product": product, "quantity": quantity, "services": parsed_services})
        requested_qty_by_product[product.id] = requested_qty_by_product.get(product.id, 0) + quantity

    for product_id, requested_qty in requested_qty_by_product.items():
        product = Product.query.get(product_id)
        if product.stock_quantity < requested_qty:
            return (
                f"Insufficient stock for product '{product.name}' (id {product.id}): "
                f"requested {requested_qty}, available {product.stock_quantity}",
                None,
            )

    return None, parsed_items


def validate_and_build_sale(data):
    """Validate the incoming payload and resolve all referenced rows.

    Returns (error_message, context) where context is populated only when
    error_message is None. context contains the resolved customer/user,
    due_date, payment_status, channel, and a list of per-item dicts with
    the resolved product/service, quantity, unit_price and subtotal.

    The sale is always attributed to the authenticated caller
    (g.current_user, set by roles_required/token_required) - a client-
    supplied user_id in the request body is never trusted for this, so one
    logged-in user can't record a sale under someone else's identity.
    """
    user = User.query.get(g.current_user["id"])

    customer = None
    if data.get("customer_id") is not None:
        customer = Customer.query.get(data["customer_id"])
        if not customer:
            return f"customer_id {data['customer_id']} does not exist", None

    payment_status = data.get("payment_status")
    if payment_status not in VALID_PAYMENT_STATUSES:
        return f"payment_status must be one of: {', '.join(VALID_PAYMENT_STATUSES)}", None

    channel = data.get("channel")
    if channel not in VALID_CHANNELS:
        return f"channel must be one of: {', '.join(VALID_CHANNELS)}", None

    payment_method = None
    if data.get("payment_method") is not None:
        payment_method = data["payment_method"]
        if payment_method not in VALID_PAYMENT_METHODS:
            return f"payment_method must be one of: {', '.join(VALID_PAYMENT_METHODS)}", None

    payment_reference, error = validate_payment_reference(payment_method, data.get("payment_reference"))
    if error:
        return f"payment_reference {error}", None

    discount_amount, error = _parse_non_negative_amount(data.get("discount_amount"))
    if error:
        return f"discount_amount {error}", None

    due_date = None
    if payment_status == "unpaid":
        if not data.get("due_date"):
            return "due_date is required when payment_status is 'unpaid'", None
        due_date = _parse_due_date(data["due_date"])
        if due_date is None:
            return "due_date must be a valid date in YYYY-MM-DD format", None
    else:
        if data.get("due_date"):
            return "due_date must be null when payment_status is 'paid'", None

    error, parsed_items = resolve_sale_items(data.get("items"))
    if error:
        return error, None

    # Recomputed here (resolve_sale_items doesn't return it) - needed below
    # for price-tier eligibility, which is checked against combined demand
    # per product, not each line's own quantity.
    requested_qty_by_product = {}
    for item in parsed_items:
        requested_qty_by_product[item["product"].id] = (
            requested_qty_by_product.get(item["product"].id, 0) + item["quantity"]
        )

    # Resolve unit price per line - both the product itself (tier pricing
    # against combined per-product demand, same as before) and each
    # service attached to it (flat service.price, no tiering - a service
    # doesn't accumulate demand across lines the way a product does, each
    # attachment is independent).
    resolved_items = []
    for item in parsed_items:
        aggregate_qty = requested_qty_by_product[item["product"].id]
        unit_price = _resolve_product_unit_price(item["product"], aggregate_qty)
        resolved_services = []
        for service_item in item["services"]:
            service_unit_price = service_item["service"].price
            resolved_services.append(
                {
                    "service": service_item["service"],
                    "quantity": service_item["quantity"],
                    "unit_price": service_unit_price,
                    "subtotal": service_unit_price * service_item["quantity"],
                }
            )
        resolved_items.append(
            {
                "product": item["product"],
                "quantity": item["quantity"],
                "unit_price": unit_price,
                "subtotal": unit_price * item["quantity"],
                "services": resolved_services,
            }
        )

    # Sale subtotal is every product line's own subtotal plus every
    # service attached to it, anywhere in the sale - a line "total" isn't
    # tracked as its own field, it only ever matters as a contribution to
    # this sum (and, on the invoice/UI side, as the nested services list's
    # own subtotals shown under their product line).
    subtotal = sum((item["subtotal"] for item in resolved_items), Decimal("0")) + sum(
        (service["subtotal"] for item in resolved_items for service in item["services"]), Decimal("0")
    )

    if discount_amount > subtotal:
        return (
            f"discount_amount ({discount_amount}) must not exceed the sale subtotal ({subtotal})",
            None,
        )

    total_amount = subtotal - discount_amount

    context = {
        "customer": customer,
        "user": user,
        "payment_status": PaymentStatus(payment_status),
        "payment_method": PaymentMethod(payment_method) if payment_method else None,
        "payment_reference": payment_reference,
        "channel": SaleChannel(channel),
        "due_date": due_date,
        "items": resolved_items,
        "subtotal": subtotal,
        "discount_amount": discount_amount,
        "total_amount": total_amount,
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


@sales_bp.route("", methods=["GET"])
@roles_required(*VIEW_ROLES)
def list_sales():
    # Newest first - matches the ordering Sales.jsx has always displayed
    # (previously applied as a client-side sort on top of the id-ordered
    # list; now applied server-side since results are paginated).
    query = Sale.query.order_by(Sale.sale_date.desc(), Sale.id.desc())

    payment_status = request.args.get("payment_status")
    if payment_status:
        if payment_status not in VALID_PAYMENT_STATUSES:
            return jsonify({"error": f"payment_status must be one of: {', '.join(VALID_PAYMENT_STATUSES)}"}), 400
        query = query.filter(Sale.payment_status == PaymentStatus(payment_status))

    channel = request.args.get("channel")
    if channel:
        if channel not in VALID_CHANNELS:
            return jsonify({"error": f"channel must be one of: {', '.join(VALID_CHANNELS)}"}), 400
        query = query.filter(Sale.channel == SaleChannel(channel))

    date_from = request.args.get("date_from")
    if date_from:
        parsed_from = _parse_boundary(date_from)
        if parsed_from is None:
            return jsonify({"error": "date_from must be a valid date (YYYY-MM-DD) or ISO-8601 timestamp"}), 400
        query = query.filter(Sale.sale_date >= parsed_from)

    date_to = request.args.get("date_to")
    if date_to:
        parsed_to = _parse_boundary(date_to)
        if parsed_to is None:
            return jsonify({"error": "date_to must be a valid date (YYYY-MM-DD) or ISO-8601 timestamp"}), 400
        if len(date_to) <= 10:
            # Bare date, no time component - inclusive of the entire UTC
            # day rather than just its midnight instant.
            query = query.filter(Sale.sale_date < parsed_to + timedelta(days=1))
        else:
            # Full timestamp - the caller already computed the exact
            # boundary instant (e.g. the viewer's local end-of-day,
            # converted to UTC), so use it as-is.
            query = query.filter(Sale.sale_date <= parsed_to)

    # Matches the customer name shown in the UI: a real customer's name, or
    # the literal "Walk-in" label for sales with no linked customer. Search
    # is a "does the displayed label contain this term" match, so a walk-in
    # sale matches whenever the search term is itself a substring of
    # "walk-in" (e.g. searching "walk" or "in").
    search = request.args.get("search")
    if search:
        conditions = [Customer.name.ilike(f"%{search}%")]
        if "walk-in".find(search.lower()) != -1:
            conditions.append(Sale.customer_id.is_(None))
        query = query.outerjoin(Customer, Sale.customer_id == Customer.id).filter(db.or_(*conditions))

    # Pagination is opt-in: callers that don't pass `page` at all (e.g.
    # Header.jsx's/Dashboard.jsx's/Reports.jsx's sales checks, which need
    # the full list) keep getting the plain array they've always gotten.
    if "page" not in request.args:
        return jsonify([serialize_sale(s) for s in query.all()])

    page, per_page, error = _parse_pagination()
    if error:
        return error

    total = query.count()
    total_pages = max(1, (total + per_page - 1) // per_page)
    sales = query.offset((page - 1) * per_page).limit(per_page).all()

    return jsonify(
        {
            "items": [serialize_sale(s) for s in sales],
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
        }
    )


@sales_bp.route("/<int:sale_id>", methods=["GET"])
@roles_required(*VIEW_ROLES)
def get_sale(sale_id):
    sale = Sale.query.get(sale_id)
    if not sale:
        return jsonify({"error": f"Sale {sale_id} not found"}), 404
    return jsonify(serialize_sale(sale))


def _draw_invoice_footer(canvas_obj, doc_obj):
    """Page-anchored footer (thin rule + closing line), drawn on the raw
    canvas rather than appended as a flowable so it sits at the true
    bottom of every page regardless of how much content precedes it.
    """
    page_width = doc_obj.pagesize[0]
    canvas_obj.saveState()
    canvas_obj.setStrokeColor(INVOICE_BORDER)
    canvas_obj.setLineWidth(0.5)
    canvas_obj.line(0.75 * inch, 0.58 * inch, page_width - 0.75 * inch, 0.58 * inch)
    canvas_obj.setFont("Helvetica-Oblique", 8.5)
    canvas_obj.setFillColor(INVOICE_TEXT_FAINT)
    canvas_obj.drawCentredString(page_width / 2, 0.4 * inch, "Thank you for your business.")
    canvas_obj.restoreState()


def _build_invoice_pdf(sale):
    """Render `sale` as a PDF invoice in memory, and return a seeked-to-0
    BytesIO buffer ready to stream.

    Built from serialize_sale(sale)'s own output - the exact same shape
    and values (net_total, total_returned_amount, per-item returns, etc.)
    the Sale Detail modal (Sales.jsx) renders from - rather than a second,
    independently recalculated version of that logic. This matters most
    for the totals: net_total is already clamped-at-0 and netted against
    every return recorded against the sale, so a fully-returned sale's
    invoice shows the same RM 0.00 the modal shows, not the original
    pre-return total_amount.
    """
    data = serialize_sale(sale)

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        topMargin=0.75 * inch,
        bottomMargin=0.9 * inch,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
    )

    settings = _get_business_settings()
    currency = (settings.currency_symbol if settings else None) or "RM"
    business_name = (settings.business_name if settings else None) or BUSINESS_NAME
    business_address = settings.address if settings else None
    business_email = settings.contact_email if settings else None
    business_phone = settings.contact_phone if settings else None

    styles = getSampleStyleSheet()
    business_name_style = ParagraphStyle(
        "BusinessName",
        parent=styles["Heading1"],
        fontSize=18,
        leading=21,
        textColor=INVOICE_TEXT_DARK,
        spaceAfter=3,
    )
    business_detail_style = ParagraphStyle(
        "BusinessDetail", parent=styles["Normal"], fontSize=9, leading=13, textColor=INVOICE_TEXT_MUTED
    )
    invoice_label_style = ParagraphStyle(
        "InvoiceLabel",
        parent=styles["Heading2"],
        fontSize=15,
        leading=18,
        alignment=TA_RIGHT,
        textColor=INVOICE_TEXT_DARK,
        spaceAfter=3,
    )
    invoice_meta_style = ParagraphStyle(
        "InvoiceMeta",
        parent=styles["Normal"],
        fontSize=9,
        leading=13,
        alignment=TA_RIGHT,
        textColor=INVOICE_TEXT_MUTED,
    )
    invoice_number_style = ParagraphStyle(
        "InvoiceNumber",
        parent=invoice_meta_style,
        fontName="Helvetica-Bold",
        fontSize=10,
        textColor=INVOICE_TEXT_DARK,
    )
    section_label_style = ParagraphStyle(
        "SectionLabel",
        parent=styles["Normal"],
        fontSize=8,
        leading=10,
        textColor=INVOICE_TEXT_FAINT,
    )
    bill_to_name_style = ParagraphStyle(
        "BillToName",
        parent=styles["Normal"],
        fontSize=12,
        leading=15,
        fontName="Helvetica-Bold",
        textColor=INVOICE_TEXT_DARK,
        spaceBefore=2,
    )
    meta_label_style = ParagraphStyle(
        "MetaLabel", parent=styles["Normal"], fontSize=8.5, leading=15, textColor=INVOICE_TEXT_MUTED
    )
    meta_value_style = ParagraphStyle(
        "MetaValue",
        parent=styles["Normal"],
        fontSize=9,
        leading=15,
        fontName="Helvetica-Bold",
        alignment=TA_RIGHT,
        textColor=INVOICE_TEXT_DARK,
    )
    # Only used for line items whose unit_price reflects a bulk/tier
    # discount - base font size/color match the plain-string price cells
    # around it, with the "(Bulk price)" annotation itself styled smaller
    # and muted via an inline <font> tag so it stays a quiet aside, not a
    # second data point competing with the price.
    item_unit_price_style = ParagraphStyle(
        "ItemUnitPrice",
        parent=styles["Normal"],
        fontSize=10,
        leading=12,
        alignment=TA_RIGHT,
        textColor=INVOICE_TEXT_DARK,
    )
    # A service attached to a product line renders smaller, muted, and
    # indented under it (see service_row_indices below) rather than as its
    # own flat line item - this is what gives it that "grouped under"
    # look in the name column specifically; the matching numeric-column
    # treatment is applied via TableStyle overrides since those cells stay
    # plain strings, not Paragraphs.
    service_item_label_style = ParagraphStyle(
        "ServiceItemLabel",
        parent=styles["Normal"],
        fontSize=9,
        leading=11,
        leftIndent=14,
        textColor=INVOICE_TEXT_MUTED,
    )
    # A return recorded against a line item - "Returned X on <date> -
    # <reason>", same wording ReturnRecordRow (Sales.jsx) uses, indented
    # further than a service row when it's against a service line rather
    # than a product line (mirrors that component's own `indent` prop).
    # No new color introduced (see INVOICE_* palette's own comment) - kept
    # muted/italic instead of the modal's red, consistent with this
    # document's existing "hierarchy via weight/size, not color" design.
    return_desc_style = ParagraphStyle(
        "ReturnDesc",
        parent=styles["Normal"],
        fontSize=8,
        leading=10,
        leftIndent=14,
        textColor=INVOICE_TEXT_MUTED,
        fontName="Helvetica-Oblique",
    )
    return_desc_indent_style = ParagraphStyle(
        "ReturnDescIndent", parent=return_desc_style, leftIndent=28
    )
    return_note_style = ParagraphStyle(
        "ReturnNote",
        parent=styles["Normal"],
        fontSize=8,
        leading=10,
        alignment=TA_RIGHT,
        textColor=INVOICE_TEXT_MUTED,
        fontName="Helvetica-Oblique",
    )

    # --- Header: business info (top-left) + invoice title/number/date (top-right) ---
    business_block = [Paragraph(business_name, business_name_style)]
    if business_address:
        business_block.append(Paragraph(business_address, business_detail_style))
    contact_bits = [bit for bit in (business_email, business_phone) if bit]
    if contact_bits:
        business_block.append(Paragraph(" · ".join(contact_bits), business_detail_style))

    # Converted to local time before formatting - same conversion the Sale
    # Detail modal's own formatDate applies, so the date printed here
    # matches the calendar day a viewer actually sees for this sale, not
    # the raw naive-UTC value (which can be a day off near midnight).
    sale_date_local = _invoice_local_datetime(sale.sale_date)
    sale_date_str = sale_date_local.strftime("%B %d, %Y") if sale_date_local else "-"
    invoice_block = [
        Paragraph("INVOICE", invoice_label_style),
        Paragraph(f"No. {sale.id:06d}", invoice_number_style),
        Paragraph(sale_date_str, invoice_meta_style),
    ]

    header_table = Table([[business_block, invoice_block]], colWidths=[4.0 * inch, 3.0 * inch])
    header_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )

    elements = [
        header_table,
        Spacer(1, 16),
        HRFlowable(width="100%", thickness=1, color=INVOICE_TEXT_DARK),
        Spacer(1, 20),
    ]

    # --- Bill To (left) + invoice details box (right), side by side - the
    # standard "who it's for / what it's about" pairing on a real invoice.
    # The details box matches every field the Sale Detail modal's own dl
    # grid shows (customer is covered by Bill To above; the invoice date
    # is already shown in the header) - recorded by, channel, payment
    # status, due date (only while unpaid, same as the modal's own
    # conditional), payment method, and payment reference (only when one
    # was actually given). ---
    customer_name = data["customer_name"] or "Walk-in Customer"
    bill_to_block = [
        Paragraph("BILL TO", section_label_style),
        Spacer(1, 3),
        Paragraph(customer_name, bill_to_name_style),
    ]

    recorded_by = data["user_name"] or f"User #{data['user_id']}"
    channel_label = data["channel"].replace("_", " ").title()
    payment_status_label = data["payment_status"].title()
    payment_method_label = PAYMENT_METHOD_LABELS.get(data["payment_method"], "Not recorded")

    meta_box_rows = [
        [Paragraph("Recorded by", meta_label_style), Paragraph(recorded_by, meta_value_style)],
        [Paragraph("Channel", meta_label_style), Paragraph(channel_label, meta_value_style)],
        [Paragraph("Payment status", meta_label_style), Paragraph(payment_status_label, meta_value_style)],
    ]
    if data["payment_status"] == "unpaid" and data["due_date"]:
        due_date_str = datetime.strptime(data["due_date"], "%Y-%m-%d").strftime("%B %d, %Y")
        meta_box_rows.append([Paragraph("Due date", meta_label_style), Paragraph(due_date_str, meta_value_style)])
    meta_box_rows.append(
        [Paragraph("Payment method", meta_label_style), Paragraph(payment_method_label, meta_value_style)]
    )
    if data["payment_reference"]:
        reference_label = PAYMENT_REFERENCE_LABELS.get(data["payment_method"], "Reference")
        meta_box_rows.append(
            [Paragraph(reference_label, meta_label_style), Paragraph(data["payment_reference"], meta_value_style)]
        )

    meta_box = Table(meta_box_rows, colWidths=[1.4 * inch, 1.6 * inch])
    meta_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), INVOICE_BG_TINT),
                ("BOX", (0, 0), (-1, -1), 0.75, INVOICE_BORDER),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, 0), 8),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 8),
            ]
        )
    )

    info_row = Table([[bill_to_block, meta_box]], colWidths=[4.0 * inch, 3.0 * inch])
    info_row.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    elements.append(info_row)
    elements.append(Spacer(1, 20))
    elements.append(HRFlowable(width="100%", thickness=0.75, color=INVOICE_BORDER))
    elements.append(Spacer(1, 18))

    # --- Line items, built from data["items"] (serialize_sale's own
    # nested product-line/attached-service/return structure) rather than
    # walking sale.sale_items a second time - top-level rows only, each
    # product line's own attached services follow immediately under it as
    # visually subordinate rows, and any return recorded against a line
    # (product or service) follows immediately under that line in turn,
    # exactly the order ReturnRecordRow renders in the Sale Detail modal. ---
    item_rows = [["Product / Service", "Qty", "Unit Price", "Subtotal"]]
    # Row indices (into item_rows, header is row 0) that belong to an
    # attached service, or to a return record - collected as rows are
    # built since the TableStyle below addresses rows by index, not by
    # what they represent. span_commands merges a return row's first two
    # columns into one wide description cell (its own column layout has no
    # "Qty" of its own to show).
    service_row_indices = []
    return_row_indices = []
    span_commands = []

    # Same comparison SaleDetailModal's "Bulk price" badge uses on the
    # Sales page: best-effort only, since a sale_item doesn't record which
    # tier (if any) applied at sale time - this compares the snapshotted
    # unit_price against the product's *current* selling_price, fetched
    # separately the same way the modal builds its own productMap from a
    # separately-fetched product list rather than the sale's own data. A
    # price edit made after this sale would make the comparison wrong
    # either way, same caveat as the frontend badge.
    product_ids = {item["product_id"] for item in data["items"] if item["product_id"] is not None}
    current_prices = (
        {p.id: float(p.selling_price) for p in Product.query.filter(Product.id.in_(product_ids)).all()}
        if product_ids
        else {}
    )

    def _append_return_rows(returns, indent):
        for ret in returns:
            row_index = len(item_rows)
            return_row_indices.append(row_index)
            returned_at_local = (
                _invoice_local_datetime(datetime.fromisoformat(ret["returned_at"]))
                if ret["returned_at"]
                else None
            )
            date_str = returned_at_local.strftime("%B %d, %Y") if returned_at_local else "-"
            # Exact wording ReturnRecordRow (Sales.jsx) uses - reason is
            # free-text the user typed, escaped before going into a
            # Paragraph so a stray '&' or '<' in it can't break the markup.
            desc_text = f"Returned {ret['quantity']} on {date_str} - {escape(ret['reason'])}"
            if ret["refund_method"]:
                method_label = PAYMENT_METHOD_LABELS.get(ret["refund_method"], ret["refund_method"])
                note_text = f"via {method_label}"
                if ret["refund_reference"]:
                    note_text += f" ({escape(ret['refund_reference'])})"
            else:
                note_text = "No refund (unpaid sale)"
            item_rows.append(
                [
                    Paragraph(desc_text, return_desc_indent_style if indent else return_desc_style),
                    "",
                    Paragraph(note_text, return_note_style),
                    f"-{currency} {ret['amount']:.2f}",
                ]
            )
            span_commands.append(("SPAN", (0, row_index), (1, row_index)))

    for item in data["items"]:
        name = item["product_name"] or item["service_name"] or "-"
        unit_price_text = f"{currency} {item['unit_price']:.2f}"
        current_price = current_prices.get(item["product_id"])
        bulk_price_applied = current_price is not None and item["unit_price"] < current_price
        unit_price_cell = (
            Paragraph(
                f'{unit_price_text}<br/><font size="7.5" color="#94a3b8"><i>(Bulk price)</i></font>',
                item_unit_price_style,
            )
            if bulk_price_applied
            else unit_price_text
        )

        item_rows.append(
            [
                name,
                str(item["quantity"]),
                unit_price_cell,
                f"{currency} {item['subtotal']:.2f}",
            ]
        )
        _append_return_rows(item["returns"], indent=False)

        for service_item in item["services"]:
            service_row_indices.append(len(item_rows))
            service_name = service_item["product_name"] or service_item["service_name"] or "-"
            item_rows.append(
                [
                    Paragraph(escape(service_name), service_item_label_style),
                    str(service_item["quantity"]),
                    f"{currency} {service_item['unit_price']:.2f}",
                    f"{currency} {service_item['subtotal']:.2f}",
                ]
            )
            # Services are never returnable (see create_return_core's own
            # rejection of a service line item) so this list is always
            # empty in practice - looped anyway for exact structural parity
            # with the modal's own ReturnRecordRow rendering under a
            # service row, not because it's expected to render anything.
            _append_return_rows(service_item["returns"], indent=True)

    items_table_style = [
        ("BACKGROUND", (0, 0), (-1, 0), INVOICE_HEADER_BG),
        ("TEXTCOLOR", (0, 0), (-1, 0), INVOICE_TEXT_DARK),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, -1), "LEFT"),
        ("TEXTCOLOR", (0, 1), (-1, -1), INVOICE_TEXT_DARK),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, INVOICE_BORDER),
        ("LINEABOVE", (0, 0), (-1, 0), 0.5, INVOICE_BORDER),
        # Bold dark rule under just the header row, layered on top of
        # the thin grid line above - gives the header row definition
        # without relying on a filled brand color.
        ("LINEBELOW", (0, 0), (-1, 0), 1.25, INVOICE_TEXT_DARK),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, INVOICE_BG_TINT]),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]
    # An attached service's Qty/Unit Price/Subtotal columns are plain
    # strings (its name column is a Paragraph, styled directly via
    # service_item_label_style above) - muted and tighter-spaced so the
    # row reads as subordinate to the product line right above it rather
    # than a peer of it.
    for row_index in service_row_indices:
        items_table_style.append(("TEXTCOLOR", (1, row_index), (-1, row_index), INVOICE_TEXT_MUTED))
        items_table_style.append(("TOPPADDING", (0, row_index), (-1, row_index), 4))
        items_table_style.append(("BOTTOMPADDING", (0, row_index), (-1, row_index), 4))
    # A return row's own two data columns (description spanning col 0-1,
    # refund note in col 2) are already styled via return_desc_style/
    # return_note_style above (Paragraphs, not plain strings) - only the
    # amount column (plain string) needs its color/spacing overridden here,
    # plus the span that merges columns 0-1 into one wide description cell.
    for row_index in return_row_indices:
        items_table_style.append(("TEXTCOLOR", (-1, row_index), (-1, row_index), INVOICE_TEXT_MUTED))
        items_table_style.append(("TOPPADDING", (0, row_index), (-1, row_index), 3))
        items_table_style.append(("BOTTOMPADDING", (0, row_index), (-1, row_index), 5))
    items_table_style.extend(span_commands)

    items_table = Table(item_rows, colWidths=[3.4 * inch, 0.8 * inch, 1.4 * inch, 1.4 * inch], repeatRows=1)
    items_table.setStyle(TableStyle(items_table_style))
    elements.append(items_table)
    elements.append(Spacer(1, 6))

    # --- Totals: right-aligned, separated from the items table by a rule,
    # with Total as the visually dominant line - carried by size and
    # weight rather than color, matching how a real invoice's total
    # stands out (bold/larger, not brand-colored). Every figure here comes
    # straight from serialize_sale's own computed values (subtotal is the
    # one exception - serialize_sale has no whole-sale subtotal field, so
    # it's summed via _sum_item_subtotals, the same recursive shape as
    # Sales.jsx's sumSaleItemSubtotals, over serialize_sale's own "items")
    # rather than a second calculation - this is what makes the invoice's
    # Total match the Sale Detail modal's Total exactly, including for a
    # sale that's been fully returned down to a net_total of 0. ---
    subtotal = _sum_item_subtotals(data["items"])
    summary_rows = [["Subtotal", f"{currency} {float(subtotal):.2f}"]]
    # Same conditional as the modal: only show a leading '-' once there's
    # an actual discount, rather than always prefixing one even at 0.
    if data["discount_amount"] > 0:
        summary_rows.append(["Discount", f"-{currency} {data['discount_amount']:.2f}"])
    else:
        summary_rows.append(["Discount", f"{currency} 0.00"])
    # Only shown once something has actually been returned - same
    # condition the modal uses to show or hide its own "Returned" line.
    if data["total_returned_amount"] > 0:
        summary_rows.append(["Returned", f"-{currency} {data['total_returned_amount']:.2f}"])
    summary_rows.append(["Total", f"{currency} {data['net_total']:.2f}"])

    # Every row except the last (Total) gets the same plain treatment,
    # regardless of whether that's 2 rows (no discount/return) or 3 (a
    # return recorded) - only the final row is ever bold/large.
    last_regular_row = len(summary_rows) - 2
    summary_table = Table(summary_rows, colWidths=[5.6 * inch, 1.4 * inch])
    summary_table.setStyle(
        TableStyle(
            [
                ("FONTSIZE", (0, 0), (-1, last_regular_row), 10),
                ("TEXTCOLOR", (0, 0), (0, last_regular_row), INVOICE_TEXT_MUTED),
                ("TEXTCOLOR", (1, 0), (1, last_regular_row), INVOICE_TEXT_DARK),
                ("ALIGN", (-1, 0), (-1, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, last_regular_row), 4),
                ("BOTTOMPADDING", (0, 0), (-1, last_regular_row), 4),
                ("LINEABOVE", (0, 0), (-1, 0), 0.75, INVOICE_BORDER),
                ("LINEABOVE", (0, -1), (-1, -1), 1.5, INVOICE_TEXT_DARK),
                ("TOPPADDING", (0, -1), (-1, -1), 10),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 6),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, -1), (-1, -1), 15),
                ("TEXTCOLOR", (0, -1), (-1, -1), INVOICE_TEXT_DARK),
            ]
        )
    )
    elements.append(summary_table)

    doc.build(elements, onFirstPage=_draw_invoice_footer, onLaterPages=_draw_invoice_footer)
    buffer.seek(0)
    return buffer


@sales_bp.route("/<int:sale_id>/invoice", methods=["GET"])
@roles_required(*VIEW_ROLES)
def get_sale_invoice(sale_id):
    sale = Sale.query.get(sale_id)
    if not sale:
        return jsonify({"error": f"Sale {sale_id} not found"}), 404

    buffer = _build_invoice_pdf(sale)
    return send_file(
        buffer,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"invoice-{sale.id}.pdf",
    )


def create_sale_core(context, source=ActivitySource.manual):
    """Create the Sale/SaleItem/StockMovement rows for an already-validated
    `context` (see validate_and_build_sale) and log it. Returns the
    created Sale. Shared by the REST route below and the chatbot's
    create_sale tool (chatbot_tools.py) - caller must have already run
    validate_and_build_sale successfully, this doesn't re-validate.
    """
    try:
        sale = Sale(
            customer_id=context["customer"].id if context["customer"] else None,
            user_id=context["user"].id,
            total_amount=context["total_amount"],
            discount_amount=context["discount_amount"],
            payment_status=context["payment_status"],
            payment_method=context["payment_method"],
            payment_reference=context["payment_reference"],
            due_date=context["due_date"],
            channel=context["channel"],
        )
        db.session.add(sale)
        db.session.flush()  # assign sale.id for sale_items/stock_movements

        for item in context["items"]:
            product = item["product"]
            sale_item = SaleItem(
                sale_id=sale.id,
                product_id=product.id,
                quantity=item["quantity"],
                unit_price=item["unit_price"],
                subtotal=item["subtotal"],
            )
            db.session.add(sale_item)
            db.session.flush()  # assign sale_item.id for its attached service rows below

            previous_stock = product.stock_quantity
            new_stock = previous_stock - item["quantity"]
            product.stock_quantity = new_stock

            db.session.add(
                StockMovement(
                    product_id=product.id,
                    change_type=StockChangeType.sale,
                    quantity_change=-item["quantity"],
                    previous_stock=previous_stock,
                    new_stock=new_stock,
                    user_id=context["user"].id,
                )
            )

            for service_item in item["services"]:
                db.session.add(
                    SaleItem(
                        sale_id=sale.id,
                        service_id=service_item["service"].id,
                        parent_sale_item_id=sale_item.id,
                        quantity=service_item["quantity"],
                        unit_price=service_item["unit_price"],
                        subtotal=service_item["subtotal"],
                    )
                )
                # Services never touch stock - no StockMovement here.

        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    settings = _get_business_settings()
    currency = (settings.currency_symbol if settings else None) or "RM"
    log_activity(
        user_id=context["user"].id,
        action="sale.created",
        details=f"Created sale #{sale.id} for {currency} {float(sale.total_amount):.2f}",
        source=source,
    )
    return sale


@sales_bp.route("", methods=["POST"])
@roles_required(*CREATE_ROLES)
def create_sale():
    data = request.get_json(silent=True) or {}

    error, context = validate_and_build_sale(data)
    if error:
        return jsonify({"error": error}), 400

    sale = create_sale_core(context)

    return jsonify(serialize_sale(sale)), 201


def mark_sale_paid_core(sale, user_id, payment_method, payment_reference, source=ActivitySource.manual):
    """Shared mutation behind "mark as paid" - the REST route below and the
    chatbot's mark_sale_as_paid tool (chatbot_tools.py) both call this
    rather than each applying the field changes themselves, so there's
    exactly one place that defines what "mark as paid" actually does.

    payment_method is a PaymentMethod enum member (never None - marking a
    sale paid always records how, same as create_sale requires it for a
    sale created already-paid). payment_reference is whatever
    validate_payment_reference resolved it to (may be None for cash).

    Callers must already have confirmed the sale exists, isn't already
    paid, and have validated payment_method/payment_reference via
    validate_payment_reference - this function doesn't re-check any of that.
    """
    # due_date is cleared, not left as-is: create_sale's own validation
    # already enforces "due_date must be null when payment_status is
    # 'paid'" for every sale created through the API, so leaving a stale
    # due_date here would put this sale into a state nothing else in the
    # app can otherwise produce.
    sale.payment_status = PaymentStatus.paid
    sale.due_date = None
    sale.payment_method = payment_method
    sale.payment_reference = payment_reference
    db.session.commit()

    log_activity(
        user_id=user_id,
        action="sale.marked_paid",
        details=f"Marked sale #{sale.id} as paid via {payment_method.value}",
        source=source,
    )


@sales_bp.route("/<int:sale_id>/mark-paid", methods=["PUT"])
@roles_required(*MARK_PAID_ROLES)
def mark_sale_paid(sale_id):
    sale = Sale.query.get(sale_id)
    if not sale:
        return jsonify({"error": f"Sale {sale_id} not found"}), 404

    if sale.payment_status == PaymentStatus.paid:
        return jsonify({"error": f"Sale {sale_id} is already paid"}), 400

    data = request.get_json(silent=True) or {}
    payment_method = data.get("payment_method")
    if payment_method not in VALID_PAYMENT_METHODS:
        return jsonify({"error": f"payment_method must be one of: {', '.join(VALID_PAYMENT_METHODS)}"}), 400

    payment_reference, error = validate_payment_reference(payment_method, data.get("payment_reference"))
    if error:
        return jsonify({"error": f"payment_reference {error}"}), 400

    mark_sale_paid_core(sale, g.current_user["id"], PaymentMethod(payment_method), payment_reference)

    return jsonify(serialize_sale(sale))


def validate_return_payload(sale_item, data):
    """Validate a return request against `sale_item`. Returns (error,
    parsed) - exactly one is None. `parsed` has quantity (int), reason
    (str), refund_method (PaymentMethod or None), refund_reference (str or
    None).

    Quantity is checked against what's actually still returnable on this
    line (its own quantity minus every return already recorded against it,
    not just whether it's positive) - this is what prevents both
    over-returning in one call and double-returning the same units across
    several calls.
    """
    # A service line (service_id set, product_id null - see SaleItem) is
    # never returnable, only the product line it's attached to. Checked
    # first, before quantity/reason/refund - there's nothing else worth
    # validating against a target that can never be a valid return.
    if sale_item.product_id is None:
        return "Services cannot be returned - only product line items are returnable", None

    quantity, error = _parse_positive_int(data.get("quantity"))
    if error:
        return f"quantity {error}", None

    already_returned = _returned_quantity(sale_item)
    remaining = sale_item.quantity - already_returned
    if quantity > remaining:
        return (
            f"Cannot return {quantity} - only {remaining} of {sale_item.quantity} remain "
            "returnable on this line item",
            None,
        )

    reason = (data.get("reason") or "").strip()
    if not reason:
        return "reason is required", None

    # A refund only ever applies to a PAID sale - an unpaid sale never had
    # money change hands, so there's nothing to refund and no refund_method
    # to gather; the return simply reduces what's still owed (see
    # serialize_sale's net_total). Any refund_method/refund_reference given
    # for an unpaid sale is ignored rather than validated or stored.
    if sale_item.sale.payment_status == PaymentStatus.unpaid:
        return None, {
            "quantity": quantity,
            "reason": reason,
            "refund_method": None,
            "refund_reference": None,
        }

    refund_method = data.get("refund_method")
    if refund_method not in VALID_PAYMENT_METHODS:
        return f"refund_method must be one of: {', '.join(VALID_PAYMENT_METHODS)}", None

    refund_reference, error = validate_payment_reference(refund_method, data.get("refund_reference"))
    if error:
        return f"refund_reference {error}", None

    return None, {
        "quantity": quantity,
        "reason": reason,
        "refund_method": PaymentMethod(refund_method),
        "refund_reference": refund_reference,
    }


def create_return_core(sale_item, parsed, user_id, source=ActivitySource.manual):
    """Shared mutation behind recording a return - the REST route below and
    the chatbot's return_sale_item tool (chatbot_tools.py) both call this.
    Callers must have already validated `parsed` via validate_return_payload.

    Deliberately does NOT touch product.stock_quantity or write a
    StockMovement row - returned stock is never restored to inventory, a
    business decision rather than an oversight (a returned unit is treated
    as no longer sellable, e.g. damaged/opened). It also never touches the
    parent Sale's total_amount/payment_status - the sale stays exactly what
    was actually charged at the time; the return and its refund are tracked
    as their own record alongside it, not netted back into the sale.
    """
    ret = SaleItemReturn(
        sale_item_id=sale_item.id,
        quantity=parsed["quantity"],
        reason=parsed["reason"],
        refund_method=parsed["refund_method"],
        refund_reference=parsed["refund_reference"],
        returned_by=user_id,
    )
    db.session.add(ret)
    db.session.commit()

    if sale_item.product:
        item_label = sale_item.product.name
    elif sale_item.service:
        item_label = sale_item.service.name
    else:
        item_label = f"item #{sale_item.id}"
    refund_note = (
        f"refund via {parsed['refund_method'].value}" if parsed["refund_method"] else "no refund - sale was unpaid"
    )
    log_activity(
        user_id=user_id,
        action="sale.item_returned",
        details=(
            f"Returned {parsed['quantity']} x {item_label} from sale #{sale_item.sale_id} "
            f"(reason: {parsed['reason']}; {refund_note})"
        ),
        source=source,
    )
    return ret


@sales_bp.route("/returns", methods=["GET"])
@roles_required(*VIEW_ROLES)
def list_all_returns():
    """Every return across every sale, for Dashboard/Reports - not scoped
    to one sale (see list_sale_returns below for that). Supports the same
    date_from/date_to boundary parsing as GET /api/sales, applied to
    returned_at instead of sale_date.
    """
    query = SaleItemReturn.query.order_by(SaleItemReturn.returned_at.desc(), SaleItemReturn.id.desc())

    date_from = request.args.get("date_from")
    if date_from:
        parsed_from = _parse_boundary(date_from)
        if parsed_from is None:
            return jsonify({"error": "date_from must be a valid date (YYYY-MM-DD) or ISO-8601 timestamp"}), 400
        query = query.filter(SaleItemReturn.returned_at >= parsed_from)

    date_to = request.args.get("date_to")
    if date_to:
        parsed_to = _parse_boundary(date_to)
        if parsed_to is None:
            return jsonify({"error": "date_to must be a valid date (YYYY-MM-DD) or ISO-8601 timestamp"}), 400
        if len(date_to) <= 10:
            query = query.filter(SaleItemReturn.returned_at < parsed_to + timedelta(days=1))
        else:
            query = query.filter(SaleItemReturn.returned_at <= parsed_to)

    return jsonify([serialize_sale_item_return(r) for r in query.all()])


@sales_bp.route("/<int:sale_id>/returns", methods=["GET"])
@roles_required(*VIEW_ROLES)
def list_sale_returns(sale_id):
    sale = Sale.query.get(sale_id)
    if not sale:
        return jsonify({"error": f"Sale {sale_id} not found"}), 404

    returns = (
        SaleItemReturn.query.join(SaleItem, SaleItemReturn.sale_item_id == SaleItem.id)
        .filter(SaleItem.sale_id == sale_id)
        .order_by(SaleItemReturn.returned_at.desc(), SaleItemReturn.id.desc())
        .all()
    )
    return jsonify([serialize_sale_item_return(r) for r in returns])


@sales_bp.route("/<int:sale_id>/returns", methods=["POST"])
@roles_required(*CREATE_ROLES)
def create_sale_return(sale_id):
    sale = Sale.query.get(sale_id)
    if not sale:
        return jsonify({"error": f"Sale {sale_id} not found"}), 404

    data = request.get_json(silent=True) or {}
    sale_item_id = data.get("sale_item_id")
    if sale_item_id is None:
        return jsonify({"error": "sale_item_id is required"}), 400
    try:
        sale_item_id = int(sale_item_id)
    except (TypeError, ValueError):
        return jsonify({"error": "sale_item_id must be a number"}), 400

    sale_item = SaleItem.query.get(sale_item_id)
    if not sale_item or sale_item.sale_id != sale.id:
        return jsonify({"error": f"Sale item {sale_item_id} not found on sale {sale_id}"}), 404

    error, parsed = validate_return_payload(sale_item, data)
    if error:
        return jsonify({"error": error}), 400

    ret = create_return_core(sale_item, parsed, g.current_user["id"])
    return jsonify(serialize_sale_item_return(ret)), 201
