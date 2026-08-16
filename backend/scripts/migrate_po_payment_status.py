"""One-off schema migration for purchase order payment tracking: adds
purchase_orders.payment_status, payment_method, and payment_reference.
Safe to re-run - each step checks before applying.

Usage (from backend/):
    venv\\Scripts\\python.exe scripts\\migrate_po_payment_status.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text  # noqa: E402

from app import create_app, db  # noqa: E402


def _column_exists(conn, table, column):
    return conn.execute(
        text(
            "SELECT COUNT(*) FROM information_schema.columns "
            "WHERE table_schema = DATABASE() AND table_name = :table AND column_name = :column"
        ),
        {"table": table, "column": column},
    ).scalar()


def main():
    app = create_app()
    with app.app_context():
        with db.engine.begin() as conn:
            if _column_exists(conn, "purchase_orders", "payment_status"):
                print("purchase_orders.payment_status already exists, skipping.")
            else:
                conn.execute(
                    text(
                        "ALTER TABLE purchase_orders "
                        "ADD COLUMN payment_status ENUM('paid','unpaid') NOT NULL DEFAULT 'unpaid'"
                    )
                )
                print("Added purchase_orders.payment_status.")

            if _column_exists(conn, "purchase_orders", "payment_method"):
                print("purchase_orders.payment_method already exists, skipping.")
            else:
                conn.execute(
                    text(
                        "ALTER TABLE purchase_orders "
                        "ADD COLUMN payment_method ENUM('cash','card','cheque','bank_transfer') NULL"
                    )
                )
                print("Added purchase_orders.payment_method.")

            if _column_exists(conn, "purchase_orders", "payment_reference"):
                print("purchase_orders.payment_reference already exists, skipping.")
            else:
                conn.execute(
                    text("ALTER TABLE purchase_orders ADD COLUMN payment_reference VARCHAR(100) NULL")
                )
                print("Added purchase_orders.payment_reference.")

        print(f"Tables present: {sorted(db.metadata.tables.keys())}")


if __name__ == "__main__":
    main()
