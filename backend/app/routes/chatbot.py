from flask import Blueprint, jsonify, request

from app.services.openai_service import chat_completion

chatbot_bp = Blueprint("chatbot", __name__)


@chatbot_bp.route("/message", methods=["POST"])
def send_message():
    data = request.get_json(silent=True) or {}
    user_message = data.get("message", "").strip()

    if not user_message:
        return jsonify({"error": "message is required"}), 400

    reply = chat_completion(
        messages=[
            {"role": "system", "content": "You are a business intelligence assistant for an office supply SME."},
            {"role": "user", "content": user_message},
        ]
    )
    return jsonify({"reply": reply})
