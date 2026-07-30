from flask import Flask
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy

from config import Config

db = SQLAlchemy()


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    CORS(app)
    db.init_app(app)

    from app.routes.health import health_bp
    from app.routes.chatbot import chatbot_bp

    app.register_blueprint(health_bp, url_prefix="/api/health")
    app.register_blueprint(chatbot_bp, url_prefix="/api/chatbot")

    return app
