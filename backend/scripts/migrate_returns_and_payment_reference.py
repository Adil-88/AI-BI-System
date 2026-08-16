"""One-off schema migration for the product-returns + payment-reference
features: adds sales.payment_reference and creates the sale_item_returns
table. Safe to re-run - each step checks before applying.

Usage (from backend/):
    venv\\Scripts\\python.exe scripts\\migrate_returns_and_payment_reference.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text  # noqa: E402

from app import create_app, db  # noqa: E402


def main():
    app = create_app()
    with app.app_context():
        with db.engine.begin() as conn:
            existing = conn.execute(
                text(
                    "SELECT COUNT(*) FROM information_schema.columns "
                    "WHERE table_schema = DATABASE() AND table_name = 'sales' "
                    "AND column_name = 'payment_reference'"
                )
            ).scalar()
            if existing:
                print("sales.payment_reference already exists, skipping.")
            else:
                conn.execute(text("ALTER TABLE sales ADD COLUMN payment_reference VARCHAR(100) NULL"))
                print("Added sales.payment_reference.")

        # Creates sale_item_returns (and any other model-declared table
        # that's missing) - a no-op for tables that already exist.
        db.create_all()
        print(f"Tables present: {sorted(db.metadata.tables.keys())}")


if __name__ == "__main__":
    main()
