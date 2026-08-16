from flask import Blueprint, g, jsonify, request

from app import db
from app.models.activity_log import ActivitySource
from app.models.product import Product
from app.models.product_supplier import ProductSupplier
from app.models.supplier import Supplier
from app.utils.activity_log import log_activity
from app.utils.auth import roles_required

product_suppliers_bp = Blueprint("product_suppliers", __name__)

# Product<->supplier links are a sub-resource of products - same policy as
# products.py: sales_manager and financial_analyst view-only,
# inventory_manager full. business_owner is included explicitly since
# roles_required() has no implicit owner bypass.
VIEW_ROLES = ("business_owner", "sales_manager", "inventory_manager", "financial_analyst")
MUTATE_ROLES = ("business_owner", "inventory_manager")


def serialize_product_supplier(link):
    return {
        "id": link.id,
        "product_id": link.product_id,
        "product_name": link.product.name if link.product else None,
        "supplier_id": link.supplier_id,
        "supplier_name": link.supplier.name if link.supplier else None,
        "cost_price": float(link.cost_price),
    }


def validate_cost_price(data, partial=False):
    """Return an error message string, or None if the payload is valid."""
    if "cost_price" in data or not partial:
        if data.get("cost_price") in (None, ""):
            return "Missing required field: cost_price"
        try:
            if float(data["cost_price"]) <= 0:
                return "cost_price must be a positive number"
        except (TypeError, ValueError):
            return "cost_price must be a number"
    return None


@product_suppliers_bp.route("/products/<int:product_id>/suppliers", methods=["GET"])
@roles_required(*VIEW_ROLES)
def list_product_suppliers(product_id):
    if not Product.query.get(product_id):
        return jsonify({"error": f"Product {product_id} not found"}), 404

    links = (
        ProductSupplier.query.filter_by(product_id=product_id)
        .order_by(ProductSupplier.id)
        .all()
    )
    return jsonify([serialize_product_supplier(link) for link in links])


def create_product_supplier_link_core(product, supplier, cost_price, user_id, source=ActivitySource.manual):
    """Create a product<->supplier link and log it. Returns (link, error) -
    exactly one is None. Caller must pass a real Product/Supplier; this
    still re-checks the "already linked" and cost_price rules itself since
    those depend on the exact pair, not just presence. Shared by the REST
    route below and the chatbot's create/edit product tools
    (chatbot_tools.py).
    """
    if ProductSupplier.query.filter_by(product_id=product.id, supplier_id=supplier.id).first():
        return None, f"Product {product.id} is already linked to supplier {supplier.id}"

    error = validate_cost_price({"cost_price": cost_price})
    if error:
        return None, error

    link = ProductSupplier(product_id=product.id, supplier_id=supplier.id, cost_price=cost_price)
    db.session.add(link)
    db.session.commit()

    log_activity(
        user_id=user_id,
        action="product_supplier.created",
        details=f"Linked supplier '{supplier.name}' to product '{product.name}'",
        source=source,
    )

    return link, None


@product_suppliers_bp.route("/products/<int:product_id>/suppliers", methods=["POST"])
@roles_required(*MUTATE_ROLES)
def link_supplier_to_product(product_id):
    product = Product.query.get(product_id)
    if not product:
        return jsonify({"error": f"Product {product_id} not found"}), 404

    data = request.get_json(silent=True) or {}

    if data.get("supplier_id") in (None, ""):
        return jsonify({"error": "Missing required field: supplier_id"}), 400
    supplier = Supplier.query.get(data["supplier_id"])
    if not supplier:
        return jsonify({"error": f"supplier_id {data['supplier_id']} does not exist"}), 400

    error = validate_cost_price(data)
    if error:
        return jsonify({"error": error}), 400

    link, error = create_product_supplier_link_core(product, supplier, data["cost_price"], g.current_user["id"])
    if error:
        return jsonify({"error": error}), 400

    return jsonify(serialize_product_supplier(link)), 201


def update_product_supplier_cost_core(link, cost_price, user_id, source=ActivitySource.manual):
    """Update an existing product<->supplier link's cost_price and log it.
    Returns an error message, or None on success. Shared by the REST route
    below and the chatbot's edit_product tool (chatbot_tools.py).
    """
    error = validate_cost_price({"cost_price": cost_price})
    if error:
        return error

    link.cost_price = cost_price
    db.session.commit()

    log_activity(
        user_id=user_id,
        action="product_supplier.updated",
        details=f"Updated cost price for supplier '{link.supplier.name}' on product '{link.product.name}'",
        source=source,
    )

    return None


@product_suppliers_bp.route("/product-suppliers/<int:link_id>", methods=["PUT"])
@roles_required(*MUTATE_ROLES)
def update_product_supplier(link_id):
    link = ProductSupplier.query.get(link_id)
    if not link:
        return jsonify({"error": f"Product-supplier link {link_id} not found"}), 404

    data = request.get_json(silent=True) or {}

    error = validate_cost_price(data, partial=True)
    if error:
        return jsonify({"error": error}), 400

    # Always commits+logs, same as before this was extracted - even a body
    # with no cost_price (a no-op) - re-applying the existing value keeps
    # that behavior without update_product_supplier_cost_core needing a
    # separate no-op path.
    cost_price = data["cost_price"] if "cost_price" in data else link.cost_price
    error = update_product_supplier_cost_core(link, cost_price, g.current_user["id"])
    if error:
        return jsonify({"error": error}), 400

    return jsonify(serialize_product_supplier(link))


@product_suppliers_bp.route("/product-suppliers/<int:link_id>", methods=["DELETE"])
@roles_required(*MUTATE_ROLES)
def unlink_supplier_from_product(link_id):
    link = ProductSupplier.query.get(link_id)
    if not link:
        return jsonify({"error": f"Product-supplier link {link_id} not found"}), 404

    product_name = link.product.name
    supplier_name = link.supplier.name

    db.session.delete(link)
    db.session.commit()

    log_activity(
        user_id=g.current_user["id"],
        action="product_supplier.deleted",
        details=f"Unlinked supplier '{supplier_name}' from product '{product_name}'",
    )

    return jsonify({"message": f"Product-supplier link {link_id} deleted"})


@product_suppliers_bp.route("/suppliers/<int:supplier_id>/products", methods=["GET"])
@roles_required(*VIEW_ROLES)
def list_supplier_products(supplier_id):
    if not Supplier.query.get(supplier_id):
        return jsonify({"error": f"Supplier {supplier_id} not found"}), 404

    links = (
        ProductSupplier.query.filter_by(supplier_id=supplier_id)
        .order_by(ProductSupplier.id)
        .all()
    )
    return jsonify([serialize_product_supplier(link) for link in links])
