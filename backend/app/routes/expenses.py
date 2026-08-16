from datetime import datetime, timedelta

from flask import Blueprint, g, jsonify, request

from app import db
from app.models.activity_log import ActivitySource
from app.models.business_settings import BusinessSettings
from app.models.expense import Expense
from app.utils.activity_log import log_activity
from app.utils.auth import roles_required
from app.utils.validation import validate_field_lengths, validate_required_not_blanked

expenses_bp = Blueprint("expenses", __name__)

REQUIRED_FIELDS = ("description", "category", "amount", "expense_date")

DEFAULT_PER_PAGE = 25
MAX_PER_PAGE = 100

# Raw expense data (itemized rows: descriptions, per-entry amounts) is
# restricted to business_owner/financial_analyst for both viewing and
# mutating - sales_manager/inventory_manager have no business need to see
# individual expense line items. Reports.jsx's aggregate needs (totals,
# category breakdowns, available to every role) are served separately by
# GET /api/reports/expense-summary (routes/reports.py), which returns no
# itemized data, so it doesn't need this same restriction.
VIEW_ROLES = ("business_owner", "financial_analyst")
MUTATE_ROLES = ("business_owner", "financial_analyst")


def serialize_expense(expense):
    return {
        "id": expense.id,
        "description": expense.description,
        "category": expense.category,
        "amount": float(expense.amount),
        "expense_date": expense.expense_date.isoformat() if expense.expense_date else None,
        "user_id": expense.user_id,
        "user_name": expense.user.name if expense.user else None,
    }


def _parse_expense_date(value):
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        pass
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return None


def validate_expense_payload(data, partial=False):
    """Return an error message string, or None if the payload is valid."""
    error = validate_required_not_blanked(data, REQUIRED_FIELDS, partial)
    if error:
        return error

    error = validate_field_lengths(data, {"description": 255, "category": 100})
    if error:
        return error

    if "amount" in data and data["amount"] is not None:
        try:
            if float(data["amount"]) <= 0:
                return "amount must be a positive number"
        except (TypeError, ValueError):
            return "amount must be a number"

    if "expense_date" in data and data["expense_date"] is not None:
        if _parse_expense_date(data["expense_date"]) is None:
            return "expense_date must be a valid date (YYYY-MM-DD) or datetime (ISO format)"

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


@expenses_bp.route("", methods=["GET"])
@roles_required(*VIEW_ROLES)
def list_expenses():
    # Newest first - matches the ordering Expenses.jsx has always displayed
    # (previously applied as a client-side sort on top of the id-ordered
    # list; now applied server-side since results are paginated).
    query = Expense.query.order_by(Expense.expense_date.desc(), Expense.id.desc())

    category = request.args.get("category")
    if category:
        query = query.filter(Expense.category.ilike(f"%{category}%"))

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

    search = request.args.get("search")
    if search:
        like = f"%{search}%"
        query = query.filter(db.or_(Expense.description.ilike(like), Expense.category.ilike(like)))

    # Pagination is opt-in: callers that don't pass `page` at all keep
    # getting the plain array they've always gotten. (Reports.jsx no longer
    # calls this endpoint at all - see GET /api/reports/expense-summary.)
    if "page" not in request.args:
        return jsonify([serialize_expense(e) for e in query.all()])

    page, per_page, error = _parse_pagination()
    if error:
        return error

    total = query.count()
    total_pages = max(1, (total + per_page - 1) // per_page)
    expenses = query.offset((page - 1) * per_page).limit(per_page).all()

    return jsonify(
        {
            "items": [serialize_expense(e) for e in expenses],
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
        }
    )


@expenses_bp.route("/<int:expense_id>", methods=["GET"])
@roles_required(*VIEW_ROLES)
def get_expense(expense_id):
    expense = Expense.query.get(expense_id)
    if not expense:
        return jsonify({"error": f"Expense {expense_id} not found"}), 404
    return jsonify(serialize_expense(expense))


def create_expense_core(data, user_id, source=ActivitySource.manual):
    """Validate `data` the same way the REST route does and, if valid,
    create the expense and log it. Returns (expense, error) - exactly one
    is None. Shared by the REST route below and the chatbot's add_expense
    tool (chatbot_tools.py), so there's one place that defines what a
    valid expense payload is and what creating one actually does.
    """
    error = validate_expense_payload(data)
    if error:
        return None, error

    expense = Expense(
        description=data["description"],
        category=data["category"],
        amount=data["amount"],
        expense_date=_parse_expense_date(data["expense_date"]),
        user_id=user_id,
    )

    db.session.add(expense)
    db.session.commit()

    # Matches sales.py's invoice/log formatting: business's configured
    # currency_symbol (default "RM"), never a hardcoded "$".
    settings = BusinessSettings.query.first()
    currency = (settings.currency_symbol if settings else None) or "RM"
    log_activity(
        user_id=user_id,
        action="expense.created",
        details=f"Created expense '{expense.description}' for {currency} {float(expense.amount):.2f}",
        source=source,
    )

    return expense, None


@expenses_bp.route("", methods=["POST"])
@roles_required(*MUTATE_ROLES)
def create_expense():
    data = request.get_json(silent=True) or {}

    expense, error = create_expense_core(data, g.current_user["id"])
    if error:
        return jsonify({"error": error}), 400

    return jsonify(serialize_expense(expense)), 201


@expenses_bp.route("/<int:expense_id>", methods=["PUT"])
@roles_required(*MUTATE_ROLES)
def update_expense(expense_id):
    expense = Expense.query.get(expense_id)
    if not expense:
        return jsonify({"error": f"Expense {expense_id} not found"}), 404

    data = request.get_json(silent=True) or {}

    error = validate_expense_payload(data, partial=True)
    if error:
        return jsonify({"error": error}), 400

    # user_id intentionally not updatable here - it's set once at creation
    # from the authenticated caller and stays immutable, the same rule
    # Expenses.jsx's own edit form already follows client-side.
    for field in ("description", "category", "amount"):
        if field in data:
            setattr(expense, field, data[field])

    if "expense_date" in data:
        expense.expense_date = _parse_expense_date(data["expense_date"])

    db.session.commit()

    log_activity(
        user_id=g.current_user["id"],
        action="expense.updated",
        details=f"Updated expense '{expense.description}'",
    )

    return jsonify(serialize_expense(expense))


@expenses_bp.route("/<int:expense_id>", methods=["DELETE"])
@roles_required(*MUTATE_ROLES)
def delete_expense(expense_id):
    expense = Expense.query.get(expense_id)
    if not expense:
        return jsonify({"error": f"Expense {expense_id} not found"}), 404

    description = expense.description

    db.session.delete(expense)
    db.session.commit()

    log_activity(
        user_id=g.current_user["id"],
        action="expense.deleted",
        details=f"Deleted expense '{description}'",
    )

    return jsonify({"message": f"Expense {expense_id} deleted"})
