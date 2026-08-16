import re

from flask import Blueprint, g, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from app import db
from app.models.activity_log import ActivitySource
from app.models.user import User, UserRole
from app.utils.activity_log import log_activity
from app.utils.auth import generate_token, roles_required, token_required
from app.utils.validation import validate_field_lengths

auth_bp = Blueprint("auth", __name__)

VALID_ROLES = tuple(r.value for r in UserRole)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def serialize_user(user):
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role.value,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


def register_user_core(data, actor_id, source=ActivitySource.manual):
    """Validate `data` the same way this route always has and, if valid,
    create the user and log it. Returns (user, error) - exactly one is
    None. Shared by the REST route below and the chatbot's create_user
    tool (chatbot_tools.py) - the chatbot tool auto-generates a password
    itself (app.utils.passwords) before calling this whenever the caller
    didn't specify one, rather than this function ever generating one on
    its own, so this shared function's own contract (password always
    required in `data`) never changes.
    """
    missing = [field for field in ("name", "email", "password", "role") if not data.get(field)]
    if missing:
        return None, f"Missing required field(s): {', '.join(missing)}"

    if not EMAIL_RE.match(data["email"]):
        return None, "email must be a valid email address"

    length_error = validate_field_lengths(data, {"name": 150, "email": 120})
    if length_error:
        return None, length_error

    if data["role"] not in VALID_ROLES:
        return None, f"role must be one of: {', '.join(VALID_ROLES)}"

    # business_owner stays a valid enum value at the DB level (the original
    # owner row already holds it) - it's rejected here, at the application
    # level, so no one can ever create a second one through this endpoint.
    if data["role"] == UserRole.business_owner.value:
        return None, "Cannot create additional business owner accounts"

    if len(data["password"]) < 8:
        return None, "password must be at least 8 characters"

    if User.query.filter_by(email=data["email"]).first():
        return None, f"A user with email {data['email']} already exists"

    user = User(
        name=data["name"],
        email=data["email"],
        password_hash=generate_password_hash(data["password"]),
        role=UserRole(data["role"]),
    )
    db.session.add(user)
    db.session.commit()

    log_activity(
        user_id=actor_id,
        action="user.registered",
        details=f"Created account '{user.name}' ({user.email}) with role '{user.role.value}'",
        source=source,
    )

    return user, None


@auth_bp.route("/register", methods=["POST"])
@roles_required("business_owner")
def register():
    data = request.get_json(silent=True) or {}

    user, error = register_user_core(data, g.current_user["id"])
    if error:
        return jsonify({"error": error}), 400

    return jsonify(serialize_user(user)), 201


@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}

    email = data.get("email")
    password = data.get("password")
    if not email or not password:
        return jsonify({"error": "email and password are required"}), 400

    user = User.query.filter_by(email=email).first()
    if not user or not check_password_hash(user.password_hash, password):
        return jsonify({"error": "Invalid email or password"}), 401

    # Checked only after the password is confirmed correct - this avoids
    # letting someone probe whether an arbitrary email is deactivated
    # without actually knowing its password.
    if not user.is_active:
        return jsonify({"error": "This account has been deactivated. Contact your business owner for access."}), 401

    token = generate_token(user)
    return jsonify({"token": token, "user": serialize_user(user)})


@auth_bp.route("/me", methods=["GET"])
@token_required
def me():
    """Demonstrates token_required: returns the identity encoded in the caller's JWT."""
    user = User.query.get(g.current_user["id"])
    if not user:
        return jsonify({"error": "User no longer exists"}), 404
    return jsonify(serialize_user(user))


@auth_bp.route("/me", methods=["PUT"])
@token_required
def update_me():
    """Lets the logged-in user update their own name, email, and/or password."""
    user = User.query.get(g.current_user["id"])
    if not user:
        return jsonify({"error": "User no longer exists"}), 404

    data = request.get_json(silent=True) or {}

    length_error = validate_field_lengths(data, {"name": 150, "email": 120})
    if length_error:
        return jsonify({"error": length_error}), 400

    if "email" in data and data["email"]:
        if not EMAIL_RE.match(data["email"]):
            return jsonify({"error": "email must be a valid email address"}), 400
        existing = User.query.filter_by(email=data["email"]).first()
        if existing and existing.id != user.id:
            return jsonify({"error": f"A user with email {data['email']} already exists"}), 409
        user.email = data["email"]

    if "name" in data and data["name"]:
        user.name = data["name"]

    if data.get("password"):
        if len(data["password"]) < 8:
            return jsonify({"error": "password must be at least 8 characters"}), 400
        user.password_hash = generate_password_hash(data["password"])

    db.session.commit()

    log_activity(
        user_id=user.id,
        action="user.updated_profile",
        details=f"Updated profile for '{user.name}'",
    )

    return jsonify(serialize_user(user))
