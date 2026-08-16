"""Daily business summary email for the business owner.

Every figure below is computed by delegating to the exact same shared
report functions the rest of the app already uses - compute_business_summary
/ compute_aging_report / compute_payable_report (routes/reports.py), which
are themselves the backend's single source of truth Reports.jsx's own KPI
tiles are built from (see that module's docstrings). Nothing here
recalculates revenue, cost, profit, or overdue totals independently.

Runs once a day, Monday to Friday only, via the same APScheduler instance
as the low-stock auto-reorder job (see services/scheduler.py) - the
business is closed weekends, so the cron trigger itself never fires on a
Saturday or Sunday (not "runs but skips"; it simply isn't scheduled those
days).

--- AWS SES setup required before this can actually send ---
1. Verify the sender identity (SES_SENDER_EMAIL): AWS Console -> Amazon
   SES -> Configuration -> Identities -> Create identity -> Email address
   -> enter the sender address -> Create identity, then click the
   verification link SES emails to that address.
2. New AWS accounts start in the SES "sandbox": you can only send FROM a
   verified identity and only TO a verified identity (or a verified
   domain). To email a business_owner whose address isn't separately
   verified, either verify that recipient address the same way, or request
   Production Access (SES -> Account dashboard -> "Request production
   access").
3. IAM: the backend's AWS credentials also need ses:SendEmail (and
   ses:SendRawEmail) permission - see services/ses_service.py.
"""

import logging
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.models.product import Product
from app.models.user import User, UserRole
from app.routes.reports import compute_aging_report, compute_business_summary, compute_payable_report
from app.routes.settings import get_or_create_business_settings
from app.services.ses_service import send_email

logger = logging.getLogger(__name__)

# Same assumed single business-operating timezone as sales.py's
# INVOICE_DISPLAY_TIMEZONE / chatbot_tools.py's ACTIVITY_LOG_DISPLAY_TIMEZONE
# - there is no per-request timezone signal anywhere in this app, and this
# is what "today" / "yesterday" / "this month" mean to a Kuala-Lumpur-based
# owner reading the email, not the server process's own OS timezone.
BUSINESS_TIMEZONE = ZoneInfo("Asia/Kuala_Lumpur")

# Colors below are pulled directly from frontend/src/index.css's @theme
# block (the app's actual Tailwind color tokens), not approximated. Two
# colors are used, matching how the real app itself uses two different
# scales for two different roles rather than one color for everything:
#   - HEADER_BG_COLOR/HEADER_SUBTITLE_COLOR: --color-brand-950/--color-brand-300,
#     the exact background + subtitle-text colors Sidebar.jsx and Login.jsx
#     already use for their own dark chrome surfaces - reused here for the
#     email's header band, the closest equivalent surface.
#   - ACCENT_COLOR/ACCENT_LIGHT_BG: --color-accent-600/--color-accent-50,
#     the exact color bg-accent-600 buttons use everywhere in the app
#     (Sales, Products, Customers, Expenses, PurchaseOrders, Login - every
#     primary action button) - reused here for the profit hero figure, the
#     alert callouts, and this email's own CTA button, since those are this
#     email's equivalent of an "action/highlight" element.
# Confirmed by grep - frontend/src never applies brand-600 (the shade the
# previous version of this email guessed) as an actual background/button
# anywhere; these are the shades genuinely in use.
HEADER_BG_COLOR = "#0c1626"  # brand-950
HEADER_SUBTITLE_COLOR = "#83a9da"  # brand-300
ACCENT_COLOR = "#bc6d0d"  # accent-600
ACCENT_LIGHT_BG = "#fef6e7"  # accent-50 - a tint of ACCENT_COLOR, not a second color


def _local_today():
    return datetime.now(timezone.utc).astimezone(BUSINESS_TIMEZONE).date()


def _local_midnight_utc(local_date):
    """Midnight on this local calendar date, converted to the naive-UTC
    instant boundary every date/datetime column in this app (sale_date,
    expense_date, ...) is already filtered against elsewhere."""
    local_midnight = datetime(local_date.year, local_date.month, local_date.day, tzinfo=BUSINESS_TIMEZONE)
    return local_midnight.astimezone(timezone.utc).replace(tzinfo=None)


def _last_business_day(local_date):
    """The most recent day before local_date that isn't a Saturday/Sunday -
    "yesterday" on a Monday is Friday, not Sunday, since the business is
    closed weekends."""
    day = local_date - timedelta(days=1)
    while day.weekday() >= 5:  # 5 = Saturday, 6 = Sunday
        day -= timedelta(days=1)
    return day


def _month_bounds(local_date):
    month_start = local_date.replace(day=1)
    if month_start.month == 12:
        next_month_start = date(month_start.year + 1, 1, 1)
    else:
        next_month_start = date(month_start.year, month_start.month + 1, 1)
    return month_start, next_month_start


def _overdue_totals_from_aging(aging):
    """compute_aging_report's buckets include a 'not_due' bucket for
    unpaid-but-not-yet-overdue sales - excluded here since only actually
    overdue invoices belong in this section."""
    not_due = next(b for b in aging["buckets"] if b["key"] == "not_due")
    count = aging["overall_count"] - not_due["count"]
    total = round(aging["overall_total_owed"] - not_due["total_owed"], 2)
    return count, total


def compute_daily_summary_data(as_of_local_date=None):
    """All figures the email needs. Returns a plain dict; independent of
    HTML/text rendering so the manual test trigger can also print it
    directly."""
    today_local = as_of_local_date or _local_today()

    month_start, next_month_start = _month_bounds(today_local)
    month_summary = compute_business_summary(_local_midnight_utc(month_start), _local_midnight_utc(next_month_start))

    yesterday_local = _last_business_day(today_local)
    yesterday_summary = compute_business_summary(
        _local_midnight_utc(yesterday_local), _local_midnight_utc(yesterday_local + timedelta(days=1))
    )

    low_stock_count = Product.query.filter(Product.stock_quantity <= Product.reorder_level).count()

    overdue_customer_count, overdue_customer_total = _overdue_totals_from_aging(compute_aging_report(as_of=today_local))

    payable = compute_payable_report(as_of=today_local)
    overdue_supplier_count = payable["overall_count"]
    overdue_supplier_total = payable["overall_total_owed"]

    return {
        "today_local": today_local,
        "yesterday_local": yesterday_local,
        "month_start": month_start,
        "revenue_this_month": month_summary["revenue"],
        "cost_this_month": round(month_summary["cost_of_goods_sold"] + month_summary["total_expenses"], 2),
        "profit_this_month": month_summary["net_profit"],
        "yesterday_sales_total": yesterday_summary["revenue"],
        "low_stock_count": low_stock_count,
        "overdue_customer_count": overdue_customer_count,
        "overdue_customer_total": overdue_customer_total,
        "overdue_supplier_count": overdue_supplier_count,
        "overdue_supplier_total": overdue_supplier_total,
    }


def _format_money(value, currency_symbol):
    return f"{currency_symbol} {value:,.2f}"


def _format_long_date(local_date):
    # Not %-d/%#d - the no-leading-zero flag is a glibc/MSVCRT extension,
    # spelled differently (or not at all) across platforms; day is
    # formatted manually so this works the same on Windows as everywhere
    # else.
    return f"{local_date.strftime('%A')}, {local_date.day} {local_date.strftime('%B %Y')}"


def _section_header_html(title):
    return (
        f'<h2 style="font-size:13px;font-weight:600;text-transform:uppercase;letter-spacing:0.06em;'
        f'color:{ACCENT_COLOR};border-bottom:2px solid {ACCENT_COLOR};padding-bottom:8px;'
        f'margin:36px 0 16px 0;">{title}</h2>'
    )


def _stat_row_html(label, value, is_last=False):
    border = "" if is_last else "border-bottom:1px solid #e2e8f0;"
    return (
        f'<tr>'
        f'<td style="padding:9px 0;font-size:14px;color:#475569;{border}">{label}</td>'
        f'<td align="right" style="padding:9px 0;font-size:14px;font-weight:600;color:#0f172a;{border}">{value}</td>'
        f'</tr>'
    )


def _profit_hero_html(label, value):
    """The month's net profit, called out in its own tinted box (a shade of
    ACCENT_COLOR, not a second color) with a much larger figure than any
    other stat on the page - this is deliberately the single most visually
    prominent thing in the email, since it's the number a business owner
    cares about most."""
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:14px 0 0 0;">'
        f'<tr><td style="background-color:{ACCENT_LIGHT_BG};border-radius:8px;padding:18px 20px;">'
        f'<p style="margin:0;font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:0.06em;'
        f'color:{ACCENT_COLOR};">{label}</p>'
        f'<p style="margin:6px 0 0 0;font-size:30px;line-height:1.2;font-weight:700;color:{ACCENT_COLOR};">{value}</p>'
        f'</td></tr></table>'
    )


def _callout_html(label, body_text):
    """An alert-style callout for the low-stock/overdue sections - a tinted
    box with an accent-colored left rule, so it reads as something that
    needs attention rather than a plain paragraph. Still just one accent
    hue (ACCENT_COLOR + its own tint), never a separate warning color."""
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:0 0 12px 0;">'
        f'<tr><td style="background-color:{ACCENT_LIGHT_BG};border-left:4px solid {ACCENT_COLOR};'
        f'border-radius:0 6px 6px 0;padding:14px 18px;">'
        f'<p style="margin:0;font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:0.05em;'
        f'color:{ACCENT_COLOR};">{label}</p>'
        f'<p style="margin:5px 0 0 0;font-size:14px;color:#1e293b;line-height:1.5;">{body_text}</p>'
        f'</td></tr></table>'
    )


def build_daily_summary_email(data, currency_symbol, frontend_url):
    """Returns (subject, html_body, text_body)."""
    today_label = _format_long_date(data["today_local"])
    yesterday_label = _format_long_date(data["yesterday_local"])
    month_label = data["month_start"].strftime("%B %Y")

    subject = f"Daily Business Summary - {data['today_local'].day} {data['today_local'].strftime('%b %Y')}"

    # Revenue/cost stay as compact supporting rows; net profit gets its own
    # much larger, tinted hero box below them (see _profit_hero_html) - the
    # single most visually prominent figure on the page, since it's the
    # number a business owner cares about most.
    finance_rows = _stat_row_html(
        "Total revenue", _format_money(data["revenue_this_month"], currency_symbol)
    ) + _stat_row_html("Total cost", _format_money(data["cost_this_month"], currency_symbol), is_last=True)
    profit_hero = _profit_hero_html("Net profit this month", _format_money(data["profit_this_month"], currency_symbol))

    # Content (what's shown and the numbers-only rule) is identical to
    # before - only how it's rendered as HTML changed. text_lines mirrors
    # that same content for the plain-text fallback, untouched by the
    # visual redesign below.
    sections_html = ""
    text_lines = [
        "DAILY BUSINESS SUMMARY",
        today_label,
        "",
        f"FINANCE - {month_label}",
        f"Total revenue: {_format_money(data['revenue_this_month'], currency_symbol)}",
        f"Total cost: {_format_money(data['cost_this_month'], currency_symbol)}",
        f"Total profit: {_format_money(data['profit_this_month'], currency_symbol)}",
        f"Yesterday's sales ({yesterday_label}): {_format_money(data['yesterday_sales_total'], currency_symbol)}",
    ]

    if data["low_stock_count"] > 0:
        sections_html += _callout_html(
            "Inventory", f'{data["low_stock_count"]} product(s) currently low on stock.'
        )
        text_lines += ["", "INVENTORY", f"{data['low_stock_count']} product(s) currently low on stock."]

    if data["overdue_customer_count"] > 0:
        sections_html += _callout_html(
            "Customer payments",
            f'{data["overdue_customer_count"]} overdue invoice(s) totalling '
            f'{_format_money(data["overdue_customer_total"], currency_symbol)}.',
        )
        text_lines += [
            "",
            "CUSTOMER PAYMENTS",
            f"{data['overdue_customer_count']} overdue invoice(s) totalling "
            f"{_format_money(data['overdue_customer_total'], currency_symbol)}.",
        ]

    if data["overdue_supplier_count"] > 0:
        sections_html += _callout_html(
            "Supplier payments",
            f'{data["overdue_supplier_count"]} overdue purchase order(s) totalling '
            f'{_format_money(data["overdue_supplier_total"], currency_symbol)}.',
        )
        text_lines += [
            "",
            "SUPPLIER PAYMENTS",
            f"{data['overdue_supplier_count']} overdue purchase order(s) totalling "
            f"{_format_money(data['overdue_supplier_total'], currency_symbol)}.",
        ]

    alerts_block = (
        f'{_section_header_html("Needs attention")}{sections_html}' if sections_html else ""
    )

    text_lines += ["", "Log in to Pulse for full details."]

    font_stack = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"

    # Plain inline styles throughout (no <style> block, no flexbox/grid, no
    # CSS variables, no background-image, no web fonts) - the standard,
    # maximally-compatible approach for HTML email, since major clients
    # (Outlook desktop in particular) strip or ignore anything else.
    # meta color-scheme/supported-color-schemes tells dark-mode clients
    # (iOS/macOS Mail, Outlook.com) not to auto-invert these colors - a
    # design built around one specific light accent color breaks badly
    # under naive dark-mode inversion otherwise.
    html_body = f"""\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light">
<title>Daily Business Summary</title>
</head>
<body style="margin:0;padding:0;background-color:#f1f5f9;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:#f1f5f9;">
<tr><td align="center" style="padding:32px 16px;">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;background-color:#ffffff;border-radius:10px;overflow:hidden;">

<tr><td style="background-color:{HEADER_BG_COLOR};padding:24px 40px;">
<p style="margin:0;font-size:16px;font-weight:700;letter-spacing:0.08em;color:#ffffff;">PULSE</p>
<p style="margin:3px 0 0 0;font-size:12px;font-weight:500;letter-spacing:0.03em;color:{HEADER_SUBTITLE_COLOR};">Daily Business Summary</p>
</td></tr>

<tr><td style="padding:36px 40px 40px 40px;font-family:{font_stack};color:#1e293b;">

<p style="font-size:13px;color:#64748b;margin:0 0 4px 0;">{today_label}</p>

{_section_header_html(f"Finance - {month_label}")}
<table role="presentation" width="100%" cellpadding="0" cellspacing="0">
{finance_rows}
</table>
{profit_hero}
<p style="font-size:13px;color:#64748b;margin:14px 0 0 0;">Yesterday's sales ({yesterday_label}): <strong style="color:#0f172a;">{_format_money(data["yesterday_sales_total"], currency_symbol)}</strong></p>

{alerts_block}

<table role="presentation" cellpadding="0" cellspacing="0" align="center" style="margin:36px auto 0 auto;">
<tr><td style="background-color:{ACCENT_COLOR};border-radius:6px;">
<a href="{frontend_url}" style="display:inline-block;padding:12px 26px;font-size:13px;font-weight:600;color:#ffffff;text-decoration:none;">Log in to Pulse for full details</a>
</td></tr>
</table>

</td></tr>
</table>
</td></tr>
</table>
</body>
</html>
"""

    text_body = "\n".join(text_lines)

    return subject, html_body, text_body


def send_daily_summary_email(app, recipient_override=None):
    """Compute the day's figures and email them out.

    By default, emails every active business_owner account (there is
    normally exactly one, but this handles zero or several without special
    casing). Pass recipient_override to send to one specific address
    instead - used by the manual test trigger (scripts/send_daily_summary_test.py)
    so a test send can go to any address without touching real
    business_owner accounts, while still running the exact same compute
    and render code the real scheduled job uses.

    Never raises: this runs from APScheduler's own background thread (see
    init_scheduler), where an uncaught exception would be swallowed
    silently and the job would appear to have succeeded with no record of
    why it didn't.
    """
    with app.app_context():
        if recipient_override:
            recipients = [recipient_override]
        else:
            owners = User.query.filter_by(role=UserRole.business_owner, is_active=True).all()
            if not owners:
                logger.warning("Daily summary email: no active business_owner account exists, skipping.")
                return []
            recipients = [owner.email for owner in owners]

        try:
            data = compute_daily_summary_data()
            settings = get_or_create_business_settings()
            subject, html_body, text_body = build_daily_summary_email(
                data, settings.currency_symbol, app.config["FRONTEND_URL"]
            )
        except Exception:
            logger.exception("Daily summary email: failed to compute report data, no email sent.")
            return []

        results = []
        for to_address in recipients:
            sent = send_email(app, to_address, subject, html_body, text_body)
            if sent:
                logger.info("Daily summary email sent to %s.", to_address)
            else:
                logger.error("Daily summary email FAILED to send to %s.", to_address)
            results.append((to_address, sent))
        return results
