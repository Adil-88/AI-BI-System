"""Create all tables defined by the SQLAlchemy models in the configured MySQL database.

Usage (from backend/):
    venv\\Scripts\\python.exe scripts\\init_db.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app, db  # noqa: E402


def main():
    app = create_app()
    with app.app_context():
        db.create_all()
        print(f"Tables created: {sorted(db.metadata.tables.keys())}")


if __name__ == "__main__":
    main()
