from datetime import datetime, timedelta
from decimal import Decimal

from flask import Blueprint, jsonify, request

from app.models.expense import Expense
from app.models.product import Product
from app.models.product_supplier import ProductSupplier
from app.models.purchase_order import PurchaseOrder, PurchaseOrderStatus
from app.models.sale import PaymentStatus, Sale
from app.models.sale_item_return import SaleItemReturn
from app.routes.purchase_orders import VIEW_ROLES as PO_VIEW_ROLES
from app.utils.auth import roles_required, token_required

reports_bp = Blueprint("reports", __name__)

# Standard AR-aging bucket boundaries, in whole days overdue (today - due_date).
# "not_due" isn't really an aging bucket (nothing is overdue yet) but is
# included so the report covers every currently-unpaid sale, not just the
# overdue ones - matches how a real aging report always has a "Current"
# column alongside the overdue ones.
AGING_BUCKET_DEFS = [
    ("not_due", "Not yet due", None, 0),
    ("0-30", "0-30 days overdue", 1, 30),
    ("31-60", "31-60 days overdue", 31, 60),
    ("61-90", "61-90 days overdue", 61, 90),
    ("90+", "90+ days overdue", 91, None),
]


def _aging_bucket_for(days_overdue):
    if days_overdue <= 0:
        return "not_due"
    for key, _label, lo, hi in AGING_BUCKET_DEFS:
        if key == "not_due":
            continue
        if lo is not None and days_overdue < lo:
            continue
        if hi is not None and days_overdue > hi:
            continue
        return key
    return "90+"


@reports_bp.route("/expense-summary", methods=["GET"])
@token_required
def expense_summary():
    """Aggregate-only expense figures for Reports.jsx: a total and a
    category breakdown, optionally scoped to a date range - never any
    itemized data (no descriptions, no per-row amounts tied to a specific
    entry). This is deliberately open to every authenticated role
    (@token_required, no roles_required restriction) so Reports.jsx works
    for everyone, while the raw list/detail endpoints on
    GET /api/expenses stay restricted to business_owner/financial_analyst.
    """
    query = Expense.query

    date_from = request.args.get("date_from")
    if date_from:
        try:
            parsed_from = datetime.strptime(date_from, "%Y-%m-%d")
        except ValueError:
            return jsonify({"error": "date_from must be in YYYY-MM-DD format"}), 400
        query = query.filter(Expense.expense_date >= parsed_from)

    date_to = request.args.get("date_to")
    if date_to:
        try:
            parsed_to = datetime.strptime(date_to, "%Y-%m-%d")
        except ValueError:
            return jsonify({"error": "date_to must be in YYYY-MM-DD format"}), 400
        query = query.filter(Expense.expense_date < parsed_to + timedelta(days=1))

    # Selects only category + amount - never description, never id, never
    # user_id - so there's no itemized data to leak even in principle, not
    # just none returned.
    rows = query.with_entities(Expense.category, Expense.amount).all()

    total = 0.0
    by_category = {}
    for category, amount in rows:
        amt = float(amount)
        total += amt
        key = category or "Uncategorized"
        by_category[key] = by_category.get(key, 0.0) + amt

    categories = [
        {"category": category, "amount": round(amount, 2)}
        for category, amount in sorted(by_category.items(), key=lambda kv: kv[1], reverse=True)
    ]

    return jsonify({"total": round(total, 2), "categories": categories})


def compute_business_summary(date_from, date_to_exclusive):
    """The same aggregate business-health metrics Reports.jsx computes
    client-side (Profit Snapshot, Sales report, Returns report, top
    products/customers) - reimplemented here as the one shared source of
    truth for backend consumers (currently just the chatbot's
    check_business_summary tool, chatbot_tools.py). There's no way to
    literally share code with Reports.jsx across languages - if either's
    formulas ever change, update the other by hand to keep them matching:
      - revenue is net of returns recognized in the SAME range (by a
        return's own returned_at, not the underlying sale's date - a
        return is contra-revenue in the period it happens in, same
        treatment Reports.jsx uses - see project_returns_revenue_fixes).
      - cost of goods sold uses each product's cheapest linked-supplier
        cost, falling back to its own cost_price only if it has no
        supplier link - never reduced for returns, since returned stock
        is never restored to inventory (the cost was genuinely incurred).
      - "refunded vs revenue" is against GROSS revenue (before netting
        returns out), not the net figure - matches Reports.jsx exactly.

    date_from/date_to_exclusive are naive UTC datetimes, same convention
    every other chatbot check_* tool uses for date filtering - date_to is
    the exclusive upper bound (the instant right after the last day to
    include), so callers pass e.g. `date_to + timedelta(days=1)` for an
    inclusive end date.
    """
    sales = Sale.query.filter(Sale.sale_date >= date_from, Sale.sale_date < date_to_exclusive).all()
    returns_in_range = SaleItemReturn.query.filter(
        SaleItemReturn.returned_at >= date_from, SaleItemReturn.returned_at < date_to_exclusive
    ).all()

    gross_revenue = sum((s.total_amount for s in sales), Decimal("0"))
    total_discount = sum((s.discount_amount for s in sales), Decimal("0"))
    total_returned = sum((r.sale_item.unit_price * r.quantity for r in returns_in_range), Decimal("0"))
    net_revenue = gross_revenue - total_returned

    # Effective per-product cost, batch-loaded once for every product
    # actually sold in range (mirrors Reports.jsx's productCostById, built
    # per-product client-side there since it already fetches per product;
    # doing it as two batched queries here is the equivalent server-side
    # shape, not a different formula).
    product_ids_in_range = {
        item.product_id for sale in sales for item in sale.sale_items if item.product_id is not None
    }
    cost_by_product_id = {}
    if product_ids_in_range:
        links_by_product = {}
        for link in ProductSupplier.query.filter(ProductSupplier.product_id.in_(product_ids_in_range)).all():
            links_by_product.setdefault(link.product_id, []).append(float(link.cost_price))
        products_by_id = {p.id: p for p in Product.query.filter(Product.id.in_(product_ids_in_range)).all()}
        for product_id in product_ids_in_range:
            product_links = links_by_product.get(product_id)
            if product_links:
                cost_by_product_id[product_id] = min(product_links)
            else:
                product = products_by_id.get(product_id)
                cost_by_product_id[product_id] = float(product.cost_price or 0) if product else 0.0

    # Net of returns recorded within this same range (by returned_at, via
    # returns_in_range - the exact rows total_returned above already sums),
    # mirroring Reports.jsx's own filteredReturns-based netting for these
    # same two breakdowns. Keyed two ways: per sale_item_id for the product
    # breakdown (a sale can have several lines), per sale_id for the
    # customer breakdown (summed across every line on that sale). units
    # stays gross (a returned sale still happened) - only revenue is netted.
    returned_amount_by_sale_item_id = {}
    returned_amount_by_sale_id = {}
    for r in returns_in_range:
        amount = float(r.sale_item.unit_price) * r.quantity
        returned_amount_by_sale_item_id[r.sale_item_id] = (
            returned_amount_by_sale_item_id.get(r.sale_item_id, 0.0) + amount
        )
        returned_amount_by_sale_id[r.sale_item.sale_id] = returned_amount_by_sale_id.get(r.sale_item.sale_id, 0.0) + amount

    cogs = 0.0
    revenue_by_product = {}
    revenue_by_customer = {}
    for sale in sales:
        for item in sale.sale_items:
            if item.product_id is None:
                continue  # services carry no cost basis, same as Reports.jsx
            cogs += cost_by_product_id.get(item.product_id, 0.0) * item.quantity
            stats = revenue_by_product.setdefault(
                item.product_id,
                {
                    "name": item.product.name if item.product else f"Product #{item.product_id}",
                    "revenue": 0.0,
                    "units": 0,
                },
            )
            stats["revenue"] += float(item.subtotal) - returned_amount_by_sale_item_id.get(item.id, 0.0)
            stats["units"] += item.quantity

        # Walk-in (no customer_id) sales are grouped into one "Walk-in"
        # entry rather than excluded, same as Reports.jsx.
        key = sale.customer_id if sale.customer_id is not None else "walk-in"
        name = sale.customer.name if sale.customer_id is not None and sale.customer else "Walk-in"
        cust = revenue_by_customer.setdefault(key, {"name": name, "revenue": 0.0})
        cust["revenue"] += float(sale.total_amount) - returned_amount_by_sale_id.get(sale.id, 0.0)

    top_products_by_revenue = sorted(revenue_by_product.values(), key=lambda p: p["revenue"], reverse=True)[:5]
    top_products_by_units = sorted(revenue_by_product.values(), key=lambda p: p["units"], reverse=True)[:5]
    top_customers_by_revenue = sorted(revenue_by_customer.values(), key=lambda c: c["revenue"], reverse=True)[:5]

    total_expenses = (
        Expense.query.filter(Expense.expense_date >= date_from, Expense.expense_date < date_to_exclusive)
        .with_entities(Expense.amount)
        .all()
    )
    total_expenses = float(sum((amount for (amount,) in total_expenses), Decimal("0")))

    gross_profit = float(net_revenue) - cogs
    net_profit = gross_profit - total_expenses
    total_refunded = float(total_returned)
    refunded_vs_revenue_percent = (total_refunded / float(gross_revenue) * 100) if gross_revenue > 0 else 0.0

    return {
        "date_from": date_from.date().isoformat(),
        "date_to": (date_to_exclusive - timedelta(days=1)).date().isoformat(),
        "revenue": round(float(net_revenue), 2),
        "gross_revenue": round(float(gross_revenue), 2),
        "cost_of_goods_sold": round(cogs, 2),
        "total_expenses": round(total_expenses, 2),
        "gross_profit": round(gross_profit, 2),
        "net_profit": round(net_profit, 2),
        "total_discount_given": round(float(total_discount), 2),
        "number_of_sales": len(sales),
        "top_products_by_revenue": [
            {"name": p["name"], "revenue": round(p["revenue"], 2)} for p in top_products_by_revenue
        ],
        "top_products_by_units": [{"name": p["name"], "units": p["units"]} for p in top_products_by_units],
        "top_customers_by_revenue": [
            {"name": c["name"], "revenue": round(c["revenue"], 2)} for c in top_customers_by_revenue
        ],
        "returns": {
            "total_returns": len(returns_in_range),
            "total_refunded": round(total_refunded, 2),
            "refunded_vs_revenue_percent": round(refunded_vs_revenue_percent, 2),
        },
    }


def compute_aging_report(as_of=None):
    """Accounts-receivable aging: every currently-unpaid sale, bucketed by
    how many days past its due_date it is. The single shared source of
    truth for this - Reports.jsx's Receivables section and the chatbot's
    check_aging_report tool both call this rather than each recomputing it.

    "Amount owed" per sale is its own net_total (total_amount minus every
    return recorded against it, from serialize_sale - the exact same
    figure the Sale detail view and the Sales list already show as
    "Total") - reused directly rather than recomputed here, so this can
    never drift from what a return actually did to a specific sale. A
    sale whose net_total has been returned down to 0 is excluded - there's
    nothing left to collect on it even though payment_status is still
    technically 'unpaid'.

    as_of defaults to today (UTC) - overridable only for tests.
    """
    # Imported here, not at module level, to avoid a circular import:
    # routes/sales.py doesn't import anything from routes/reports.py, but
    # keeping this import local mirrors how chatbot_tools.py already
    # imports serialize_sale-adjacent helpers lazily-at-use-site elsewhere
    # in this codebase's cross-route reuse.
    from app.routes.sales import serialize_sale

    today = as_of or datetime.utcnow().date()

    unpaid_sales = Sale.query.filter(Sale.payment_status == PaymentStatus.unpaid).all()

    buckets = {key: {"label": label, "total_owed": 0.0, "count": 0, "sales": []} for key, label, _, _ in AGING_BUCKET_DEFS}
    overall_total = 0.0

    for sale in unpaid_sales:
        if not sale.due_date:
            continue  # shouldn't happen - due_date is required for an unpaid sale at creation
        data = serialize_sale(sale)
        amount_owed = data["net_total"]
        if amount_owed <= 0:
            continue

        days_overdue = (today - sale.due_date).days
        bucket_key = _aging_bucket_for(days_overdue)
        buckets[bucket_key]["sales"].append(
            {
                "sale_id": sale.id,
                "customer_name": data["customer_name"] or "Walk-in",
                "amount_owed": round(amount_owed, 2),
                "due_date": data["due_date"],
                "days_overdue": days_overdue,
            }
        )
        buckets[bucket_key]["total_owed"] = round(buckets[bucket_key]["total_owed"] + amount_owed, 2)
        buckets[bucket_key]["count"] += 1
        overall_total += amount_owed

    # Most-overdue-first within each bucket - the table's own default sort
    # (Reports.jsx) matches this, so the API response is already in a
    # sensible order before any client-side re-sort.
    for bucket in buckets.values():
        bucket["sales"].sort(key=lambda s: s["days_overdue"], reverse=True)

    return {
        "as_of": today.isoformat(),
        "overall_total_owed": round(overall_total, 2),
        "overall_count": sum(b["count"] for b in buckets.values()),
        "buckets": [{"key": key, **buckets[key]} for key, _label, _lo, _hi in AGING_BUCKET_DEFS],
    }


@reports_bp.route("/aging", methods=["GET"])
@token_required
def aging_report():
    """Same accessibility as expense-summary - aggregate-ish figures (this
    one does include per-sale rows, but the same rows are already visible
    to every role via GET /api/sales?payment_status=unpaid, so there's no
    additional exposure here versus what's already reachable)."""
    return jsonify(compute_aging_report())


# Accounts-payable bucket boundaries, in whole days since order_date. Unlike
# a Sale, a PurchaseOrder has no due_date field at all (no payment-terms
# concept exists in this app), so days-since-ordered is the closest
# equivalent measure of how long a supplier payment has been outstanding -
# there's no "not yet due" bucket here (see AGING_BUCKET_DEFS above) because
# every unpaid order's order_date is already in the past by definition, so
# nothing could ever land in a not-yet-due state the way an AR sale can (a
# due_date set for the future).
PAYABLE_BUCKET_DEFS = [
    ("0-30", "0-30 days", 0, 30),
    ("31-60", "31-60 days", 31, 60),
    ("61-90", "61-90 days", 61, 90),
    ("90+", "90+ days", 91, None),
]


def _payable_bucket_for(days_outstanding):
    for key, _label, lo, hi in PAYABLE_BUCKET_DEFS:
        if days_outstanding < lo:
            continue
        if hi is not None and days_outstanding > hi:
            continue
        return key
    return "90+"


def compute_payable_report(as_of=None):
    """Accounts payable: every currently-unpaid, non-cancelled purchase
    order, bucketed by how many days since it was ordered. The single
    shared source of truth for this - Reports.jsx's Payables section, the
    Dashboard's "Payments Due to Suppliers" card, and the chatbot's
    check_po_payments tool all call this rather than each recomputing it.

    Entirely independent of compute_aging_report above: this reads only
    PurchaseOrder rows, that one reads only Sale rows, and neither result
    feeds into the other - so there is no shared total or per-row overlap
    between accounts receivable and accounts payable to accidentally
    double-count.

    A cancelled order is excluded even if it's still marked unpaid -
    there's nothing left to actually pay a supplier for on an order that
    was never fulfilled. "Amount owed" per order is the plain sum of its
    own line items (quantity * unit_cost) - unlike a Sale, a PurchaseOrder
    has no returns-to-supplier concept in this app to net out.

    as_of defaults to today (UTC) - overridable only for tests.
    """
    today = as_of or datetime.utcnow().date()

    unpaid_orders = PurchaseOrder.query.filter(
        PurchaseOrder.payment_status == PaymentStatus.unpaid,
        PurchaseOrder.status != PurchaseOrderStatus.cancelled,
    ).all()

    buckets = {
        key: {"label": label, "total_owed": 0.0, "count": 0, "orders": []}
        for key, label, _, _ in PAYABLE_BUCKET_DEFS
    }
    overall_total = 0.0

    for po in unpaid_orders:
        order_date = po.order_date.date() if po.order_date else today
        amount_owed = sum(float(item.unit_cost) * item.quantity for item in po.items)
        if amount_owed <= 0:
            continue

        days_outstanding = (today - order_date).days
        bucket_key = _payable_bucket_for(days_outstanding)
        buckets[bucket_key]["orders"].append(
            {
                "po_id": po.id,
                "supplier_name": po.supplier.name if po.supplier else "Unknown supplier",
                "amount_owed": round(amount_owed, 2),
                "order_date": order_date.isoformat(),
                "days_outstanding": days_outstanding,
            }
        )
        buckets[bucket_key]["total_owed"] = round(buckets[bucket_key]["total_owed"] + amount_owed, 2)
        buckets[bucket_key]["count"] += 1
        overall_total += amount_owed

    # Longest-outstanding first within each bucket - the table's own
    # default sort (Reports.jsx) matches this, same convention
    # compute_aging_report uses for AR.
    for bucket in buckets.values():
        bucket["orders"].sort(key=lambda o: o["days_outstanding"], reverse=True)

    return {
        "as_of": today.isoformat(),
        "overall_total_owed": round(overall_total, 2),
        "overall_count": sum(b["count"] for b in buckets.values()),
        "buckets": [{"key": key, **buckets[key]} for key, _label, _lo, _hi in PAYABLE_BUCKET_DEFS],
    }


@reports_bp.route("/payable", methods=["GET"])
@roles_required(*PO_VIEW_ROLES)
def payable_report():
    """Unlike aging_report above, this is NOT open to every role - it
    exposes purchase-order-level data (supplier names, order amounts), so
    it's gated the same as every other purchase-order view (PO_VIEW_ROLES,
    which excludes sales_manager - see routes/purchase_orders.py). The
    per-order rows here are already reachable via
    GET /api/purchase-orders?status=pending for anyone who can see this."""
    return jsonify(compute_payable_report())
