"""AWS SES email sending. Currently used only by the daily business summary
job (see daily_summary_email.py). Reuses the same
boto3-client-per-call pattern as services/bedrock_service.py, rather than a
shared client, since callers here span both normal Flask requests and
APScheduler's own background thread.
"""

import logging
from email.utils import formataddr

import boto3
from botocore.exceptions import BotoCoreError, ClientError

logger = logging.getLogger(__name__)

# Display name shown alongside the sender address in a recipient's inbox
# (e.g. "Pulse <noreply.pulsegym@gmail.com>") instead of the bare address.
SENDER_DISPLAY_NAME = "Pulse"


def _get_client(app):
    # Credentials come from boto3's default credential chain (the EC2
    # instance role on Elastic Beanstalk), not from
    # Config.AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY - see
    # bedrock_service.py's _get_client for the full explanation of why
    # passing those in here breaks this on EB. Do not add them back.
    return boto3.client(
        "ses",
        region_name=app.config["AWS_REGION"],
    )


def send_email(app, to_address, subject, html_body, text_body):
    """Send one HTML (+ plain-text fallback) email via SES.

    Never raises - a failed send is logged and reported back as False so a
    scheduled job (or the manual test trigger) can record why it failed
    without crashing. SES itself requires the sender identity to be
    verified, and in sandbox mode every recipient too - see
    daily_summary_email.py's module docstring for the exact Console steps.
    """
    sender = app.config.get("SES_SENDER_EMAIL")
    if not sender:
        logger.error("Email not sent to %s: SES_SENDER_EMAIL is not configured.", to_address)
        return False

    # formataddr produces the correct RFC 5322 "Display Name <address>"
    # form (e.g. 'Pulse <noreply.pulsegym@gmail.com>') - this is what
    # actually makes a mail client show "Pulse" instead of the raw address
    # as the sender. SES's Source parameter accepts this directly.
    source_header = formataddr((SENDER_DISPLAY_NAME, sender))

    client = _get_client(app)
    try:
        client.send_email(
            Source=source_header,
            Destination={"ToAddresses": [to_address]},
            Message={
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body": {
                    "Html": {"Data": html_body, "Charset": "UTF-8"},
                    "Text": {"Data": text_body, "Charset": "UTF-8"},
                },
            },
        )
        return True
    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code", "")
        logger.error("SES send_email ClientError [%s] sending to %s: %s", error_code, to_address, exc)
        return False
    except BotoCoreError as exc:
        logger.error("SES send_email connection error sending to %s: %s", to_address, exc)
        return False
