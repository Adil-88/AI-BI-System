from flask import Blueprint, g, jsonify, request

from app import db
from app.models.activity_log import ActivitySource
from app.models.category import Category
from app.models.product import Product
from app.models.product_price_tier import ProductPriceTier
from app.models.product_supplier import ProductSupplier
from app.models.purchase_order import PurchaseOrderItem
from app.models.sale_item import SaleItem
from app.models.stock_movement import StockMovement
from app.utils.activity_log import log_activity
from app.utils.auth import roles_required
from app.utils.validation import validate_field_lengths, validate_required_not_blanked

products_bp = Blueprint("products", __name__)

# category_id is required - every product must be classified on creation
# (and can't be blanked back out on an update either, same as name/price -
# see validate_required_not_blanked). cost_price is still technically
# required by this same validator, but is no longer collected anywhere in
# the UI (manual or chatbot) - both send a hardcoded 0.
REQUIRED_FIELDS = ("name", "cost_price", "selling_price", "category_id")

DEFAULT_PER_PAGE = 25
MAX_PER_PAGE = 100

# sales_manager and financial_analyst are view-only; inventory_manager has
# full access. business_owner is included explicitly in every tuple since
# roles_required() has no implicit owner bypass.
VIEW_ROLES = ("business_owner", "sales_manager", "inventory_manager", "financial_analyst")
MUTATE_ROLES = ("business_owner", "inventory_manager")


def serialize_product(product):
    return {
        "id": product.id,
        "name": product.name,
        "description": product.description,
        "category_id": product.category_id,
        "cost_price": float(product.cost_price),
        "selling_price": float(product.selling_price),
        "stock_quantity": product.stock_quantity,
        "reorder_level": product.reorder_level,
        "created_at": product.created_at.isoformat() if product.created_at else None,
    }


def validate_product_payload(data, partial=False):
    """Return an error message string, or None if the payload is valid."""
    error = validate_required_not_blanked(data, REQUIRED_FIELDS, partial)
    if error:
        return error

    error = validate_field_lengths(data, {"name": 150})
    if error:
        return error

    for price_field in ("cost_price", "selling_price"):
        if price_field in data and data[price_field] is not None:
            try:
                if float(data[price_field]) < 0:
                    return f"{price_field} must be a non-negative number"
            except (TypeError, ValueError):
                return f"{price_field} must be a number"

    for int_field in ("stock_quantity", "reorder_level"):
        if int_field in data and data[int_field] is not None:
            try:
                if int(data[int_field]) < 0:
                    return f"{int_field} must be a non-negative integer"
            except (TypeError, ValueError):
                return f"{int_field} must be an integer"

    if data.get("category_id") is not None:
        if not Category.query.get(data["category_id"]):
            return f"category_id {data['category_id']} does not exist"

    return None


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


@products_bp.route("", methods=["GET"])
@roles_required(*VIEW_ROLES)
def list_products():
    query = Product.query.order_by(Product.id)

    category_id = request.args.get("category_id")
    if category_id:
        try:
            query = query.filter(Product.category_id == int(category_id))
        except ValueError:
            return jsonify({"error": "category_id must be an integer"}), 400

    if request.args.get("low_stock_only") in ("true", "1"):
        query = query.filter(Product.stock_quantity <= Product.reorder_level)

    search = request.args.get("search")
    if search:
        like = f"%{search}%"
        query = query.filter(db.or_(Product.name.ilike(like), Product.description.ilike(like)))

    # Pagination is opt-in: callers that don't pass `page` at all (e.g.
    # Reports.jsx, Header.jsx, ProductsContext.jsx, Sales.jsx's line-item
    # picker - all of which need the full list) keep getting the plain
    # array they've always gotten.
    if "page" not in request.args:
        return jsonify([serialize_product(p) for p in query.all()])

    page, per_page, error = _parse_pagination()
    if error:
        return error

    total = query.count()
    total_pages = max(1, (total + per_page - 1) // per_page)
    products = query.offset((page - 1) * per_page).limit(per_page).all()

    return jsonify(
        {
            "items": [serialize_product(p) for p in products],
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
        }
    )


@products_bp.route("/<int:product_id>", methods=["GET"])
@roles_required(*VIEW_ROLES)
def get_product(product_id):
    product = Product.query.get(product_id)
    if not product:
        return jsonify({"error": f"Product {product_id} not found"}), 404
    return jsonify(serialize_product(product))


def create_product_core(data, user_id, source=ActivitySource.manual):
    """Validate `data` the same way the REST route does and, if valid,
    create the product and log it. Returns (product, error) - exactly one
    is None. Shared by the REST route below and the chatbot's
    create_product tool (chatbot_tools.py).
    """
    error = validate_product_payload(data)
    if error:
        return None, error

    product = Product(
        name=data["name"],
        description=data.get("description"),
        category_id=data.get("category_id"),
        cost_price=data["cost_price"],
        selling_price=data["selling_price"],
        stock_quantity=data.get("stock_quantity", 0),
        reorder_level=data.get("reorder_level", 0),
    )

    db.session.add(product)
    db.session.commit()

    log_activity(
        user_id=user_id,
        action="product.created",
        details=f"Created product '{product.name}'",
        source=source,
    )

    return product, None


@products_bp.route("", methods=["POST"])
@roles_required(*MUTATE_ROLES)
def create_product():
    data = request.get_json(silent=True) or {}

    product, error = create_product_core(data, g.current_user["id"])
    if error:
        return jsonify({"error": error}), 400

    return jsonify(serialize_product(product)), 201


def update_product_core(product, data, user_id, source=ActivitySource.manual):
    """Validate `data` (partial) the same way the REST route does and, if
    valid, apply the changes to `product` and log it. Returns an error
    message, or None on success. stock_quantity is rejected outright, same
    as the REST route - it only ever changes via Purchase Orders (receiving)
    or the sales flow, never a direct edit. Shared by the REST route below
    and the chatbot's edit_product tool (chatbot_tools.py).
    """
    if "stock_quantity" in data:
        return (
            "stock_quantity cannot be changed via this endpoint - use Purchase Orders "
            "(receiving) or the sales flow instead"
        )

    error = validate_product_payload(data, partial=True)
    if error:
        return error

    for field in (
        "name",
        "description",
        "category_id",
        "cost_price",
        "selling_price",
        "reorder_level",
    ):
        if field in data:
            setattr(product, field, data[field])

    db.session.commit()

    log_activity(
        user_id=user_id,
        action="product.updated",
        details=f"Updated product '{product.name}'",
        source=source,
    )

    return None


@products_bp.route("/<int:product_id>", methods=["PUT"])
@roles_required(*MUTATE_ROLES)
def update_product(product_id):
    product = Product.query.get(product_id)
    if not product:
        return jsonify({"error": f"Product {product_id} not found"}), 404

    data = request.get_json(silent=True) or {}

    error = update_product_core(product, data, g.current_user["id"])
    if error:
        return jsonify({"error": error}), 400

    return jsonify(serialize_product(product))


def check_product_deletable(product):
    """Return an error message if `product` has dependent sales, stock
    movements, or purchase order history, or None if it's safe to delete.
    Sales, stock movements, and purchase-order line items are historical
    records of things that actually happened - deleting the product out
    from under them would corrupt that history (Reports.jsx's COGS/
    revenue-by-product breakdowns, the stock-movement audit trail, and PO
    records all resolve product_id). Block deletion outright rather than
    silently orphaning/nulling that data. Previously this wasn't checked at
    all: deleting a product with sale_items caused SQLAlchemy to try
    nulling sale_items.product_id (the default behavior for a relationship
    with no delete-cascade configured), which trips the
    ck_sale_item_product_or_service check constraint and surfaces as an
    unhandled 500 for literally every product that has ever been sold.
    """
    blockers = []
    sale_item_count = SaleItem.query.filter_by(product_id=product.id).count()
    if sale_item_count:
        blockers.append(f"{sale_item_count} sale line item{'s' if sale_item_count != 1 else ''}")
    stock_movement_count = StockMovement.query.filter_by(product_id=product.id).count()
    if stock_movement_count:
        blockers.append(
            f"{stock_movement_count} stock movement record{'s' if stock_movement_count != 1 else ''}"
        )
    po_item_count = PurchaseOrderItem.query.filter_by(product_id=product.id).count()
    if po_item_count:
        blockers.append(f"{po_item_count} purchase order line item{'s' if po_item_count != 1 else ''}")

    if blockers:
        return (
            f"Cannot delete '{product.name}' - it still has {', '.join(blockers)} on record. "
            "Products with sales, stock, or purchase order history can't be deleted, to keep "
            "that history intact."
        )
    return None


def delete_product_core(product, user_id, source=ActivitySource.manual):
    """Delete `product` (and its supplier links/price tiers) and log it.
    Caller must have already confirmed via check_product_deletable that it
    has no dependent history. Shared by the REST route below and the
    chatbot's delete_product tool (chatbot_tools.py).
    """
    # Supplier links and price tiers are pure current-state configuration,
    # not historical records, so they're safe to remove alongside the
    # product (unlike the tables checked above, Product has no relationship
    # declared for either, so SQLAlchemy wouldn't touch them on its own).
    ProductSupplier.query.filter_by(product_id=product.id).delete()
    ProductPriceTier.query.filter_by(product_id=product.id).delete()

    product_name = product.name

    db.session.delete(product)
    db.session.commit()

    log_activity(
        user_id=user_id,
        action="product.deleted",
        details=f"Deleted product '{product_name}'",
        source=source,
    )


@products_bp.route("/<int:product_id>", methods=["DELETE"])
@roles_required(*MUTATE_ROLES)
def delete_product(product_id):
    product = Product.query.get(product_id)
    if not product:
        return jsonify({"error": f"Product {product_id} not found"}), 404

    error = check_product_deletable(product)
    if error:
        return jsonify({"error": error}), 409

    delete_product_core(product, g.current_user["id"])

    return jsonify({"message": f"Product {product_id} deleted"})
