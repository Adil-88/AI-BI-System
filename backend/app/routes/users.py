from flask import Blueprint, g, jsonify, request
from werkzeug.security import generate_password_hash

from app import db
from app.models.activity_log import ActivitySource
from app.models.user import User, UserRole
from app.routes.auth import EMAIL_RE, serialize_user
from app.utils.activity_log import log_activity
from app.utils.auth import roles_required
from app.utils.passwords import generate_temporary_password
from app.utils.validation import validate_field_lengths

users_bp = Blueprint("users", __name__)

DEFAULT_PER_PAGE = 25
MAX_PER_PAGE = 100

# business_owner is deliberately excluded - the same restriction applied to
# POST /api/auth/register, so an owner's role can never be reassigned to a
# non-owner (or a second owner created) through this endpoint either.
ASSIGNABLE_ROLES = tuple(r.value for r in UserRole if r != UserRole.business_owner)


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


@users_bp.route("", methods=["GET"])
@roles_required("business_owner")
def list_users():
    query = User.query.order_by(User.id)

    # Pagination is opt-in: callers that don't pass `page` at all (e.g.
    # ActivityLog.jsx's user-filter dropdown, which needs the full list)
    # keep getting the plain array they've always gotten.
    if "page" not in request.args:
        return jsonify([serialize_user(u) for u in query.all()])

    page, per_page, error = _parse_pagination()
    if error:
        return error

    total = query.count()
    total_pages = max(1, (total + per_page - 1) // per_page)
    users = query.offset((page - 1) * per_page).limit(per_page).all()

    return jsonify(
        {
            "items": [serialize_user(u) for u in users],
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
        }
    )


@users_bp.route("/<int:user_id>", methods=["PUT"])
@roles_required("business_owner")
def update_user(user_id):
    user = User.query.get(user_id)
    if not user:
        return jsonify({"error": f"User {user_id} not found"}), 404

    # This endpoint is for the owner managing other employees' accounts -
    # not a backdoor around the frontend's "no edit button on your own row"
    # rule. Self-service profile changes stay on PUT /api/auth/me.
    if user.role == UserRole.business_owner:
        return jsonify({"error": "The business owner account cannot be edited here"}), 400

    data = request.get_json(silent=True) or {}

    length_error = validate_field_lengths(data, {"name": 150, "email": 120})
    if length_error:
        return jsonify({"error": length_error}), 400

    security_relevant_change = False

    if "email" in data and data["email"]:
        if not EMAIL_RE.match(data["email"]):
            return jsonify({"error": "email must be a valid email address"}), 400
        existing = User.query.filter_by(email=data["email"]).first()
        if existing and existing.id != user.id:
            return jsonify({"error": f"A user with email {data['email']} already exists"}), 409
        if data["email"] != user.email:
            security_relevant_change = True
        user.email = data["email"]

    if "name" in data and data["name"]:
        user.name = data["name"]

    if "role" in data and data["role"]:
        if data["role"] == UserRole.business_owner.value:
            return jsonify({"error": "Cannot assign the business owner role"}), 400
        if data["role"] not in ASSIGNABLE_ROLES:
            return jsonify({"error": f"role must be one of: {', '.join(ASSIGNABLE_ROLES)}"}), 400
        if data["role"] != user.role.value:
            security_relevant_change = True
        user.role = UserRole(data["role"])

    # Invalidate any tokens already issued to this user so a role/email
    # change takes effect immediately instead of waiting out the old
    # token's remaining lifetime (up to TOKEN_EXP_HOURS) - see F8.
    if security_relevant_change:
        user.token_version += 1

    db.session.commit()

    log_activity(
        user_id=g.current_user["id"],
        action="user.updated_by_owner",
        details=f"Updated user '{user.name}' (id {user.id})",
    )

    return jsonify(serialize_user(user))


def update_user_role_core(user, new_role, actor_id, source=ActivitySource.manual):
    """Change `user`'s role and log it - a narrower, additive sibling of
    update_user's own inline role-change branch above (that route stays
    untouched; this exists so the chatbot's edit_user tool
    (chatbot_tools.py) doesn't reimplement the same bump-token-and-log
    logic separately). Caller must have already validated new_role is a
    real ASSIGNABLE_ROLES value and that `user` isn't the business owner -
    this is a no-op (no commit, no log entry) if new_role already matches.
    """
    if new_role == user.role.value:
        return
    user.role = UserRole(new_role)
    # Same reasoning as update_user's own security_relevant_change bump -
    # a role change takes effect immediately rather than waiting out the
    # old token's remaining lifetime.
    user.token_version += 1
    db.session.commit()

    log_activity(
        user_id=actor_id,
        action="user.updated_by_owner",
        details=f"Updated user '{user.name}' (id {user.id})",
        source=source,
    )


def reset_password_core(user, actor_id, source=ActivitySource.manual):
    """Generate a new temporary password for `user`, set it, and log it.
    Returns the plaintext temporary password - the ONLY place it's ever
    available; never stored or logged anywhere beyond this return value
    (only its hash is persisted). Shared by the REST route below and the
    chatbot's create_user/edit_user tools (chatbot_tools.py).
    """
    temporary_password = generate_temporary_password()
    user.password_hash = generate_password_hash(temporary_password)
    # Same as any other security-relevant change (see update_user) - forces
    # out any session still using a token issued under the old password.
    user.token_version += 1
    db.session.commit()

    log_activity(
        user_id=actor_id,
        action="user.password_reset_by_owner",
        details=f"Reset password for user '{user.name}' (id {user.id})",
        source=source,
    )

    return temporary_password


@users_bp.route("/<int:user_id>/reset-password", methods=["PUT"])
@roles_required("business_owner")
def reset_password(user_id):
    """Owner-only stand-in for self-service "forgot password" (there's no
    email-sending infrastructure to build that on). Generates a random
    temporary password, returned once in this response for the owner to
    relay to the employee directly - it's never stored or logged in plain
    text, only its hash is persisted.
    """
    user = User.query.get(user_id)
    if not user:
        return jsonify({"error": f"User {user_id} not found"}), 404

    # Same single-owner protection as update_user/deactivate_user - the
    # account that can't be edited or locked out here can't have its
    # password reset out from under it either.
    if user.role == UserRole.business_owner:
        return jsonify({"error": "The business owner account cannot be reset here"}), 400

    temporary_password = reset_password_core(user, g.current_user["id"])

    return jsonify({**serialize_user(user), "temporary_password": temporary_password})


def deactivate_user_core(user, actor_id, source=ActivitySource.manual):
    """Deactivate `user` and log it. Caller must have already confirmed
    `user` isn't the business owner and isn't already inactive. Shared by
    the REST route below and the chatbot's edit_user tool
    (chatbot_tools.py).
    """
    user.is_active = False
    # Also invalidate any token this user is currently holding - without
    # this, a deactivated user stays fully logged in (with a working,
    # unexpired token) until it naturally expires, up to TOKEN_EXP_HOURS
    # later. Reuses the same revocation check token_required already runs
    # on every request.
    user.token_version += 1
    db.session.commit()

    log_activity(
        user_id=actor_id,
        action="user.deactivated",
        details=f"Deactivated user '{user.name}' (id {user.id})",
        source=source,
    )


@users_bp.route("/<int:user_id>/deactivate", methods=["PUT"])
@roles_required("business_owner")
def deactivate_user(user_id):
    user = User.query.get(user_id)
    if not user:
        return jsonify({"error": f"User {user_id} not found"}), 404

    # Same single-owner protection as update_user - the account that can
    # never be edited/reassigned here can't be locked out of the app either.
    if user.role == UserRole.business_owner:
        return jsonify({"error": "The business owner account cannot be deactivated"}), 400

    if not user.is_active:
        return jsonify({"error": f"User {user_id} is already deactivated"}), 400

    deactivate_user_core(user, g.current_user["id"])

    return jsonify(serialize_user(user))


def reactivate_user_core(user, actor_id, source=ActivitySource.manual):
    """Reactivate `user` and log it. Caller must have already confirmed
    `user` isn't already active. Shared by the REST route below and the
    chatbot's edit_user tool (chatbot_tools.py).
    """
    user.is_active = True
    db.session.commit()

    log_activity(
        user_id=actor_id,
        action="user.reactivated",
        details=f"Reactivated user '{user.name}' (id {user.id})",
        source=source,
    )


@users_bp.route("/<int:user_id>/reactivate", methods=["PUT"])
@roles_required("business_owner")
def reactivate_user(user_id):
    user = User.query.get(user_id)
    if not user:
        return jsonify({"error": f"User {user_id} not found"}), 404

    if user.is_active:
        return jsonify({"error": f"User {user_id} is already active"}), 400

    reactivate_user_core(user, g.current_user["id"])

    return jsonify(serialize_user(user))
