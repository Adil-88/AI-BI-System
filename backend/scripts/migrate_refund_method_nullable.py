"""One-off schema migration: allow sale_item_returns.refund_method to be
NULL, for a return against an unpaid sale (nothing was paid, so there's
nothing to refund). Safe to re-run.

Usage (from backend/):
    venv\\Scripts\\python.exe scripts\\migrate_refund_method_nullable.py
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
            is_nullable = conn.execute(
                text(
                    "SELECT IS_NULLABLE FROM information_schema.columns "
                    "WHERE table_schema = DATABASE() AND table_name = 'sale_item_returns' "
                    "AND column_name = 'refund_method'"
                )
            ).scalar()
            if is_nullable == "YES":
                print("sale_item_returns.refund_method is already nullable, skipping.")
            else:
                conn.execute(
                    text(
                        "ALTER TABLE sale_item_returns "
                        "MODIFY COLUMN refund_method ENUM('cash','card','cheque','bank_transfer') NULL"
                    )
                )
                print("sale_item_returns.refund_method is now nullable.")


if __name__ == "__main__":
    main()
