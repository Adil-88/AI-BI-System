"""One-off schema migration: allow business_settings.low_stock_alert_enabled
to be NULL. The low-stock-alert toggle feature has been removed (stock
alerts are now always shown, no way to turn them off) and the column is no
longer part of the BusinessSettings model, so nothing populates it on
insert anymore - left NOT NULL with no database-level default, a fresh
insert into this table would fail. The column itself is left in place
(not dropped) rather than deleting historical data outright; this only
loosens the constraint so it's safe to omit going forward. Safe to re-run.

Usage (from backend/):
    venv\\Scripts\\python.exe scripts\\migrate_low_stock_alert_nullable.py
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
                    "WHERE table_schema = DATABASE() AND table_name = 'business_settings' "
                    "AND column_name = 'low_stock_alert_enabled'"
                )
            ).scalar()
            if is_nullable is None:
                print("business_settings.low_stock_alert_enabled no longer exists, skipping.")
            elif is_nullable == "YES":
                print("business_settings.low_stock_alert_enabled is already nullable, skipping.")
            else:
                conn.execute(
                    text("ALTER TABLE business_settings MODIFY COLUMN low_stock_alert_enabled BOOLEAN NULL")
                )
                print("business_settings.low_stock_alert_enabled is now nullable.")


if __name__ == "__main__":
    main()
