from flask import Blueprint, g, jsonify, request

from app import db
from app.models.activity_log import ActivitySource
from app.models.sale_item import SaleItem
from app.models.service import Service
from app.utils.activity_log import log_activity
from app.utils.auth import roles_required
from app.utils.validation import validate_field_lengths, validate_required_not_blanked

services_bp = Blueprint("services", __name__)

REQUIRED_FIELDS = ("name", "price")

DEFAULT_PER_PAGE = 25
MAX_PER_PAGE = 100

# ASSUMPTION: services weren't in the original permission matrix - applying
# the same policy as Products since they're managed alongside products
# conceptually (sales_manager/financial_analyst view-only, inventory_manager
# full). Flag for adjustment if that's wrong. business_owner is included
# explicitly since roles_required() has no implicit owner bypass.
VIEW_ROLES = ("business_owner", "sales_manager", "inventory_manager", "financial_analyst")
MUTATE_ROLES = ("business_owner", "inventory_manager")


def serialize_service(service):
    return {
        "id": service.id,
        "name": service.name,
        "description": service.description,
        "price": float(service.price),
    }


def validate_service_payload(data, partial=False):
    """Return an error message string, or None if the payload is valid."""
    error = validate_required_not_blanked(data, REQUIRED_FIELDS, partial)
    if error:
        return error

    error = validate_field_lengths(data, {"name": 150})
    if error:
        return error

    if "price" in data and data["price"] is not None:
        try:
            if float(data["price"]) < 0:
                return "price must be a non-negative number"
        except (TypeError, ValueError):
            return "price must be a number"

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


@services_bp.route("", methods=["GET"])
@roles_required(*VIEW_ROLES)
def list_services():
    query = Service.query.order_by(Service.id)

    search = request.args.get("search")
    if search:
        like = f"%{search}%"
        query = query.filter(db.or_(Service.name.ilike(like), Service.description.ilike(like)))

    # Pagination is opt-in: callers that don't pass `page` at all (e.g.
    # Sales.jsx's line-item picker, which needs the full list) keep getting
    # the plain array they've always gotten.
    if "page" not in request.args:
        return jsonify([serialize_service(s) for s in query.all()])

    page, per_page, error = _parse_pagination()
    if error:
        return error

    total = query.count()
    total_pages = max(1, (total + per_page - 1) // per_page)
    services = query.offset((page - 1) * per_page).limit(per_page).all()

    return jsonify(
        {
            "items": [serialize_service(s) for s in services],
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
        }
    )


@services_bp.route("/<int:service_id>", methods=["GET"])
@roles_required(*VIEW_ROLES)
def get_service(service_id):
    service = Service.query.get(service_id)
    if not service:
        return jsonify({"error": f"Service {service_id} not found"}), 404
    return jsonify(serialize_service(service))


def create_service_core(data, user_id, source=ActivitySource.manual):
    """Validate `data` the same way the REST route does and, if valid,
    create the service and log it. Returns (service, error) - exactly one
    is None. Shared by the REST route below and the chatbot's
    create_service tool (chatbot_tools.py).
    """
    error = validate_service_payload(data)
    if error:
        return None, error

    service = Service(
        name=data["name"],
        description=data.get("description"),
        price=data["price"],
    )

    db.session.add(service)
    db.session.commit()

    log_activity(
        user_id=user_id,
        action="service.created",
        details=f"Created service '{service.name}'",
        source=source,
    )

    return service, None


@services_bp.route("", methods=["POST"])
@roles_required(*MUTATE_ROLES)
def create_service():
    data = request.get_json(silent=True) or {}

    service, error = create_service_core(data, g.current_user["id"])
    if error:
        return jsonify({"error": error}), 400

    return jsonify(serialize_service(service)), 201


def update_service_core(service, data, user_id, source=ActivitySource.manual):
    """Validate `data` (partial) the same way the REST route does and, if
    valid, apply the changes to `service` and log it. Returns an error
    message, or None on success. Shared by the REST route below and the
    chatbot's edit_service tool (chatbot_tools.py).
    """
    error = validate_service_payload(data, partial=True)
    if error:
        return error

    for field in ("name", "description", "price"):
        if field in data:
            setattr(service, field, data[field])

    db.session.commit()

    log_activity(
        user_id=user_id,
        action="service.updated",
        details=f"Updated service '{service.name}'",
        source=source,
    )

    return None


@services_bp.route("/<int:service_id>", methods=["PUT"])
@roles_required(*MUTATE_ROLES)
def update_service(service_id):
    service = Service.query.get(service_id)
    if not service:
        return jsonify({"error": f"Service {service_id} not found"}), 404

    data = request.get_json(silent=True) or {}

    error = update_service_core(service, data, g.current_user["id"])
    if error:
        return jsonify({"error": error}), 400

    return jsonify(serialize_service(service))


def check_service_deletable(service):
    """Return an error message if `service` has dependent sale line items,
    or None if it's safe to delete. Sale line items are historical records
    of real sales - deleting the service out from under them would corrupt
    that history (and previously crashed outright: SQLAlchemy nulls
    sale_items.service_id on delete, which trips the
    ck_sale_item_product_or_service check constraint and surfaces as an
    unhandled 500 for any service that's ever been sold). Same reasoning
    products.py already applies to its own sale_items.
    """
    sale_item_count = SaleItem.query.filter_by(service_id=service.id).count()
    if sale_item_count:
        return (
            f"Cannot delete '{service.name}' - it still has {sale_item_count} sale line "
            f"item{'s' if sale_item_count != 1 else ''} on record. Services with sales "
            "history can't be deleted, to keep that history intact."
        )
    return None


def delete_service_core(service, user_id, source=ActivitySource.manual):
    """Delete `service` and log it. Caller must have already confirmed via
    check_service_deletable that it has no dependent sale line items.
    Shared by the REST route below and the chatbot's delete_service tool
    (chatbot_tools.py).
    """
    service_name = service.name

    db.session.delete(service)
    db.session.commit()

    log_activity(
        user_id=user_id,
        action="service.deleted",
        details=f"Deleted service '{service_name}'",
        source=source,
    )


@services_bp.route("/<int:service_id>", methods=["DELETE"])
@roles_required(*MUTATE_ROLES)
def delete_service(service_id):
    service = Service.query.get(service_id)
    if not service:
        return jsonify({"error": f"Service {service_id} not found"}), 404

    error = check_service_deletable(service)
    if error:
        return jsonify({"error": error}), 409

    delete_service_core(service, g.current_user["id"])

    return jsonify({"message": f"Service {service_id} deleted"})
