import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # No fallback value on purpose - a guessable default like "dev" would
    # let anyone forge a valid auth token (see app/utils/auth.py's
    # generate_token/decode_token, which sign every JWT with this key).
    # Failing loudly at startup if it's unset is safer than silently
    # running with a weak key.
    SECRET_KEY = os.environ.get("SECRET_KEY")
    if not SECRET_KEY:
        raise RuntimeError(
            "SECRET_KEY is not set. Generate a real random value, e.g.:\n"
            '    python -c "import secrets; print(secrets.token_hex(32))"\n'
            "and set it in your .env file."
        )

    # No localhost/root/bi_system fallback on purpose - a deploy that
    # forgot to set one of these would otherwise silently try to connect
    # to whatever database happens to be reachable at that default (e.g.
    # a local MySQL on the same host) instead of failing obviously. Only
    # DB_PORT keeps a default: 3306 is the standard MySQL port everywhere,
    # including a stock RDS instance, so there's no "wrong database" risk
    # in defaulting it.
    DB_PORT = os.environ.get("DB_PORT", "3306")
    _db_vars = {
        "DB_HOST": os.environ.get("DB_HOST"),
        "DB_NAME": os.environ.get("DB_NAME"),
        "DB_USER": os.environ.get("DB_USER"),
        "DB_PASSWORD": os.environ.get("DB_PASSWORD"),
    }
    _missing_db_vars = [name for name, value in _db_vars.items() if not value]
    if _missing_db_vars:
        raise RuntimeError(
            f"Missing required database environment variable(s): {', '.join(_missing_db_vars)}. "
            "Set these to your real database host/name/user/password (e.g. the RDS instance's "
            "own values in production) - there is no fallback, so a missing one fails here "
            "instead of silently connecting to the wrong database."
        )
    DB_HOST = _db_vars["DB_HOST"]
    DB_NAME = _db_vars["DB_NAME"]
    DB_USER = _db_vars["DB_USER"]
    DB_PASSWORD = _db_vars["DB_PASSWORD"]

    SQLALCHEMY_DATABASE_URI = (
        f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    AWS_ACCESS_KEY_ID = os.environ.get("AWS_ACCESS_KEY_ID", "")
    AWS_SECRET_ACCESS_KEY = os.environ.get("AWS_SECRET_ACCESS_KEY", "")
    AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
    BEDROCK_MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "")

    N8N_WEBHOOK_URL = os.environ.get("N8N_WEBHOOK_URL", "")

    # Demo-friendly default (a few minutes, not once daily) so the
    # low-stock auto-reorder job's effect is actually observable without a
    # long wait - see app/services/scheduler.py.
    AUTO_REORDER_INTERVAL_MINUTES = int(os.environ.get("AUTO_REORDER_INTERVAL_MINUTES", "5"))

    # AWS SES - the daily business summary email (services/daily_summary_email.py).
    # Must be a verified SES identity (see that module's docstring for the
    # exact Console verification steps); sent via the same AWS credentials
    # above (AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY/AWS_REGION).
    SES_SENDER_EMAIL = os.environ.get("SES_SENDER_EMAIL", "")

    # Local time-of-day the scheduled daily summary job runs, in the
    # business's own timezone (see BUSINESS_TIMEZONE in
    # services/daily_summary_email.py) - not the server process's own OS
    # timezone.
    DAILY_SUMMARY_EMAIL_HOUR = int(os.environ.get("DAILY_SUMMARY_EMAIL_HOUR", "8"))
    DAILY_SUMMARY_EMAIL_MINUTE = int(os.environ.get("DAILY_SUMMARY_EMAIL_MINUTE", "0"))

    # Only used for the "Log in to Pulse for full details" link at the
    # bottom of the daily summary email.
    FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:5173")
