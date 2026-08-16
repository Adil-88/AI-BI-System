from flask import Blueprint, g, jsonify, request

from app import db
from app.models.business_settings import BusinessSettings
from app.utils.activity_log import log_activity
from app.utils.auth import roles_required
from app.utils.validation import validate_field_lengths

settings_bp = Blueprint("settings", __name__)

# Viewing business settings (e.g. currency_symbol) is open to all
# authenticated roles - pages across the app format currency regardless of
# who's logged in. Updating stays business_owner only.
VIEW_ROLES = ("business_owner", "sales_manager", "inventory_manager", "financial_analyst")

# Used both to apply the update and to name which fields actually changed
# in the activity-log entry below.
SETTINGS_FIELDS = ("business_name", "address", "contact_email", "contact_phone", "currency_symbol")


def serialize_business_settings(settings):
    return {
        "id": settings.id,
        "business_name": settings.business_name,
        "address": settings.address,
        "contact_email": settings.contact_email,
        "contact_phone": settings.contact_phone,
        "currency_symbol": settings.currency_symbol,
    }


def get_or_create_business_settings():
    """Business settings are a single global row - auto-create it with
    defaults (RM) on first access so callers never have to special-case a
    missing row."""
    settings = BusinessSettings.query.first()
    if not settings:
        settings = BusinessSettings(currency_symbol="RM")
        db.session.add(settings)
        db.session.commit()
    return settings


@settings_bp.route("/business", methods=["GET"])
@roles_required(*VIEW_ROLES)
def get_business_settings():
    settings = get_or_create_business_settings()
    return jsonify(serialize_business_settings(settings))


@settings_bp.route("/business", methods=["PUT"])
@roles_required("business_owner")
def update_business_settings():
    settings = get_or_create_business_settings()
    data = request.get_json(silent=True) or {}

    length_error = validate_field_lengths(
        data,
        {"business_name": 150, "contact_email": 120, "contact_phone": 50, "currency_symbol": 10},
    )
    if length_error:
        return jsonify({"error": length_error}), 400

    changed_fields = [field for field in SETTINGS_FIELDS if field in data]
    for field in changed_fields:
        setattr(settings, field, data[field])

    db.session.commit()

    log_activity(
        user_id=g.current_user["id"],
        action="settings.updated",
        details=(
            f"Updated business settings ({', '.join(changed_fields)})"
            if changed_fields
            else "Updated business settings"
        ),
    )

    return jsonify(serialize_business_settings(settings))
