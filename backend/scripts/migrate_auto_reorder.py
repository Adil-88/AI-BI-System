"""One-off schema migration for the low-stock auto-reorder feature:
adds purchase_orders.is_auto_generated and extends activity_log.source
with a 'system' value. Safe to re-run - each step checks before applying.

Usage (from backend/):
    venv\\Scripts\\python.exe scripts\\migrate_auto_reorder.py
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
                    "WHERE table_schema = DATABASE() AND table_name = 'purchase_orders' "
                    "AND column_name = 'is_auto_generated'"
                )
            ).scalar()
            if existing:
                print("purchase_orders.is_auto_generated already exists, skipping.")
            else:
                conn.execute(
                    text(
                        "ALTER TABLE purchase_orders "
                        "ADD COLUMN is_auto_generated BOOLEAN NOT NULL DEFAULT FALSE"
                    )
                )
                print("Added purchase_orders.is_auto_generated.")

            current_enum = conn.execute(
                text(
                    "SELECT COLUMN_TYPE FROM information_schema.columns "
                    "WHERE table_schema = DATABASE() AND table_name = 'activity_log' "
                    "AND column_name = 'source'"
                )
            ).scalar()
            if current_enum and "'system'" in current_enum:
                print("activity_log.source already includes 'system', skipping.")
            else:
                conn.execute(
                    text(
                        "ALTER TABLE activity_log "
                        "MODIFY COLUMN source ENUM('manual','ai','system') NOT NULL"
                    )
                )
                print("activity_log.source now includes 'system'.")

        print(f"Tables present: {sorted(db.metadata.tables.keys())}")


if __name__ == "__main__":
    main()
