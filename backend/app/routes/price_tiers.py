from flask import Blueprint, g, jsonify, request

from app import db
from app.models.activity_log import ActivitySource
from app.models.product import Product
from app.models.product_price_tier import ProductPriceTier
from app.utils.activity_log import log_activity
from app.utils.auth import roles_required

price_tiers_bp = Blueprint("price_tiers", __name__)

# Price tiers are a sub-resource of products - same policy as products.py:
# sales_manager and financial_analyst view-only, inventory_manager full.
# business_owner is included explicitly since roles_required() has no
# implicit owner bypass.
VIEW_ROLES = ("business_owner", "sales_manager", "inventory_manager", "financial_analyst")
MUTATE_ROLES = ("business_owner", "inventory_manager")


def serialize_tier(tier):
    return {
        "id": tier.id,
        "product_id": tier.product_id,
        "min_quantity": tier.min_quantity,
        "unit_price": float(tier.unit_price),
    }


def _parse_positive_int(value):
    """Parse a strictly-whole-number positive quantity. Returns (int, error).

    Deliberately stricter than bare int(value): int(2.9) truncates to 2
    with no error, which would silently save a fractional min_quantity a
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


def validate_tier_payload(product_id, data, partial=False, exclude_tier_id=None):
    """Return an error message string, or None if the payload is valid."""
    if "min_quantity" in data or not partial:
        if data.get("min_quantity") in (None, ""):
            return "Missing required field: min_quantity"
        min_quantity, error = _parse_positive_int(data["min_quantity"])
        if error:
            return f"min_quantity {error}"

        duplicate_query = ProductPriceTier.query.filter_by(
            product_id=product_id, min_quantity=min_quantity
        )
        if exclude_tier_id is not None:
            duplicate_query = duplicate_query.filter(ProductPriceTier.id != exclude_tier_id)
        if duplicate_query.first():
            return f"A price tier with min_quantity {min_quantity} already exists for this product"

    if "unit_price" in data or not partial:
        if data.get("unit_price") in (None, ""):
            return "Missing required field: unit_price"
        try:
            if float(data["unit_price"]) <= 0:
                return "unit_price must be a positive number"
        except (TypeError, ValueError):
            return "unit_price must be a number"

    return None


@price_tiers_bp.route("/products/<int:product_id>/price-tiers", methods=["GET"])
@roles_required(*VIEW_ROLES)
def list_price_tiers(product_id):
    if not Product.query.get(product_id):
        return jsonify({"error": f"Product {product_id} not found"}), 404

    tiers = (
        ProductPriceTier.query.filter_by(product_id=product_id)
        .order_by(ProductPriceTier.min_quantity.asc())
        .all()
    )
    return jsonify([serialize_tier(t) for t in tiers])


def create_price_tier_core(product, data, user_id, source=ActivitySource.manual):
    """Validate `data` the same way the REST route does and, if valid,
    create the price tier and log it. Returns (tier, error) - exactly one
    is None. Shared by the REST route below and the chatbot's
    add_price_tier tool (chatbot_tools.py).
    """
    error = validate_tier_payload(product.id, data)
    if error:
        return None, error

    min_quantity, _ = _parse_positive_int(data["min_quantity"])
    tier = ProductPriceTier(
        product_id=product.id,
        min_quantity=min_quantity,
        unit_price=data["unit_price"],
    )
    db.session.add(tier)
    db.session.commit()

    log_activity(
        user_id=user_id,
        action="price_tier.created",
        details=f"Added price tier (qty {tier.min_quantity}+) to product '{product.name}'",
        source=source,
    )

    return tier, None


@price_tiers_bp.route("/products/<int:product_id>/price-tiers", methods=["POST"])
@roles_required(*MUTATE_ROLES)
def create_price_tier(product_id):
    product = Product.query.get(product_id)
    if not product:
        return jsonify({"error": f"Product {product_id} not found"}), 404

    data = request.get_json(silent=True) or {}

    tier, error = create_price_tier_core(product, data, g.current_user["id"])
    if error:
        return jsonify({"error": error}), 400

    return jsonify(serialize_tier(tier)), 201


@price_tiers_bp.route("/price-tiers/<int:tier_id>", methods=["PUT"])
@roles_required(*MUTATE_ROLES)
def update_price_tier(tier_id):
    tier = ProductPriceTier.query.get(tier_id)
    if not tier:
        return jsonify({"error": f"Price tier {tier_id} not found"}), 404

    data = request.get_json(silent=True) or {}

    error = validate_tier_payload(tier.product_id, data, partial=True, exclude_tier_id=tier.id)
    if error:
        return jsonify({"error": error}), 400

    if "min_quantity" in data:
        tier.min_quantity, _ = _parse_positive_int(data["min_quantity"])
    if "unit_price" in data:
        tier.unit_price = data["unit_price"]

    db.session.commit()

    log_activity(
        user_id=g.current_user["id"],
        action="price_tier.updated",
        details=f"Updated price tier (qty {tier.min_quantity}+) for product '{tier.product.name}'",
    )

    return jsonify(serialize_tier(tier))


@price_tiers_bp.route("/price-tiers/<int:tier_id>", methods=["DELETE"])
@roles_required(*MUTATE_ROLES)
def delete_price_tier(tier_id):
    tier = ProductPriceTier.query.get(tier_id)
    if not tier:
        return jsonify({"error": f"Price tier {tier_id} not found"}), 404

    product_name = tier.product.name
    min_quantity = tier.min_quantity

    db.session.delete(tier)
    db.session.commit()

    log_activity(
        user_id=g.current_user["id"],
        action="price_tier.deleted",
        details=f"Deleted price tier (qty {min_quantity}+) from product '{product_name}'",
    )

    return jsonify({"message": f"Price tier {tier_id} deleted"})
