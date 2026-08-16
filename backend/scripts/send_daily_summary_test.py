"""TESTING TOOL - manually fires the daily business summary email right
now, any day of the week (the real scheduled job only ever runs Monday to
Friday - see app/services/scheduler.py). Not wired into the running Flask
app in any way; this is a standalone one-off script, not a route, so there
is no way to trigger a real send over HTTP.

Runs the exact same compute/render/send code the scheduled job uses
(app.services.daily_summary_email.send_daily_summary_email) - a test send
here exercises the real code path, not a separate mock.

Usage (from backend/):
    venv\\Scripts\\python.exe scripts\\send_daily_summary_test.py [email]

With no argument, emails every active business_owner account for real (the
same recipients the scheduled job would use). Pass an email address to
send a one-off test to that address instead, without touching any real
business_owner account.
"""

import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402
from app.services.daily_summary_email import compute_daily_summary_data, send_daily_summary_email  # noqa: E402


def main():
    # Un-configured logging only surfaces WARNING+ to the console by
    # default - this script needs the INFO/ERROR lines send_email and
    # send_daily_summary_email log for each recipient to actually be
    # visible when run manually.
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    override = sys.argv[1] if len(sys.argv) > 1 else None

    app = create_app()
    with app.app_context():
        data = compute_daily_summary_data()
        print("Computed figures:")
        for key, value in data.items():
            print(f"  {key}: {value}")

        results = send_daily_summary_email(app, recipient_override=override)

    if not results:
        print("\nNo email sent - see the log line above for why (no business_owner account, or compute failed).")
        return

    print("\nSend results:")
    for address, sent in results:
        print(f"  {address}: {'SENT' if sent else 'FAILED (see log above)'}")


if __name__ == "__main__":
    main()
