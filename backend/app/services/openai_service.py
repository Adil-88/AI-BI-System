from flask import current_app
from openai import OpenAI


def get_client():
    return OpenAI(api_key=current_app.config["OPENAI_API_KEY"])


def chat_completion(messages, model="gpt-4o-mini"):
    client = get_client()
    response = client.chat.completions.create(model=model, messages=messages)
    return response.choices[0].message.content
