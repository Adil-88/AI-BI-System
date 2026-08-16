import secrets

# Excludes visually-confusable characters (0/O, 1/l/I) since a generated
# temporary password is read off-screen and relayed manually (by an owner,
# or now the AI, to the employee) rather than typed and remembered by
# whoever generated it.
_TEMP_PASSWORD_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
_TEMP_PASSWORD_LENGTH = 12


def generate_temporary_password():
    """A random 12-character temporary password. Shared by the REST
    password-reset route (routes/users.py) and the chatbot's user
    create/edit tools (services/chatbot_tools.py) - one implementation,
    not two that could drift apart.
    """
    return "".join(secrets.choice(_TEMP_PASSWORD_ALPHABET) for _ in range(_TEMP_PASSWORD_LENGTH))
