from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import current_app, g, jsonify, request

TOKEN_EXP_HOURS = 24


def generate_token(user):
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "role": user.role.value,
        "tv": user.token_version,
        "iat": now,
        "exp": now + timedelta(hours=TOKEN_EXP_HOURS),
    }
    return jwt.encode(payload, current_app.config["SECRET_KEY"], algorithm="HS256")


def decode_token(token):
    return jwt.decode(token, current_app.config["SECRET_KEY"], algorithms=["HS256"])


def _extract_token():
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None
    return auth_header[len("Bearer "):].strip()


def token_required(f):
    """Require a valid JWT on the request; exposes the caller as g.current_user.

    Also checks the token's "tv" (token_version) claim against the user's
    current token_version in the database. A mismatch means the account
    changed (role update, password change, ...) since this token was
    issued, so it's rejected outright rather than allowed to keep running
    with whatever privileges it was issued with - see generate_token and
    the token_version bump sites in routes/users.py and routes/auth.py.
    """

    @wraps(f)
    def wrapper(*args, **kwargs):
        # Imported here (not at module level) to avoid a circular import:
        # app.models.user -> app (db) -> app.utils.auth, if this module were
        # ever imported before `app` finishes initializing db.
        from app.models.user import User

        token = _extract_token()
        if not token:
            return jsonify({"error": "Missing or invalid Authorization header"}), 401

        try:
            payload = decode_token(token)
        except jwt.ExpiredSignatureError:
            return jsonify({"error": "Token has expired"}), 401
        except jwt.InvalidTokenError:
            return jsonify({"error": "Invalid token"}), 401

        user = User.query.get(int(payload["sub"]))
        if not user:
            return jsonify({"error": "User no longer exists"}), 401
        if user.token_version != payload.get("tv"):
            return jsonify({"error": "Token has been invalidated - please log in again"}), 401

        g.current_user = {"id": user.id, "role": payload.get("role")}
        return f(*args, **kwargs)

    return wrapper


def roles_required(*roles):
    """Require a valid JWT AND that its role is one of the given roles."""

    def decorator(f):
        @token_required
        @wraps(f)
        def wrapper(*args, **kwargs):
            if g.current_user["role"] not in roles:
                return jsonify({"error": "Insufficient permissions for this action"}), 403
            return f(*args, **kwargs)

        return wrapper

    return decorator
