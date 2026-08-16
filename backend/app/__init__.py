from flask import Flask
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy

from config import Config

db = SQLAlchemy()


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Restricted to the actual frontend origin rather than allowing any
    # origin - FRONTEND_URL already exists in config.py (added for the
    # daily summary email's "Log in to Pulse" link) and defaults to
    # http://localhost:5173, so local dev keeps working unchanged; a real
    # deploy sets FRONTEND_URL to its real domain with no code change.
    CORS(app, origins=[app.config["FRONTEND_URL"]])
    db.init_app(app)

    from app import models  # noqa: F401  registers models with SQLAlchemy metadata

    from app.routes.health import health_bp
    from app.routes.chatbot import chatbot_bp
    from app.routes.products import products_bp
    from app.routes.price_tiers import price_tiers_bp
    from app.routes.product_suppliers import product_suppliers_bp
    from app.routes.services import services_bp
    from app.routes.categories import categories_bp
    from app.routes.suppliers import suppliers_bp
    from app.routes.customers import customers_bp
    from app.routes.sales import sales_bp
    from app.routes.auth import auth_bp
    from app.routes.users import users_bp
    from app.routes.expenses import expenses_bp
    from app.routes.purchase_orders import purchase_orders_bp
    from app.routes.activity_log import activity_log_bp
    from app.routes.settings import settings_bp
    from app.routes.reports import reports_bp

    app.register_blueprint(health_bp, url_prefix="/api/health")
    app.register_blueprint(chatbot_bp, url_prefix="/api/chatbot")
    app.register_blueprint(products_bp, url_prefix="/api/products")
    app.register_blueprint(price_tiers_bp, url_prefix="/api")
    app.register_blueprint(product_suppliers_bp, url_prefix="/api")
    app.register_blueprint(services_bp, url_prefix="/api/services")
    app.register_blueprint(categories_bp, url_prefix="/api/categories")
    app.register_blueprint(suppliers_bp, url_prefix="/api/suppliers")
    app.register_blueprint(customers_bp, url_prefix="/api/customers")
    app.register_blueprint(sales_bp, url_prefix="/api/sales")
    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(users_bp, url_prefix="/api/users")
    app.register_blueprint(expenses_bp, url_prefix="/api/expenses")
    app.register_blueprint(purchase_orders_bp, url_prefix="/api/purchase-orders")
    app.register_blueprint(activity_log_bp, url_prefix="/api/activity-log")
    app.register_blueprint(settings_bp, url_prefix="/api/settings")
    app.register_blueprint(reports_bp, url_prefix="/api/reports")

    from app.services.scheduler import init_scheduler

    init_scheduler(app)

    return app
