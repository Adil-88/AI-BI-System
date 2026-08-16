from flask import Blueprint, g, jsonify, request

from app import db
from app.models.activity_log import ActivitySource
from app.models.category import Category
from app.models.product import Product
from app.utils.activity_log import log_activity
from app.utils.auth import roles_required
from app.utils.validation import validate_field_lengths, validate_required_not_blanked

categories_bp = Blueprint("categories", __name__)

REQUIRED_FIELDS = ("name",)

# Same policy as Products (they're grouped together in the permission
# matrix): sales_manager and financial_analyst view-only, inventory_manager
# full. business_owner is included explicitly since roles_required() has no
# implicit owner bypass.
VIEW_ROLES = ("business_owner", "sales_manager", "inventory_manager", "financial_analyst")
MUTATE_ROLES = ("business_owner", "inventory_manager")


def serialize_category(category):
    return {
        "id": category.id,
        "name": category.name,
        "description": category.description,
    }


def validate_category_payload(data, partial=False):
    """Return an error message string, or None if the payload is valid."""
    error = validate_required_not_blanked(data, REQUIRED_FIELDS, partial)
    if error:
        return error

    return validate_field_lengths(data, {"name": 150})


@categories_bp.route("", methods=["GET"])
@roles_required(*VIEW_ROLES)
def list_categories():
    categories = Category.query.order_by(Category.id).all()
    return jsonify([serialize_category(c) for c in categories])


@categories_bp.route("/<int:category_id>", methods=["GET"])
@roles_required(*VIEW_ROLES)
def get_category(category_id):
    category = Category.query.get(category_id)
    if not category:
        return jsonify({"error": f"Category {category_id} not found"}), 404
    return jsonify(serialize_category(category))


def create_category_core(data, user_id, source=ActivitySource.manual):
    """Validate `data` the same way the REST route does and, if valid,
    create the category and log it. Returns (category, error) - exactly
    one is None. Shared by the REST route below and the chatbot's
    create_category tool (chatbot_tools.py).
    """
    error = validate_category_payload(data)
    if error:
        return None, error

    category = Category(
        name=data["name"],
        description=data.get("description"),
    )

    db.session.add(category)
    db.session.commit()

    log_activity(
        user_id=user_id,
        action="category.created",
        details=f"Created category '{category.name}'",
        source=source,
    )

    return category, None


@categories_bp.route("", methods=["POST"])
@roles_required(*MUTATE_ROLES)
def create_category():
    data = request.get_json(silent=True) or {}

    category, error = create_category_core(data, g.current_user["id"])
    if error:
        return jsonify({"error": error}), 400

    return jsonify(serialize_category(category)), 201


def update_category_core(category, data, user_id, source=ActivitySource.manual):
    """Validate `data` (partial) the same way the REST route does and, if
    valid, apply the changes to `category` and log it. Returns an error
    message, or None on success. Shared by the REST route below and the
    chatbot's edit_category tool (chatbot_tools.py).
    """
    error = validate_category_payload(data, partial=True)
    if error:
        return error

    for field in ("name", "description"):
        if field in data:
            setattr(category, field, data[field])

    db.session.commit()

    log_activity(
        user_id=user_id,
        action="category.updated",
        details=f"Updated category '{category.name}'",
        source=source,
    )

    return None


@categories_bp.route("/<int:category_id>", methods=["PUT"])
@roles_required(*MUTATE_ROLES)
def update_category(category_id):
    category = Category.query.get(category_id)
    if not category:
        return jsonify({"error": f"Category {category_id} not found"}), 404

    data = request.get_json(silent=True) or {}

    error = update_category_core(category, data, g.current_user["id"])
    if error:
        return jsonify({"error": error}), 400

    return jsonify(serialize_category(category))


def check_category_deletable(category):
    """Return an error message if `category` has dependent products, or
    None if it's safe to delete. Products reference their category as
    real current-state classification data - deleting the category out
    from under them would either orphan them or (as-is, no ON DELETE
    clause on the FK) trip the DB's FK constraint and surface as an
    unhandled 500. Block deletion outright instead, same reasoning
    suppliers.py/customers.py already apply to their own dependents.
    """
    product_count = Product.query.filter_by(category_id=category.id).count()
    if product_count:
        return (
            f"Cannot delete '{category.name}' - it still has {product_count} product"
            f"{'s' if product_count != 1 else ''} assigned to it. Categories with "
            "products can't be deleted, to avoid leaving them uncategorized unexpectedly."
        )
    return None


def delete_category_core(category, user_id, source=ActivitySource.manual):
    """Delete `category` and log it. Caller must have already confirmed via
    check_category_deletable that it has no dependent products. Shared by
    the REST route below and the chatbot's delete_category tool
    (chatbot_tools.py).
    """
    category_name = category.name

    db.session.delete(category)
    db.session.commit()

    log_activity(
        user_id=user_id,
        action="category.deleted",
        details=f"Deleted category '{category_name}'",
        source=source,
    )


@categories_bp.route("/<int:category_id>", methods=["DELETE"])
@roles_required(*MUTATE_ROLES)
def delete_category(category_id):
    category = Category.query.get(category_id)
    if not category:
        return jsonify({"error": f"Category {category_id} not found"}), 404

    error = check_category_deletable(category)
    if error:
        return jsonify({"error": error}), 409

    delete_category_core(category, g.current_user["id"])

    return jsonify({"message": f"Category {category_id} deleted"})
