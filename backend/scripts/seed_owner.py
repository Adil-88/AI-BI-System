"""One-off seed script: creates the initial business_owner account on a
fresh, empty database.

Why this script exists: /auth/register (see app/routes/auth.py) requires
an existing business_owner session to call it, and register_user_core
explicitly refuses to create a second business_owner even for someone who
is already logged in. On a brand-new database there is no user at all, so
nothing can log in to call /register in the first place - this script is
the only way to break that chicken-and-egg problem and get a first login.

Run this once, after init_db.py and the migrate_*.py scripts, on a fresh
database only. It refuses to run if a business_owner already exists.

Usage (from backend/):
    venv\\Scripts\\python.exe scripts\\seed_owner.py

Required environment variables (see .env.example):
    SEED_OWNER_EMAIL
    SEED_OWNER_PASSWORD
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402

from app import create_app, db  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402
from app.routes.auth import EMAIL_RE  # noqa: E402

SEED_OWNER_NAME = os.environ.get("SEED_OWNER_NAME", "Business Owner")


def main():
    email = os.environ.get("SEED_OWNER_EMAIL")
    password = os.environ.get("SEED_OWNER_PASSWORD")

    missing = [name for name, value in (("SEED_OWNER_EMAIL", email), ("SEED_OWNER_PASSWORD", password)) if not value]
    if missing:
        raise RuntimeError(
            f"Missing required environment variable(s): {', '.join(missing)}. "
            "Set these in your .env file before running this script - there is no "
            "default, so a missing one fails here instead of silently using a weak "
            "built-in email/password."
        )

    if not EMAIL_RE.match(email):
        raise RuntimeError("SEED_OWNER_EMAIL must be a valid email address")

    if len(password) < 8:
        raise RuntimeError("SEED_OWNER_PASSWORD must be at least 8 characters")

    app = create_app()
    with app.app_context():
        existing_owner = User.query.filter_by(role=UserRole.business_owner).first()
        if existing_owner:
            print(
                f"A business_owner account already exists ({existing_owner.email}) - "
                "skipping, not creating a duplicate."
            )
            return

        existing_email = User.query.filter_by(email=email).first()
        if existing_email:
            raise RuntimeError(f"A user with email {email} already exists (role: {existing_email.role.value})")

        user = User(
            name=SEED_OWNER_NAME,
            email=email,
            password_hash=generate_password_hash(password),
            role=UserRole.business_owner,
        )
        db.session.add(user)
        db.session.commit()

        print(f"Created business_owner account: {email}")


if __name__ == "__main__":
    main()
