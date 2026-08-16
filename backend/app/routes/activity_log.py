from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request

from app import db
from app.models.activity_log import ActivityLog, ActivitySource
from app.utils.auth import roles_required

activity_log_bp = Blueprint("activity_log", __name__)

DEFAULT_PER_PAGE = 25
MAX_PER_PAGE = 100
VALID_SOURCES = tuple(s.value for s in ActivitySource)


def _parse_boundary(value):
    """Parse a date_from/date_to boundary.

    Accepts either a bare date ("2026-08-05", naive, treated as UTC
    midnight - kept for backward compatibility) or a full ISO-8601
    timestamp with an offset/'Z' (what the frontend now sends, having
    already converted the viewer's local day boundary to the correct UTC
    instant). Always returns a naive UTC datetime, matching how
    ActivityLog.timestamp is stored. Returns None if `value` isn't valid
    ISO-8601 in either form.
    """
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def serialize_activity_log_entry(entry):
    return {
        "id": entry.id,
        "user_id": entry.user_id,
        "user_name": entry.user.name if entry.user else None,
        "action": entry.action,
        "details": entry.details,
        "source": entry.source.value,
        "timestamp": entry.timestamp.isoformat() if entry.timestamp else None,
    }


@activity_log_bp.route("", methods=["GET"])
@roles_required("business_owner")
def list_activity_log():
    try:
        page = int(request.args.get("page", 1))
    except (TypeError, ValueError):
        return jsonify({"error": "page must be an integer"}), 400
    if page < 1:
        return jsonify({"error": "page must be >= 1"}), 400

    try:
        per_page = int(request.args.get("per_page", DEFAULT_PER_PAGE))
    except (TypeError, ValueError):
        return jsonify({"error": "per_page must be an integer"}), 400
    if per_page < 1:
        return jsonify({"error": "per_page must be >= 1"}), 400
    per_page = min(per_page, MAX_PER_PAGE)

    query = ActivityLog.query

    user_id = request.args.get("user_id")
    if user_id:
        try:
            query = query.filter(ActivityLog.user_id == int(user_id))
        except ValueError:
            return jsonify({"error": "user_id must be an integer"}), 400

    source = request.args.get("source")
    if source:
        if source not in VALID_SOURCES:
            return jsonify({"error": f"source must be one of: {', '.join(VALID_SOURCES)}"}), 400
        query = query.filter(ActivityLog.source == ActivitySource(source))

    date_from = request.args.get("date_from")
    if date_from:
        parsed_from = _parse_boundary(date_from)
        if parsed_from is None:
            return jsonify({"error": "date_from must be a valid date (YYYY-MM-DD) or ISO-8601 timestamp"}), 400
        query = query.filter(ActivityLog.timestamp >= parsed_from)

    date_to = request.args.get("date_to")
    if date_to:
        parsed_to = _parse_boundary(date_to)
        if parsed_to is None:
            return jsonify({"error": "date_to must be a valid date (YYYY-MM-DD) or ISO-8601 timestamp"}), 400
        if len(date_to) <= 10:
            # Bare date, no time component - inclusive of the entire UTC
            # day rather than just its midnight instant.
            query = query.filter(ActivityLog.timestamp < parsed_to + timedelta(days=1))
        else:
            # Full timestamp - the caller already computed the exact
            # boundary instant (e.g. the viewer's local end-of-day,
            # converted to UTC), so use it as-is.
            query = query.filter(ActivityLog.timestamp <= parsed_to)

    # Not in the original param list, but required by the frontend making
    # search server-side (client-side search would miss results outside the
    # current page once results are paginated).
    search = request.args.get("search")
    if search:
        like = f"%{search}%"
        query = query.filter(db.or_(ActivityLog.action.ilike(like), ActivityLog.details.ilike(like)))

    total = query.count()
    total_pages = max(1, (total + per_page - 1) // per_page)

    entries = (
        query.order_by(ActivityLog.timestamp.desc(), ActivityLog.id.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )

    return jsonify(
        {
            "items": [serialize_activity_log_entry(e) for e in entries],
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
        }
    )
