import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app import db
from app.models.activity_log import ActivityLog, ActivitySource
from app.models.category import Category
from app.models.customer import Customer
from app.models.expense import Expense
from app.models.product import Product
from app.models.product_supplier import ProductSupplier
from app.models.purchase_order import PurchaseOrder, PurchaseOrderStatus
from app.models.sale import PaymentMethod, PaymentStatus, Sale
from app.models.service import Service
from app.models.supplier import Supplier
from app.models.user import User, UserRole
from app.routes.activity_log import serialize_activity_log_entry
from app.routes.auth import EMAIL_RE, register_user_core, serialize_user
from app.routes.categories import MUTATE_ROLES as CATEGORY_MUTATE_ROLES
from app.routes.categories import (
    check_category_deletable,
    create_category_core,
    delete_category_core,
    serialize_category,
    update_category_core,
    validate_category_payload,
)
from app.routes.customers import MUTATE_ROLES as CUSTOMER_MUTATE_ROLES
from app.routes.customers import REQUIRED_FIELDS as CUSTOMER_REQUIRED_FIELDS
from app.routes.customers import (
    check_customer_deletable,
    create_customer_core,
    delete_customer_core,
    serialize_customer,
    update_customer_core,
    validate_customer_payload,
)
from app.routes.expenses import MUTATE_ROLES as EXPENSE_MUTATE_ROLES
from app.routes.expenses import REQUIRED_FIELDS as EXPENSE_REQUIRED_FIELDS
from app.routes.expenses import VIEW_ROLES as EXPENSE_VIEW_ROLES
from app.routes.expenses import create_expense_core, validate_expense_payload
from app.routes.price_tiers import MUTATE_ROLES as PRICE_TIER_MUTATE_ROLES
from app.routes.price_tiers import create_price_tier_core, serialize_tier, validate_tier_payload
from app.routes.product_suppliers import (
    create_product_supplier_link_core,
    update_product_supplier_cost_core,
    validate_cost_price,
)
from app.routes.products import MUTATE_ROLES as PRODUCT_MUTATE_ROLES
from app.routes.products import REQUIRED_FIELDS as PRODUCT_REQUIRED_FIELDS
from app.routes.products import VIEW_ROLES as PRODUCT_VIEW_ROLES
from app.routes.products import (
    check_product_deletable,
    create_product_core,
    delete_product_core,
    serialize_product,
    update_product_core,
    validate_product_payload,
)
from app.routes.purchase_orders import MARK_PAID_ROLES as PO_MARK_PAID_ROLES
from app.routes.purchase_orders import MUTATE_ROLES as PO_MUTATE_ROLES
from app.routes.purchase_orders import PO_MARK_PAID_METHODS
from app.routes.purchase_orders import VIEW_ROLES as PO_VIEW_ROLES
from app.routes.purchase_orders import (
    create_purchase_order_core,
    mark_purchase_order_paid_core,
    receive_purchase_order_core,
    serialize_purchase_order,
    validate_and_build_purchase_order,
)
from app.models.sale_item import SaleItem
from app.models.sale_item_return import SaleItemReturn
from app.routes.sales import CREATE_ROLES as SALES_CREATE_ROLES
from app.routes.sales import MARK_PAID_ROLES as SALES_MARK_PAID_ROLES
from app.routes.sales import VIEW_ROLES as SALES_VIEW_ROLES
from app.routes.sales import (
    create_return_core,
    create_sale_core,
    mark_sale_paid_core,
    resolve_sale_items,
    serialize_sale_item_return,
    validate_and_build_sale,
    validate_payment_reference,
    validate_return_payload,
)
from app.routes.services import MUTATE_ROLES as SERVICE_MUTATE_ROLES
from app.routes.services import REQUIRED_FIELDS as SERVICE_REQUIRED_FIELDS
from app.routes.services import (
    check_service_deletable,
    create_service_core,
    delete_service_core,
    serialize_service,
    update_service_core,
    validate_service_payload,
)
from app.routes.suppliers import MUTATE_ROLES as SUPPLIER_MUTATE_ROLES
from app.routes.suppliers import REQUIRED_FIELDS as SUPPLIER_REQUIRED_FIELDS
from app.routes.suppliers import (
    check_supplier_deletable,
    create_supplier_core,
    delete_supplier_core,
    serialize_supplier,
    update_supplier_core,
    validate_supplier_payload,
)
from app.routes.users import ASSIGNABLE_ROLES as USER_ASSIGNABLE_ROLES
from app.routes.users import (
    deactivate_user_core,
    reactivate_user_core,
    reset_password_core,
    update_user_role_core,
)
from app.routes.reports import compute_aging_report, compute_business_summary, compute_payable_report
from app.utils.activity_log import log_activity
from app.utils.passwords import generate_temporary_password
from app.utils.validation import validate_field_lengths

CHECK_STOCK_TOOL_NAME = "check_product_stock"
CHECK_SALES_TOOL_NAME = "check_sales"
CHECK_PURCHASE_ORDERS_TOOL_NAME = "check_purchase_orders"
CHECK_EXPENSES_TOOL_NAME = "check_expenses"
GET_DATETIME_TOOL_NAME = "get_current_datetime"
PROPOSE_MARK_SALE_PAID_TOOL_NAME = "propose_mark_sale_paid"
MARK_SALE_PAID_TOOL_NAME = "mark_sale_as_paid"
PROPOSE_ADD_EXPENSE_TOOL_NAME = "propose_add_expense"
ADD_EXPENSE_TOOL_NAME = "add_expense"
PROPOSE_RECEIVE_PO_TOOL_NAME = "propose_receive_purchase_order"
RECEIVE_PO_TOOL_NAME = "receive_purchase_order"
PROPOSE_CREATE_SALE_TOOL_NAME = "propose_create_sale"
CREATE_SALE_TOOL_NAME = "create_sale"
PROPOSE_RETURN_SALE_ITEM_TOOL_NAME = "propose_return_sale_item"
RETURN_SALE_ITEM_TOOL_NAME = "return_sale_item"

# Stage 5 Batch A - Categories/Suppliers/Customers CRUD. Each resource gets
# the same create/edit/delete propose-then-execute pair pattern as the tools
# above, gated against that resource's own real REST route roles (imported,
# never redefined - see CATEGORY_MUTATE_ROLES/SUPPLIER_MUTATE_ROLES/
# CUSTOMER_MUTATE_ROLES above).
PROPOSE_CREATE_CATEGORY_TOOL_NAME = "propose_create_category"
CREATE_CATEGORY_TOOL_NAME = "create_category"
PROPOSE_EDIT_CATEGORY_TOOL_NAME = "propose_edit_category"
EDIT_CATEGORY_TOOL_NAME = "edit_category"
PROPOSE_DELETE_CATEGORY_TOOL_NAME = "propose_delete_category"
DELETE_CATEGORY_TOOL_NAME = "delete_category"
PROPOSE_CREATE_SUPPLIER_TOOL_NAME = "propose_create_supplier"
CREATE_SUPPLIER_TOOL_NAME = "create_supplier"
PROPOSE_EDIT_SUPPLIER_TOOL_NAME = "propose_edit_supplier"
EDIT_SUPPLIER_TOOL_NAME = "edit_supplier"
PROPOSE_DELETE_SUPPLIER_TOOL_NAME = "propose_delete_supplier"
DELETE_SUPPLIER_TOOL_NAME = "delete_supplier"
PROPOSE_CREATE_CUSTOMER_TOOL_NAME = "propose_create_customer"
CREATE_CUSTOMER_TOOL_NAME = "create_customer"
PROPOSE_EDIT_CUSTOMER_TOOL_NAME = "propose_edit_customer"
EDIT_CUSTOMER_TOOL_NAME = "edit_customer"
PROPOSE_DELETE_CUSTOMER_TOOL_NAME = "propose_delete_customer"
DELETE_CUSTOMER_TOOL_NAME = "delete_customer"

# Stage 5 Batch B - Products/Services CRUD. Same propose-then-execute
# pattern as Batch A, gated against PRODUCT_MUTATE_ROLES/SERVICE_MUTATE_ROLES
# (imported above, never redefined). Products additionally lock
# stock_quantity against direct edits (see _edit_product) and support an
# optional single supplier-link sub-action on create/edit (see
# _resolve_supplier_link below) - matching the manual Add/Edit Product
# form's own scope exactly (no cost_price field there either, no stock
# field on edit).
PROPOSE_CREATE_PRODUCT_TOOL_NAME = "propose_create_product"
CREATE_PRODUCT_TOOL_NAME = "create_product"
PROPOSE_EDIT_PRODUCT_TOOL_NAME = "propose_edit_product"
EDIT_PRODUCT_TOOL_NAME = "edit_product"
PROPOSE_DELETE_PRODUCT_TOOL_NAME = "propose_delete_product"
DELETE_PRODUCT_TOOL_NAME = "delete_product"
PROPOSE_CREATE_SERVICE_TOOL_NAME = "propose_create_service"
CREATE_SERVICE_TOOL_NAME = "create_service"
PROPOSE_EDIT_SERVICE_TOOL_NAME = "propose_edit_service"
EDIT_SERVICE_TOOL_NAME = "edit_service"
PROPOSE_DELETE_SERVICE_TOOL_NAME = "propose_delete_service"
DELETE_SERVICE_TOOL_NAME = "delete_service"

# A natural follow-up offered after a product is created (see
# create_product's own next_step) - not part of the create_product flow
# itself, and never blocking it. Single tier per propose/confirm, same as
# every other simple create - the model just calls it again for another.
PROPOSE_ADD_PRICE_TIER_TOOL_NAME = "propose_add_price_tier"
ADD_PRICE_TIER_TOOL_NAME = "add_price_tier"

# Mirrors create_sale's shape (resolve supplier/items, stateful draft
# across turns via pending_po_draft, full preview before confirm) - see
# _propose_create_purchase_order. Gated by PO_MUTATE_ROLES, already
# imported above for receive_purchase_order.
PROPOSE_CREATE_PO_TOOL_NAME = "propose_create_purchase_order"
CREATE_PO_TOOL_NAME = "create_purchase_order"

# Stage 5 Batch C - user account management (owner-only, mirroring the real
# Users page's own access) and read-only activity-log/business-analytics
# tools. No delete_user tool by design - deactivation (edit_user's
# set_active=false) is the only supported way to remove someone's access,
# matching the app's existing soft-delete pattern for users (see
# project_features_2026_08). edit_user bundles three otherwise-separate REST
# actions (role change, activate/deactivate, password reset) into one
# propose/confirm pair since they're all "modify this account" from the
# user's point of view - each still calls its own dedicated *_core function
# (imported above) and logs its own distinct activity_log action, exactly
# as if done manually through the three separate real endpoints.
PROPOSE_CREATE_USER_TOOL_NAME = "propose_create_user"
CREATE_USER_TOOL_NAME = "create_user"
PROPOSE_EDIT_USER_TOOL_NAME = "propose_edit_user"
EDIT_USER_TOOL_NAME = "edit_user"

# Read-only. Gated business_owner-only, same as GET /api/activity-log.
CHECK_ACTIVITY_LOG_TOOL_NAME = "check_activity_log"

# Read-only. Mirrors Reports.jsx's own aggregate calculations
# (routes/reports.py's compute_business_summary) - open to every role, same
# as the Reports page itself and its expense-summary endpoint (aggregate
# figures only, no itemized data, so this doesn't leak anything the raw
# per-resource view-role restrictions elsewhere already protect).
CHECK_BUSINESS_SUMMARY_TOOL_NAME = "check_business_summary"

# Read-only. No tool previously exposed a BULK stock view (check_product_stock
# is one-product-at-a-time) - added for the proactive new-conversation health
# check (see chatbot.py) but also independently useful for "what's low on
# stock" as a direct question. Same PRODUCT_VIEW_ROLES as check_product_stock.
CHECK_LOW_STOCK_TOOL_NAME = "check_low_stock_products"

# Read-only. Mirrors Reports.jsx's Receivables section
# (routes/reports.py's compute_aging_report) - same accessibility as
# check_business_summary (open to every role; the underlying per-sale rows
# are already reachable via check_sales(payment_status='unpaid')).
CHECK_AGING_REPORT_TOOL_NAME = "check_aging_report"

# Read-only. Mirrors Reports.jsx's Payables section (routes/reports.py's
# compute_payable_report) - the accounts-payable counterpart to
# check_aging_report above. NOT open to every role like that one, though -
# gated to PO_VIEW_ROLES (see TOOL_ROLES below), since it exposes purchase-
# order-level data sales_manager has no access to anywhere else in the app.
CHECK_PO_PAYMENTS_TOOL_NAME = "check_po_payments"

# Mirrors propose_mark_sale_paid/mark_sale_as_paid exactly (same gathering
# shape, same "embed the validated payload in pending_action" pattern) but
# for a purchase order's payment_status instead of a sale's - gated by
# PO_MARK_PAID_ROLES (business_owner, inventory_manager, financial_analyst),
# and payment_method is restricted to PO_MARK_PAID_METHODS (card, cheque,
# bank_transfer - never cash, see routes/purchase_orders.py).
PROPOSE_MARK_PO_PAID_TOOL_NAME = "propose_mark_po_paid"
MARK_PO_PAID_TOOL_NAME = "mark_po_paid"

# Every list-returning tool caps how many rows it hands back to the model -
# `matched_count` always reflects the true total so the model can still
# answer "how many" correctly even when the row list itself is truncated.
MAX_LIST_RESULTS = 15

# This business operates in a single location (currency is fixed to RM -
# see BusinessSettings.currency_symbol's own default), so unlike sale_date/
# due_date (pure calendar dates, no conversion needed), a genuine clock-time
# value like an activity log entry's timestamp needs converting to this
# fixed local zone before it reaches the model - otherwise it either states
# the raw naive-UTC value as-is (which the frontend's own formatDateTime
# never does; it always converts to the viewer's local time first, see
# utils/timestamp.js) or mislabels it "UTC" itself. There is no per-request
# timezone signal anywhere in this app to read instead (BusinessSettings
# has no timezone field, and nothing sends the browser's own zone to the
# backend) - every dev/test session for this app has used Asia/Kuala_Lumpur
# as the assumed local zone, consistent with the RM currency.
ACTIVITY_LOG_DISPLAY_TIMEZONE = ZoneInfo("Asia/Kuala_Lumpur")


def _format_activity_log_timestamp(dt):
    """Convert a naive-UTC ActivityLog.timestamp into the same local
    clock time the Activity Log page itself displays (formatDateTime in
    utils/timestamp.js: appends 'Z' to the naive value, then lets the
    browser convert to its own local time) - so a time the chatbot states
    matches what the user would see on that page for the same event,
    rather than the raw UTC value or a value mislabeled "UTC".
    """
    if dt is None:
        return None
    local = dt.replace(tzinfo=timezone.utc).astimezone(ACTIVITY_LOG_DISPLAY_TIMEZONE)
    return local.strftime("%Y-%m-%d %H:%M:%S")

VALID_PO_STATUSES = tuple(s.value for s in PurchaseOrderStatus)

# Passed as Bedrock Converse API's `toolConfig`.
TOOL_CONFIG = {
    "tools": [
        {
            "toolSpec": {
                "name": CHECK_STOCK_TOOL_NAME,
                "description": (
                    "Look up the current stock quantity and reorder level for a single "
                    "product, by its numeric ID or by its name (exact or partial match, "
                    "case-insensitive). Read-only - does not change any data. Use this "
                    "whenever the user asks about stock levels, how much of a product is "
                    "in inventory, or whether something is low on stock."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "product_id": {
                                "type": "integer",
                                "description": "The product's numeric ID, if known.",
                            },
                            "product_name": {
                                "type": "string",
                                "description": (
                                    "The product's name, or part of it - used when the ID "
                                    "isn't known."
                                ),
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": CHECK_SALES_TOOL_NAME,
                "description": (
                    "Look up recent sales, optionally filtered by payment status and/or a "
                    "date range. Returns a matched_count (the true total), a returned_count "
                    "(how many rows are included below the cap), the combined total_amount "
                    "across every matched sale (not just the returned rows), and a list of "
                    "the most recent matching sales with id, date, customer, total amount, "
                    "payment status, and channel. Use this for questions about sales, "
                    "revenue, unpaid or overdue invoices, or sales activity over a period. "
                    "Read-only."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "payment_status": {
                                "type": "string",
                                "enum": ["paid", "unpaid"],
                                "description": "Only include sales with this payment status.",
                            },
                            "date_from": {
                                "type": "string",
                                "description": (
                                    "Only include sales on or after this date, format "
                                    "YYYY-MM-DD. Compute this yourself from the current date "
                                    "given in your instructions for relative periods like "
                                    "'this week' or 'last month'."
                                ),
                            },
                            "date_to": {
                                "type": "string",
                                "description": "Only include sales on or before this date, format YYYY-MM-DD.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": CHECK_PURCHASE_ORDERS_TOOL_NAME,
                "description": (
                    "Look up purchase orders, optionally filtered by status and/or minimum "
                    "age. Returns a matched_count (the true total), a returned_count (how "
                    "many rows are included below the cap), and a list of the most recent "
                    "matching purchase orders with id, supplier, order date, status, days "
                    "pending (for pending orders), and item count. Use this for questions "
                    "about purchase order status, pending orders, or orders that have been "
                    "waiting a while. Read-only."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "status": {
                                "type": "string",
                                "enum": list(VALID_PO_STATUSES),
                                "description": "Only include purchase orders in this status.",
                            },
                            "min_age_days": {
                                "type": "integer",
                                "description": (
                                    "Only include orders placed at least this many days ago "
                                    "(e.g. 7 for 'older than a week'). Most useful combined "
                                    "with status=pending."
                                ),
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": CHECK_EXPENSES_TOOL_NAME,
                "description": (
                    "Look up recorded expenses, optionally filtered by category (partial "
                    "match) and/or a date range. Returns a matched_count (the true total), "
                    "a returned_count (how many rows are included below the cap), the "
                    "combined total_amount across every matched expense (not just the "
                    "returned rows), and a list of the most recent matching expenses with "
                    "id, description, category, amount, and date. Only available to roles "
                    "permitted to view raw expense data - if the caller's role isn't "
                    "permitted, this returns an error explaining that instead of any expense "
                    "data. Use this for questions about spending, costs, or expenses by "
                    "category or time period. Read-only."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "category": {
                                "type": "string",
                                "description": (
                                    "Filter by expense category, partial match (e.g. "
                                    "'travel', 'utilities')."
                                ),
                            },
                            "date_from": {
                                "type": "string",
                                "description": (
                                    "Only include expenses on or after this date, format "
                                    "YYYY-MM-DD. Compute this yourself from the current date "
                                    "given in your instructions for relative periods like "
                                    "'last month'."
                                ),
                            },
                            "date_to": {
                                "type": "string",
                                "description": "Only include expenses on or before this date, format YYYY-MM-DD.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_MARK_SALE_PAID_TOOL_NAME,
                "description": (
                    "Step 1 of marking a sale as paid. Read-only - does not change any "
                    "data. Look up a sale by its numeric ID and return its details (customer, "
                    "total, current payment status, due date) so you can present them to the "
                    "user. Marking a sale paid means money actually changed hands, so - exactly "
                    "like create_sale - you must also gather HOW it was paid before this is "
                    "ready to confirm: call this tool again once you have payment_method (and "
                    "payment_reference if that method needs one) to complete the proposal. Only "
                    "once the response has no missing_fields should you present the full details "
                    "(including payment method/reference) to the user and ask them to confirm - "
                    "never call mark_sale_as_paid in the same reply as this tool. If you don't "
                    "know which sale the user means, use check_sales to find candidates first "
                    "(e.g. by customer name or unpaid status) and ask the user to confirm which "
                    "one if more than one could match - do not guess a sale_id."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "sale_id": {
                                "type": "integer",
                                "description": "The numeric ID of the sale to mark as paid.",
                            },
                            "payment_method": {
                                "type": "string",
                                "enum": ["cash", "card", "cheque", "bank_transfer"],
                                "description": "How it was paid, once the user has said. Required to complete the proposal - ask if not yet known.",
                            },
                            "payment_reference": {
                                "type": "string",
                                "description": "Structured proof/traceability for how it was paid, once payment_method is known - same rules as create_sale: card needs exactly the last 4 digits (4 digits only), cheque needs the cheque number, bank_transfer needs the transaction/reference number. For cash this is entirely optional - never ask about it for a cash payment. For card/cheque/bank_transfer it IS required - ask for it explicitly right after the user states that payment method.",
                            },
                        },
                        "required": ["sale_id"],
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": MARK_SALE_PAID_TOOL_NAME,
                "description": (
                    "Step 2 of marking a sale as paid - this is the actual write action that "
                    "changes real data. Only call this after propose_mark_sale_paid has returned "
                    "a COMPLETE proposal (no missing_fields, payment_method already resolved) for "
                    "this exact sale_id in an earlier reply AND the user has since explicitly "
                    "confirmed in a later message (e.g. 'yes', 'confirm', 'do it'). The payment "
                    "method/reference already gathered by propose_mark_sale_paid are what gets "
                    "recorded - you don't need to (and can't) pass them again here. Calling this "
                    "without a matching prior confirmed proposal will be rejected. If the user's "
                    "confirmation is ambiguous, or they decline or change their mind, do not call "
                    "this tool at all."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "sale_id": {
                                "type": "integer",
                                "description": "The numeric ID of the sale to mark as paid - must match the sale_id already proposed and confirmed.",
                            },
                        },
                        "required": ["sale_id"],
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_ADD_EXPENSE_TOOL_NAME,
                "description": (
                    "Step 1 of adding an expense. Read-only - does not change any data. Call "
                    "this as soon as you have ANY of the four fields, not only once you have "
                    "all of them - it validates whatever's given right away (a bad amount or "
                    "date is reported immediately, not after you've also asked for everything "
                    "else) and tells you what's still missing via a status of 'incomplete' "
                    "plus a missing_fields list, so you can ask for just the next thing rather "
                    "than everything at once. Call it again each time you learn something new, "
                    "including previously-confirmed fields alongside the new one. Do not assume "
                    "expense_date is today unless the user said so (e.g. 'today') - use "
                    "get_current_datetime if you need to resolve what 'today' actually is. Once "
                    "every field is present and valid, this returns the full validated details "
                    "for you to present and ask the user to confirm, then stop - never call "
                    "add_expense in the same reply."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "description": {
                                "type": "string",
                                "description": "A short description of what the expense was for.",
                            },
                            "category": {
                                "type": "string",
                                "description": "The expense category, free text (e.g. 'utilities', 'travel', 'office supplies').",
                            },
                            "amount": {
                                "type": "number",
                                "description": "The expense amount - must be a positive number.",
                            },
                            "expense_date": {
                                "type": "string",
                                "description": "The date of the expense, format YYYY-MM-DD.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": ADD_EXPENSE_TOOL_NAME,
                "description": (
                    "Step 2 of adding an expense - this is the actual write action that "
                    "changes real data. Takes no input - it records exactly what was already "
                    "validated and presented by propose_add_expense. Only call this after "
                    "propose_add_expense has been called in an earlier reply AND the user has "
                    "since explicitly confirmed in a later message (e.g. 'yes', 'confirm', "
                    "'do it'). Calling it without a matching prior confirmed proposal will be "
                    "rejected. If the user's confirmation is ambiguous, or they decline or "
                    "change their mind, do not call this tool at all."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_RECEIVE_PO_TOOL_NAME,
                "description": (
                    "Step 1 of receiving a purchase order. Read-only - does not change any "
                    "data. Look up a purchase order by its numeric ID and return its supplier "
                    "and line items so you can present them to the user and explain that "
                    "receiving it will increase stock by these quantities. You must call this "
                    "before receive_purchase_order, present the details, and then stop and "
                    "wait for the user's next message - never call receive_purchase_order in "
                    "the same reply as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "po_id": {
                                "type": "integer",
                                "description": "The numeric ID of the purchase order to receive.",
                            },
                        },
                        "required": ["po_id"],
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": RECEIVE_PO_TOOL_NAME,
                "description": (
                    "Step 2 of receiving a purchase order - this is the actual write action "
                    "that changes real data (increases stock for every line item). Only call "
                    "this after propose_receive_purchase_order has been called for this exact "
                    "po_id in an earlier reply AND the user has since explicitly confirmed in "
                    "a later message. Calling it without a matching prior confirmed proposal "
                    "will be rejected. If the user's confirmation is ambiguous, or they "
                    "decline or change their mind, do not call this tool at all."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "po_id": {
                                "type": "integer",
                                "description": "The numeric ID of the purchase order to receive - must match the po_id already proposed and confirmed.",
                            },
                        },
                        "required": ["po_id"],
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_CREATE_SALE_TOOL_NAME,
                "description": (
                    "Step 1 of creating a sale. Read-only - does not change any data. This "
                    "tool is STATEFUL across your calls within one sale: everything you've "
                    "already given it (items, services, customer, etc.) is remembered "
                    "server-side, so on each call you only need to describe what's NEW or "
                    "CHANGED - never re-send fields you already gave in an earlier call, that "
                    "info isn't lost by omitting it. Call this as soon as you have anything at "
                    "all - it resolves and validates whatever's new right away: product names "
                    "against the product catalog plus a stock availability check "
                    "(insufficient-stock or unrecognized-name problems are reported "
                    "immediately), and a customer_name against real customers the same way. A "
                    "service is never its own line - it only ever exists attached to a "
                    "specific product line's own `services` list (a sale can't be created with "
                    "a service and no product at all). If a name matches more than one record, "
                    "this returns the candidates - ask the user which one they mean rather than "
                    "guessing. Who the customer is must always be explicitly asked and answered "
                    "- either a customer_name, or is_walk_in=true if the user confirms it's a "
                    "walk-in sale - never silently assume walk-in just because no name was "
                    "mentioned yet. While anything required is still missing, this returns a "
                    "status of 'incomplete' plus a missing_fields list and a confirmed_so_far "
                    "of the full accumulated state (not just what you sent this call) - ask "
                    "only for the next thing in missing_fields. Once items are confirmed, an "
                    "available_services list is also included if the business has any - see "
                    "its next_step for how to offer them. Set reset=true only if the user "
                    "explicitly wants to abandon this sale and start a completely different "
                    "one from scratch. Once everything is present and valid, this returns the "
                    "full sale preview (items with any attached services nested under their "
                    "product line, prices, discount, total, customer, payment status/method) - "
                    "present every field of it, then ask the user to confirm and stop - never "
                    "call create_sale in the same reply as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "items": {
                                "type": "array",
                                "description": "New or changed line items only - a product, its quantity, and any NEW services to attach to it. Omit entirely if nothing about the items is new this call. A product already established in an earlier call doesn't need to be repeated just to add a service to a DIFFERENT line.",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "product_id": {
                                            "type": "integer",
                                            "description": "The product's numeric ID, if the user gave one - preferred over product_name when known.",
                                        },
                                        "product_name": {
                                            "type": "string",
                                            "description": "The product's name, or part of it - used when product_id isn't known.",
                                        },
                                        "quantity": {
                                            "type": "integer",
                                            "description": "Quantity of the product for this line.",
                                        },
                                        "services": {
                                            "type": "array",
                                            "description": "Services to attach to this specific product line, from the real catalog names given in available_services (see this tool's own response) - optional, omit or leave empty if none new this call. Never invent or assume a service name that wasn't actually offered.",
                                            "items": {
                                                "type": "object",
                                                "properties": {
                                                    "service_id": {
                                                        "type": "integer",
                                                        "description": "The service's numeric ID, if the user gave one - preferred over service_name when known.",
                                                    },
                                                    "service_name": {
                                                        "type": "string",
                                                        "description": "The service's name, or part of it - used when service_id isn't known.",
                                                    },
                                                    "quantity": {
                                                        "type": "integer",
                                                        "description": "Quantity for this service - defaults to 1 if you don't specify one, so only include this if the user actually gave a quantity.",
                                                    },
                                                },
                                            },
                                        },
                                    },
                                    "required": ["quantity"],
                                },
                            },
                            "customer_name": {
                                "type": "string",
                                "description": "The customer's name, once the user has stated one. Do not guess a name, and do not omit this purely because no name has come up yet - ask, don't assume; use is_walk_in instead once they've confirmed it's a walk-in sale.",
                            },
                            "is_walk_in": {
                                "type": "boolean",
                                "description": "Set true once the user has explicitly confirmed this is a walk-in sale (no customer). Do not set this just because customer_name is unknown - only after they've actually said so.",
                            },
                            "payment_status": {
                                "type": "string",
                                "enum": ["paid", "unpaid"],
                                "description": "Whether the sale is paid or unpaid. Required.",
                            },
                            "payment_method": {
                                "type": "string",
                                "enum": ["cash", "card", "cheque", "bank_transfer"],
                                "description": "How it was paid. Required once payment_status is 'paid' - ask for it before the proposal can be complete, same as for marking an existing sale paid. Never ask about this when payment_status is 'unpaid' - it stays entirely optional there, only captured if the user volunteers it unprompted.",
                            },
                            "payment_reference": {
                                "type": "string",
                                "description": "Structured proof/traceability for how it was paid - required once payment_method resolves to card, cheque, or bank_transfer, whichever way that field got set (asked for on a paid sale, or volunteered unprompted on an unpaid one). Ask for this once: the last 4 digits of the card, the cheque number, or the transaction/reference number, matching whichever method was given. For cash, or when no payment_method applies at all, never ask about this - it is entirely optional there and this tool will never list it in missing_fields for that case.",
                            },
                            "due_date": {
                                "type": "string",
                                "description": "Required, format YYYY-MM-DD, only when payment_status is 'unpaid'.",
                            },
                            "channel": {
                                "type": "string",
                                "enum": ["in_store", "online"],
                                "description": "Sales channel. Required - ask the user whether this sale is in-store or online, the same choice the manual Create Sale form always presents; never assume in_store just because it wasn't mentioned.",
                            },
                            "discount_amount": {
                                "type": "number",
                                "description": "The discount off the subtotal, as a dollar amount, once the user has answered the discount question. Required (as either a real value or 0). If the user gives a percent instead of a dollar figure, compute the equivalent yourself from the subtotal already shown in confirmed_so_far/the preview. Pass 0 explicitly once they say there's no discount - omitting this field entirely means 'not asked yet', not 'no discount'.",
                            },
                            "reset": {
                                "type": "boolean",
                                "description": "Set true to discard everything accumulated so far and start this sale over from scratch - only when the user explicitly wants that, not as a normal part of the flow.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": CREATE_SALE_TOOL_NAME,
                "description": (
                    "Step 2 of creating a sale - this is the actual write action that changes "
                    "real data (creates the sale and decrements stock). Takes no input - it "
                    "records exactly what was already validated and presented by "
                    "propose_create_sale, re-checked fresh in case stock or prices changed "
                    "since the proposal. Only call this after propose_create_sale has been "
                    "called in an earlier reply AND the user has since explicitly confirmed in "
                    "a later message. Calling it without a matching prior confirmed proposal "
                    "will be rejected. If the user's confirmation is ambiguous, or they "
                    "decline or change their mind, do not call this tool at all."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_RETURN_SALE_ITEM_TOOL_NAME,
                "description": (
                    "Step 1 of returning (part of) a line item from an already-recorded sale. "
                    "Only PRODUCT line items can be returned - a service (e.g. installation, "
                    "wrapping) can never be, even one attached to a product line on the same "
                    "sale; this tool rejects it outright if you try, so don't propose a return "
                    "for a service at all, just tell the user plainly it isn't returnable. "
                    "Read-only - does not change any data. Call this as soon as you have ANY of "
                    "the fields, not only once you have all of them - it validates whatever's "
                    "given right away and tells you what's still missing via a status of "
                    "'incomplete' plus a missing_fields list, so you can ask for just the next "
                    "thing rather than everything at once. Unlike propose_create_sale, this "
                    "tool is NOT stateful across your calls - each call must resend every field "
                    "already gathered (shown in confirmed_so_far) together with whatever's new, "
                    "not just what's new. sale_id is required and must be a real sale's numeric "
                    "ID - if you don't know which sale the user means, use check_sales to find "
                    "candidates first (e.g. by customer name) and ask which one if more than "
                    "one could match; do not guess. Identify which line on that sale is being "
                    "returned with EITHER product_id (if the user gave a numeric product ID) OR "
                    "item_name (product name, or part of it, as it appears on that sale) - if "
                    "item_name matches more than one line on that sale, this returns the "
                    "candidates instead of guessing; ask the user which one they mean. Returns "
                    "are always per line item and can be partial (e.g. 2 of 5 units) - quantity "
                    "can never exceed what's actually still returnable on that line (units "
                    "already returned in an earlier return don't count twice), which this tool "
                    "checks for you and reports plainly if exceeded. Every return must record a "
                    "reason. Whether a refund_method (plus a refund_reference for card/cheque/"
                    "bank_transfer) is also needed depends entirely on the sale's own payment "
                    "status, which this tool already knows - never ask about it yourself: for a "
                    "PAID sale, refund_method is required exactly as described on that field; "
                    "for an UNPAID sale, nothing was ever paid, so there is nothing to refund - "
                    "never ask the user for a refund method or reference at all, this tool will "
                    "never list either in missing_fields for an unpaid sale, and the return "
                    "simply reduces what's still owed on it. Once every required field is "
                    "present and valid, this returns the full return preview (item, quantity, "
                    "reason, refund method/reference if applicable, amount) for you to present "
                    "and ask the user to confirm, then stop - never call return_sale_item in the "
                    "same reply as this tool. Gated to the same roles who can mark a sale as "
                    "paid; if the caller lacks permission this reports that plainly instead."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "sale_id": {
                                "type": "integer",
                                "description": "The numeric ID of the sale this return belongs to.",
                            },
                            "product_id": {
                                "type": "integer",
                                "description": "The numeric product ID of the line item being returned, as it appears on this specific sale, if known. Preferred over item_name when the user gave a number.",
                            },
                            "item_name": {
                                "type": "string",
                                "description": "The product name (or part of it) of the line item being returned, as it appears on this specific sale - used when product_id isn't known. Never matches a service line; those can't be returned.",
                            },
                            "quantity": {
                                "type": "integer",
                                "description": "How many units to return - can be less than the line's full quantity (a partial return). Must not exceed what's still returnable (see returnable_before_this_return in this tool's own response).",
                            },
                            "reason": {
                                "type": "string",
                                "description": "Why it's being returned, in the user's own words (e.g. 'damaged on arrival', 'wrong size', 'customer changed mind').",
                            },
                            "refund_method": {
                                "type": "string",
                                "enum": ["cash", "card", "cheque", "bank_transfer"],
                                "description": "How the refund was given back to the customer. Required for a PAID sale; never ask about this at all for an UNPAID sale - there is nothing to refund.",
                            },
                            "refund_reference": {
                                "type": "string",
                                "description": "Structured proof/traceability for the refund, once refund_method is known - same shape as a sale's own payment_reference: exactly the last 4 digits for card, the cheque number for cheque, the transaction/reference number for bank_transfer. Required for those three methods on a PAID sale - ask for it explicitly right after refund_method is chosen. For cash this is entirely optional (a free-text note, or omit it) - never ask about it for a cash refund, and never ask about it at all for an unpaid sale.",
                            },
                        },
                        "required": ["sale_id"],
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": RETURN_SALE_ITEM_TOOL_NAME,
                "description": (
                    "Step 2 of returning a line item - this is the actual write action that "
                    "changes real data (records the return, and its refund if the sale was "
                    "paid). Does NOT restore any stock - returned units are never added back to "
                    "inventory, a deliberate business rule, not an oversight; never tell the "
                    "user stock was adjusted or that inventory changed. Takes no input - it "
                    "records exactly what was already validated and presented by "
                    "propose_return_sale_item, re-checked fresh in case the returnable quantity "
                    "changed since the proposal (e.g. another return against the same line "
                    "recorded in between). Only call this after propose_return_sale_item has "
                    "been called in an earlier reply AND the user has since explicitly "
                    "confirmed in a later message. Calling it without a matching prior "
                    "confirmed proposal will be rejected. If the user's confirmation is "
                    "ambiguous, or they decline or change their mind, do not call this tool at "
                    "all."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_CREATE_CATEGORY_TOOL_NAME,
                "description": (
                    "Step 1 of creating a product category. Read-only - does not change any "
                    "data. Call this as soon as you have the category name - it validates "
                    "immediately and reports a problem right away (e.g. a name that's too "
                    "long). Even though a description is optional data, you must still "
                    "explicitly ask the user whether they want one rather than silently "
                    "proceeding without it - while name is missing, or description hasn't been "
                    "given or explicitly declined yet, this returns a status of 'incomplete' "
                    "plus missing_fields - ask for the next item in it. Once name is present "
                    "and description has been either given or explicitly declined via "
                    "description_not_specified=true, this returns the full details for you to "
                    "present and ask the user to confirm, then stop - never call create_category "
                    "in the same reply as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "description": "The category name."},
                            "description": {
                                "type": "string",
                                "description": "A short description of the category, once the user has answered whether they want one.",
                            },
                            "description_not_specified": {
                                "type": "boolean",
                                "description": "Set true once the user has been asked about a description and explicitly declined to add one. Do not set this just because it hasn't come up yet - ask first.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": CREATE_CATEGORY_TOOL_NAME,
                "description": (
                    "Step 2 of creating a category - the actual write action that changes real "
                    "data. Takes no input - it records exactly what was already validated and "
                    "presented by propose_create_category. Only call this after "
                    "propose_create_category has been called in an earlier reply AND the user "
                    "has since explicitly confirmed in a later message. Calling it without a "
                    "matching prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_EDIT_CATEGORY_TOOL_NAME,
                "description": (
                    "Step 1 of editing an existing category. Read-only. Identify the category "
                    "with category_id if known, otherwise category_name (fuzzy match - if more "
                    "than one category matches, this returns the candidates; ask the user which "
                    "one they mean rather than guessing). Give only the field(s) that are "
                    "actually changing (name and/or description) - a field you don't include is "
                    "left exactly as it is. Returns a before -> after diff for each changed "
                    "field for you to present, then ask the user to confirm - never call "
                    "edit_category in the same reply as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "category_id": {
                                "type": "integer",
                                "description": "The category's numeric ID, if known.",
                            },
                            "category_name": {
                                "type": "string",
                                "description": "The category's name, or part of it - used when the ID isn't known.",
                            },
                            "name": {"type": "string", "description": "New name, only if it's changing."},
                            "description": {
                                "type": "string",
                                "description": "New description, only if it's changing.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": EDIT_CATEGORY_TOOL_NAME,
                "description": (
                    "Step 2 of editing a category - the actual write action that changes real "
                    "data. Takes no input - it applies exactly the change(s) already validated "
                    "and presented by propose_edit_category. Only call this after "
                    "propose_edit_category has been called in an earlier reply AND the user has "
                    "since explicitly confirmed in a later message. Calling it without a "
                    "matching prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_DELETE_CATEGORY_TOOL_NAME,
                "description": (
                    "Step 1 of deleting a category. Read-only - does not change any data. "
                    "Identify the category with category_id if known, otherwise category_name "
                    "(fuzzy match - if more than one matches, this returns the candidates; ask "
                    "the user which one they mean). If the category still has products assigned "
                    "to it, this refuses immediately and explains why - a category with products "
                    "can never be deleted through this tool, tell the user plainly instead of "
                    "retrying. Otherwise, returns the category's details for you to present and "
                    "ask the user to confirm deletion - never call delete_category in the same "
                    "reply as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "category_id": {
                                "type": "integer",
                                "description": "The category's numeric ID, if known.",
                            },
                            "category_name": {
                                "type": "string",
                                "description": "The category's name, or part of it - used when the ID isn't known.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": DELETE_CATEGORY_TOOL_NAME,
                "description": (
                    "Step 2 of deleting a category - the actual write action that permanently "
                    "removes it. Takes no input. Only call this after propose_delete_category "
                    "has been called for this exact category in an earlier reply AND the user "
                    "has since explicitly confirmed in a later message. Calling it without a "
                    "matching prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_CREATE_SUPPLIER_TOOL_NAME,
                "description": (
                    "Step 1 of creating a supplier. Read-only - does not change any data. Call "
                    "this as soon as you have any of name/email/phone, not only once you have "
                    "everything - it validates whatever's given immediately (e.g. a malformed "
                    "email) and reports a problem right away. name, email, and phone are all "
                    "required. contact_person and address are optional data-wise, but you must "
                    "still explicitly ask the user about each rather than silently skipping "
                    "them - while name/email/phone are missing, or contact_person/address "
                    "haven't been given or explicitly declined yet, this returns a status of "
                    "'incomplete' plus missing_fields - ask for the next item in it, one at a "
                    "time. Once everything required is present and both optional fields have "
                    "been either given or explicitly declined (contact_person_not_specified / "
                    "address_not_specified), this returns the full details for you to present "
                    "and ask the user to confirm, then stop - never call create_supplier in the "
                    "same reply as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "description": "The supplier's name."},
                            "contact_person": {
                                "type": "string",
                                "description": "Name of the supplier's contact person, once the user has answered whether there is one.",
                            },
                            "contact_person_not_specified": {
                                "type": "boolean",
                                "description": "Set true once the user has been asked whether there's a contact person and explicitly declined to give one. Do not set this just because it hasn't come up yet - ask first.",
                            },
                            "email": {"type": "string", "description": "Contact email - required."},
                            "phone": {"type": "string", "description": "Contact phone number - required."},
                            "address": {
                                "type": "string",
                                "description": "Postal address, once the user has answered whether they want to give one.",
                            },
                            "address_not_specified": {
                                "type": "boolean",
                                "description": "Set true once the user has been asked about an address and explicitly declined to give one. Do not set this just because it hasn't come up yet - ask first.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": CREATE_SUPPLIER_TOOL_NAME,
                "description": (
                    "Step 2 of creating a supplier - the actual write action that changes real "
                    "data. Takes no input - it records exactly what was already validated and "
                    "presented by propose_create_supplier. Only call this after "
                    "propose_create_supplier has been called in an earlier reply AND the user "
                    "has since explicitly confirmed in a later message. Calling it without a "
                    "matching prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_EDIT_SUPPLIER_TOOL_NAME,
                "description": (
                    "Step 1 of editing an existing supplier. Read-only. Identify the supplier "
                    "with supplier_id if known, otherwise supplier_name (fuzzy match - if more "
                    "than one supplier matches, this returns the candidates; ask the user which "
                    "one they mean rather than guessing). Give only the field(s) that are "
                    "actually changing - a field you don't include is left exactly as it is. "
                    "Returns a before -> after diff for each changed field for you to present, "
                    "then ask the user to confirm - never call edit_supplier in the same reply "
                    "as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "supplier_id": {
                                "type": "integer",
                                "description": "The supplier's numeric ID, if known.",
                            },
                            "supplier_name": {
                                "type": "string",
                                "description": "The supplier's name, or part of it - used when the ID isn't known.",
                            },
                            "name": {"type": "string", "description": "New name, only if it's changing."},
                            "contact_person": {
                                "type": "string",
                                "description": "New contact person, only if it's changing.",
                            },
                            "email": {"type": "string", "description": "New email, only if it's changing."},
                            "phone": {"type": "string", "description": "New phone number, only if it's changing."},
                            "address": {"type": "string", "description": "New address, only if it's changing."},
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": EDIT_SUPPLIER_TOOL_NAME,
                "description": (
                    "Step 2 of editing a supplier - the actual write action that changes real "
                    "data. Takes no input - it applies exactly the change(s) already validated "
                    "and presented by propose_edit_supplier. Only call this after "
                    "propose_edit_supplier has been called in an earlier reply AND the user has "
                    "since explicitly confirmed in a later message. Calling it without a "
                    "matching prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_DELETE_SUPPLIER_TOOL_NAME,
                "description": (
                    "Step 1 of deleting a supplier. Read-only - does not change any data. "
                    "Identify the supplier with supplier_id if known, otherwise supplier_name "
                    "(fuzzy match - if more than one matches, this returns the candidates; ask "
                    "the user which one they mean). If the supplier still has purchase orders on "
                    "record, this refuses immediately and explains why - a supplier with "
                    "purchase order history can never be deleted through this tool, tell the "
                    "user plainly instead of retrying. Otherwise, returns the supplier's details "
                    "for you to present and ask the user to confirm deletion - never call "
                    "delete_supplier in the same reply as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "supplier_id": {
                                "type": "integer",
                                "description": "The supplier's numeric ID, if known.",
                            },
                            "supplier_name": {
                                "type": "string",
                                "description": "The supplier's name, or part of it - used when the ID isn't known.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": DELETE_SUPPLIER_TOOL_NAME,
                "description": (
                    "Step 2 of deleting a supplier - the actual write action that permanently "
                    "removes it. Takes no input. Only call this after propose_delete_supplier "
                    "has been called for this exact supplier in an earlier reply AND the user "
                    "has since explicitly confirmed in a later message. Calling it without a "
                    "matching prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_CREATE_CUSTOMER_TOOL_NAME,
                "description": (
                    "Step 1 of creating a customer record. Read-only - does not change any "
                    "data. Every customer created this way is a 'corporate' record - there is "
                    "no type to ask the user about, never bring it up. Call this as soon as you "
                    "have any of name/email/phone, not only once you have everything - it "
                    "validates whatever's given immediately (e.g. a malformed email) and "
                    "reports a problem right away. name, email, and phone are all required. "
                    "contact_person and address are optional data-wise, but you must still "
                    "explicitly ask the user about each rather than silently skipping them - "
                    "while name/email/phone are missing, or contact_person/address haven't been "
                    "given or explicitly declined yet, this returns a status of 'incomplete' "
                    "plus missing_fields - ask for the next item in it, one at a time. Once "
                    "everything required is present and both optional fields have been either "
                    "given or explicitly declined (contact_person_not_specified / "
                    "address_not_specified), this returns the full details for you to present "
                    "and ask the user to confirm, then stop - never call create_customer in the "
                    "same reply as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "description": "The customer's name."},
                            "contact_person": {
                                "type": "string",
                                "description": "Name of the customer's contact person, once the user has answered whether there is one.",
                            },
                            "contact_person_not_specified": {
                                "type": "boolean",
                                "description": "Set true once the user has been asked whether there's a contact person and explicitly declined to give one. Do not set this just because it hasn't come up yet - ask first.",
                            },
                            "email": {"type": "string", "description": "Contact email - required."},
                            "phone": {"type": "string", "description": "Contact phone number - required."},
                            "address": {
                                "type": "string",
                                "description": "Postal address, once the user has answered whether they want to give one.",
                            },
                            "address_not_specified": {
                                "type": "boolean",
                                "description": "Set true once the user has been asked about an address and explicitly declined to give one. Do not set this just because it hasn't come up yet - ask first.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": CREATE_CUSTOMER_TOOL_NAME,
                "description": (
                    "Step 2 of creating a customer - the actual write action that changes real "
                    "data. Takes no input - it records exactly what was already validated and "
                    "presented by propose_create_customer. Only call this after "
                    "propose_create_customer has been called in an earlier reply AND the user "
                    "has since explicitly confirmed in a later message. Calling it without a "
                    "matching prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_EDIT_CUSTOMER_TOOL_NAME,
                "description": (
                    "Step 1 of editing an existing customer. Read-only. Identify the customer "
                    "with customer_id if known, otherwise customer_name (fuzzy match - if more "
                    "than one customer matches, this returns the candidates; ask the user which "
                    "one they mean rather than guessing). Give only the field(s) that are "
                    "actually changing - a field you don't include is left exactly as it is. "
                    "Returns a before -> after diff for each changed field for you to present, "
                    "then ask the user to confirm - never call edit_customer in the same reply "
                    "as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "customer_id": {
                                "type": "integer",
                                "description": "The customer's numeric ID, if known.",
                            },
                            "customer_name": {
                                "type": "string",
                                "description": "The customer's name, or part of it - used when the ID isn't known.",
                            },
                            "name": {"type": "string", "description": "New name, only if it's changing."},
                            "type": {
                                "type": "string",
                                "enum": ["corporate"],
                                "description": "Only ever used to correct a legacy 'walk_in' record to 'corporate' - 'walk_in' is not a valid value to set and is never something to offer or ask the user about.",
                            },
                            "contact_person": {
                                "type": "string",
                                "description": "New contact person, only if it's changing.",
                            },
                            "email": {"type": "string", "description": "New email, only if it's changing."},
                            "phone": {"type": "string", "description": "New phone number, only if it's changing."},
                            "address": {"type": "string", "description": "New address, only if it's changing."},
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": EDIT_CUSTOMER_TOOL_NAME,
                "description": (
                    "Step 2 of editing a customer - the actual write action that changes real "
                    "data. Takes no input - it applies exactly the change(s) already validated "
                    "and presented by propose_edit_customer. Only call this after "
                    "propose_edit_customer has been called in an earlier reply AND the user has "
                    "since explicitly confirmed in a later message. Calling it without a "
                    "matching prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_DELETE_CUSTOMER_TOOL_NAME,
                "description": (
                    "Step 1 of deleting a customer. Read-only - does not change any data. "
                    "Identify the customer with customer_id if known, otherwise customer_name "
                    "(fuzzy match - if more than one matches, this returns the candidates; ask "
                    "the user which one they mean). If the customer still has sales on record, "
                    "this refuses immediately and explains why - a customer with sales history "
                    "can never be deleted through this tool, tell the user plainly instead of "
                    "retrying. Otherwise, returns the customer's details for you to present and "
                    "ask the user to confirm deletion - never call delete_customer in the same "
                    "reply as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "customer_id": {
                                "type": "integer",
                                "description": "The customer's numeric ID, if known.",
                            },
                            "customer_name": {
                                "type": "string",
                                "description": "The customer's name, or part of it - used when the ID isn't known.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": DELETE_CUSTOMER_TOOL_NAME,
                "description": (
                    "Step 2 of deleting a customer - the actual write action that permanently "
                    "removes it. Takes no input. Only call this after propose_delete_customer "
                    "has been called for this exact customer in an earlier reply AND the user "
                    "has since explicitly confirmed in a later message. Calling it without a "
                    "matching prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_CREATE_PRODUCT_TOOL_NAME,
                "description": (
                    "Step 1 of creating a product. Read-only - does not change any data. Call "
                    "this as soon as you have any of name/selling_price, not only once you have "
                    "everything - it validates whatever's given immediately (e.g. a negative "
                    "price) and reports a problem right away. name, selling_price, AND category "
                    "are all required - category has no decline option, every product must be "
                    "classified, matching the manual Add Product form's own required category "
                    "field. description, reorder_level, and an optional supplier link are "
                    "optional data-wise, but you must still explicitly ask the user about each "
                    "rather than silently skipping them, one at a time - while anything required "
                    "is missing, or an optional field hasn't been given or explicitly declined "
                    "yet, this returns a status of 'incomplete' plus missing_fields - ask for the "
                    "next item in it. For category, resolve by category_name against the real "
                    "category list (ambiguous matches return candidates - ask which one) - keep "
                    "asking until you have one, there is no way to skip it. For the supplier "
                    "link, both supplier_name and supplier_cost_price are needed together if the "
                    "user wants one at all - ask something like \"Do you want to link this to a "
                    "supplier now, and if so which one and at what cost price? (or skip for "
                    "now)\"; if they decline, use supplier_not_specified=true. supplier_cost_price "
                    "must always be a fresh answer the user just gave for this exact supplier - "
                    "see that field's own description for why this matters. Do NOT ask about or "
                    "accept a starting stock_quantity - stock is never set through conversation, "
                    "it defaults to 0 and only ever changes afterward via a Purchase Order "
                    "(receiving) or a sale; if the user brings up starting stock, tell them it "
                    "starts at 0 and explain they can receive a Purchase Order for it once the "
                    "product exists. Once everything required is present and every optional "
                    "field has been given or explicitly declined, this returns the full details "
                    "for you to present and ask the user to confirm, then stop - never call "
                    "create_product in the same reply as this tool. Once the product is actually "
                    "created (see create_product's own next_step), you'll be prompted to follow "
                    "up about bulk/tiered pricing - that's a separate step after creation, not "
                    "part of this one."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "description": "The product's name."},
                            "selling_price": {
                                "type": "number",
                                "description": "The product's selling price - required, must be non-negative.",
                            },
                            "description": {
                                "type": "string",
                                "description": "A short description, once the user has answered whether they want one.",
                            },
                            "description_not_specified": {
                                "type": "boolean",
                                "description": "Set true once the user has been asked about a description and explicitly declined. Do not set this just because it hasn't come up yet - ask first.",
                            },
                            "category_name": {
                                "type": "string",
                                "description": "The category name, or part of it - required, every product must have one. Resolve against the real category list; ask which one if ambiguous.",
                            },
                            "reorder_level": {
                                "type": "integer",
                                "description": "Stock level at or below which this product is considered low-stock, once the user has answered - non-negative.",
                            },
                            "reorder_level_not_specified": {
                                "type": "boolean",
                                "description": "Set true once the user has been asked about a reorder level and explicitly declined (defaults to 0). Do not set this just because it hasn't come up yet - ask first.",
                            },
                            "supplier_name": {
                                "type": "string",
                                "description": "The supplier's name, or part of it, if the user wants to link one - only meaningful together with supplier_cost_price.",
                            },
                            "supplier_cost_price": {
                                "type": "number",
                                "description": "The cost price from that supplier - required together with supplier_name, must be a positive number. This must be a brand new answer the user just gave specifically for THIS supplier in THIS conversation turn - never reuse, copy, or infer it from any other supplier's price, even one you saw earlier in this same conversation (e.g. a different supplier already linked to this product, or a price mentioned for an unrelated product). Every supplier link has its own independent cost that has nothing to do with any other supplier's cost, even by coincidence. If you don't have an explicit number the user just stated for this exact supplier, ask for it before calling this tool - do not guess or default it.",
                            },
                            "supplier_not_specified": {
                                "type": "boolean",
                                "description": "Set true once the user has been asked about linking a supplier and explicitly declined. Do not set this just because it hasn't come up yet - ask first.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": CREATE_PRODUCT_TOOL_NAME,
                "description": (
                    "Step 2 of creating a product - the actual write action that changes real "
                    "data. Takes no input - it records exactly what was already validated and "
                    "presented by propose_create_product (including linking the supplier, if "
                    "one was given). Only call this after propose_create_product has been "
                    "called in an earlier reply AND the user has since explicitly confirmed in "
                    "a later message. Calling it without a matching prior confirmed proposal "
                    "will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_EDIT_PRODUCT_TOOL_NAME,
                "description": (
                    "Step 1 of editing an existing product. Read-only. Identify the product "
                    "with product_id if known, otherwise product_name (fuzzy match - if more "
                    "than one matches, this returns the candidates; ask the user which one they "
                    "mean rather than guessing). Give only the field(s) that are actually "
                    "changing - a field you don't include is left exactly as it is. To link or "
                    "re-price a supplier, give supplier_name and supplier_cost_price together "
                    "(creates the link if it doesn't exist yet, otherwise updates its cost) - the "
                    "response's supplier_change.already_linked tells you which happened, and it "
                    "must be presented to the user accurately as either \"linking a new supplier\" "
                    "or \"updating this supplier's price\", never the other one, regardless of "
                    "which word the user themselves used to ask for it. "
                    "stock_quantity can NEVER be changed here, under any circumstances - if the "
                    "user asks to correct or set stock directly, refuse and explain that stock "
                    "only changes via a Purchase Order (receiving) or a sale, never a direct "
                    "edit; do not even attempt to pass stock_quantity to this tool, it will be "
                    "rejected. Returns a before -> after diff for each changed field for you to "
                    "present, then ask the user to confirm - never call edit_product in the same "
                    "reply as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "product_id": {
                                "type": "integer",
                                "description": "The product's numeric ID, if known.",
                            },
                            "product_name": {
                                "type": "string",
                                "description": "The product's name, or part of it - used when the ID isn't known.",
                            },
                            "name": {"type": "string", "description": "New name, only if it's changing."},
                            "description": {
                                "type": "string",
                                "description": "New description, only if it's changing.",
                            },
                            "category_name": {
                                "type": "string",
                                "description": "New category name, only if it's changing.",
                            },
                            "selling_price": {
                                "type": "number",
                                "description": "New selling price, only if it's changing.",
                            },
                            "reorder_level": {
                                "type": "integer",
                                "description": "New reorder level, only if it's changing.",
                            },
                            "supplier_name": {
                                "type": "string",
                                "description": "Supplier to link or re-price - only meaningful together with supplier_cost_price.",
                            },
                            "supplier_cost_price": {
                                "type": "number",
                                "description": "Cost price for that supplier - required together with supplier_name, must be a positive number. This must be a brand new answer the user just gave specifically for THIS supplier in THIS conversation turn - never reuse, copy, or infer it from any other supplier already linked to this product, or from any price mentioned earlier in the conversation for a different supplier or product. This is true whether you're linking a new supplier or re-pricing an existing one - the response's supplier_change.before_cost_price tells you which case it is (null means brand new), but either way the after price must come directly from the user, never assumed. If you don't have an explicit number the user just stated for this exact supplier, ask for it before calling this tool.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": EDIT_PRODUCT_TOOL_NAME,
                "description": (
                    "Step 2 of editing a product - the actual write action that changes real "
                    "data. Takes no input - it applies exactly the change(s) already validated "
                    "and presented by propose_edit_product. Only call this after "
                    "propose_edit_product has been called in an earlier reply AND the user has "
                    "since explicitly confirmed in a later message. Calling it without a "
                    "matching prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_DELETE_PRODUCT_TOOL_NAME,
                "description": (
                    "Step 1 of deleting a product. Read-only - does not change any data. "
                    "Identify the product with product_id if known, otherwise product_name "
                    "(fuzzy match - if more than one matches, this returns the candidates; ask "
                    "the user which one they mean). If the product still has sales, stock "
                    "movement, or purchase order history, this refuses immediately and explains "
                    "why - a product with any such history can never be deleted through this "
                    "tool, tell the user plainly instead of retrying. Otherwise, returns the "
                    "product's details for you to present and ask the user to confirm deletion - "
                    "never call delete_product in the same reply as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "product_id": {
                                "type": "integer",
                                "description": "The product's numeric ID, if known.",
                            },
                            "product_name": {
                                "type": "string",
                                "description": "The product's name, or part of it - used when the ID isn't known.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": DELETE_PRODUCT_TOOL_NAME,
                "description": (
                    "Step 2 of deleting a product - the actual write action that permanently "
                    "removes it. Takes no input. Only call this after propose_delete_product has "
                    "been called for this exact product in an earlier reply AND the user has "
                    "since explicitly confirmed in a later message. Calling it without a "
                    "matching prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_CREATE_SERVICE_TOOL_NAME,
                "description": (
                    "Step 1 of creating a service (e.g. installation, gift wrapping - something "
                    "attachable to a sale line, not physical stock). Read-only - does not change "
                    "any data. Call this as soon as you have any of name/price - it validates "
                    "whatever's given immediately (e.g. a negative price) and reports a problem "
                    "right away. name and price are required. description is optional data-wise, "
                    "but you must still explicitly ask the user whether they want one rather than "
                    "silently skipping it - while name/price are missing, or description hasn't "
                    "been given or explicitly declined yet, this returns a status of 'incomplete' "
                    "plus missing_fields - ask for the next item in it. Once everything required "
                    "is present and description has been either given or explicitly declined "
                    "(description_not_specified=true), this returns the full details for you to "
                    "present and ask the user to confirm, then stop - never call create_service "
                    "in the same reply as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "description": "The service's name."},
                            "price": {
                                "type": "number",
                                "description": "The service's price - required, must be non-negative.",
                            },
                            "description": {
                                "type": "string",
                                "description": "A short description, once the user has answered whether they want one.",
                            },
                            "description_not_specified": {
                                "type": "boolean",
                                "description": "Set true once the user has been asked about a description and explicitly declined. Do not set this just because it hasn't come up yet - ask first.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": CREATE_SERVICE_TOOL_NAME,
                "description": (
                    "Step 2 of creating a service - the actual write action that changes real "
                    "data. Takes no input - it records exactly what was already validated and "
                    "presented by propose_create_service. Only call this after "
                    "propose_create_service has been called in an earlier reply AND the user "
                    "has since explicitly confirmed in a later message. Calling it without a "
                    "matching prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_EDIT_SERVICE_TOOL_NAME,
                "description": (
                    "Step 1 of editing an existing service. Read-only. Identify the service with "
                    "service_id if known, otherwise service_name (fuzzy match - if more than one "
                    "matches, this returns the candidates; ask the user which one they mean "
                    "rather than guessing). Give only the field(s) that are actually changing - a "
                    "field you don't include is left exactly as it is. Returns a before -> after "
                    "diff for each changed field for you to present, then ask the user to "
                    "confirm - never call edit_service in the same reply as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "service_id": {
                                "type": "integer",
                                "description": "The service's numeric ID, if known.",
                            },
                            "service_name": {
                                "type": "string",
                                "description": "The service's name, or part of it - used when the ID isn't known.",
                            },
                            "name": {"type": "string", "description": "New name, only if it's changing."},
                            "description": {
                                "type": "string",
                                "description": "New description, only if it's changing.",
                            },
                            "price": {"type": "number", "description": "New price, only if it's changing."},
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": EDIT_SERVICE_TOOL_NAME,
                "description": (
                    "Step 2 of editing a service - the actual write action that changes real "
                    "data. Takes no input - it applies exactly the change(s) already validated "
                    "and presented by propose_edit_service. Only call this after "
                    "propose_edit_service has been called in an earlier reply AND the user has "
                    "since explicitly confirmed in a later message. Calling it without a "
                    "matching prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_DELETE_SERVICE_TOOL_NAME,
                "description": (
                    "Step 1 of deleting a service. Read-only - does not change any data. "
                    "Identify the service with service_id if known, otherwise service_name "
                    "(fuzzy match - if more than one matches, this returns the candidates; ask "
                    "the user which one they mean). If the service still has sale line items on "
                    "record, this refuses immediately and explains why - a service with sales "
                    "history can never be deleted through this tool, tell the user plainly "
                    "instead of retrying. Otherwise, returns the service's details for you to "
                    "present and ask the user to confirm deletion - never call delete_service in "
                    "the same reply as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "service_id": {
                                "type": "integer",
                                "description": "The service's numeric ID, if known.",
                            },
                            "service_name": {
                                "type": "string",
                                "description": "The service's name, or part of it - used when the ID isn't known.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": DELETE_SERVICE_TOOL_NAME,
                "description": (
                    "Step 2 of deleting a service - the actual write action that permanently "
                    "removes it. Takes no input. Only call this after propose_delete_service has "
                    "been called for this exact service in an earlier reply AND the user has "
                    "since explicitly confirmed in a later message. Calling it without a "
                    "matching prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_ADD_PRICE_TIER_TOOL_NAME,
                "description": (
                    "Step 1 of adding a bulk/tiered price to a product (e.g. 'buy 10 or more, "
                    "pay RM 8 each instead of RM 10'). Read-only - does not change any data. This is "
                    "a natural follow-up you offer after create_product succeeds (see its own "
                    "next_step) - never bring it up mid-creation, and never require it. Identify "
                    "the product with product_id if known, otherwise product_name (fuzzy match - "
                    "if more than one matches, this returns the candidates; ask the user which "
                    "one they mean). min_quantity (the threshold quantity) and unit_price (the "
                    "per-unit price at that threshold) are both required - call this as soon as "
                    "you have either, it validates immediately (e.g. a duplicate threshold for "
                    "this product) and reports a problem right away. While either is missing, "
                    "this returns a status of 'incomplete' plus missing_fields - ask for the "
                    "next one. Once both are present and valid, this returns the tier for you to "
                    "present and ask the user to confirm, then stop - never call add_price_tier "
                    "in the same reply as this tool. Call this again (a fresh propose/confirm "
                    "each time) for each additional tier the user wants."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "product_id": {
                                "type": "integer",
                                "description": "The product's numeric ID, if known.",
                            },
                            "product_name": {
                                "type": "string",
                                "description": "The product's name, or part of it - used when the ID isn't known.",
                            },
                            "min_quantity": {
                                "type": "integer",
                                "description": "The quantity threshold this tier's price applies at or above - a positive whole number.",
                            },
                            "unit_price": {
                                "type": "number",
                                "description": "The per-unit price at that threshold - a positive number.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": ADD_PRICE_TIER_TOOL_NAME,
                "description": (
                    "Step 2 of adding a price tier - the actual write action that changes real "
                    "data. Takes no input - it records exactly what was already validated and "
                    "presented by propose_add_price_tier. Only call this after "
                    "propose_add_price_tier has been called in an earlier reply AND the user has "
                    "since explicitly confirmed in a later message. Calling it without a "
                    "matching prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_CREATE_PO_TOOL_NAME,
                "description": (
                    "Step 1 of creating a purchase order (ordering stock). Read-only - does not "
                    "change any data. This tool is STATEFUL across your calls within one order: "
                    "everything you've already given it (items, notes) is remembered "
                    "server-side, so on each call you only need to describe what's NEW or "
                    "CHANGED - never re-send fields you already gave earlier. This is "
                    "PRODUCT-FIRST, not supplier-first: there is nothing to ask about a supplier "
                    "up front. Just name products and quantities - each one automatically "
                    "resolves to whichever of its linked suppliers is CHEAPEST, with unit cost "
                    "sourced from that supplier's own product-cost link (never something you ask "
                    "the user for or make up yourself), matching the manual Create Purchase "
                    "Order form exactly. If a product has no supplier linked at all, this tool "
                    "refuses it outright - it needs to be linked from the Products page first. "
                    "A purchase order can still only go to ONE supplier in the end - if the "
                    "items you've named resolve to more than one, this returns status "
                    "'supplier_conflict' with items_by_supplier showing the split; do not "
                    "proceed to confirm when you see this. Resolve it by either naming one "
                    "supplier to use for everything (supplier_name alone, no items needed - "
                    "re-resolves the whole order against it) or dropping the conflicting item(s) "
                    "via remove_items to split into a separate order later (reset=true) - see "
                    "the conflict response's own next_step for exact guidance, and relay the "
                    "situation to the user rather than picking a supplier yourself. While "
                    "anything required is still missing, this returns a status of 'incomplete' "
                    "plus missing_fields (and a confirmed_so_far of the full accumulated state, "
                    "not just what you sent this call) - ask only for the next thing in "
                    "missing_fields, one at a time. notes is required to be asked about (not "
                    "silently skipped) even though the data itself is optional - ask whether "
                    "they want any, or accept notes_not_specified=true. Set reset=true only if "
                    "the user explicitly wants to abandon this order and start a completely "
                    "different one from scratch. Once everything is present, valid, and "
                    "conflict-free, this returns the full order preview (supplier, every item "
                    "with quantity/unit cost, total cost, notes) - present every field of it, "
                    "then ask the user to confirm and stop - never call create_purchase_order in "
                    "the same reply as this tool."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "items": {
                                "type": "array",
                                "description": "New or changed line items only - a product and its quantity. Omit entirely if nothing about the items is new this call.",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "product_id": {
                                            "type": "integer",
                                            "description": "The product's numeric ID, if the user gave one - preferred over product_name when known. Must have at least one supplier linked to it.",
                                        },
                                        "product_name": {
                                            "type": "string",
                                            "description": "The product's name, or part of it - used when product_id isn't known. Must have at least one supplier linked to it.",
                                        },
                                        "quantity": {
                                            "type": "integer",
                                            "description": "Quantity to order for this line.",
                                        },
                                    },
                                    "required": ["quantity"],
                                },
                            },
                            "supplier_name": {
                                "type": "string",
                                "description": "Optional - only needed to override the auto-suggested cheapest supplier, e.g. the user prefers a specific one, or to resolve a supplier_conflict by naming the one supplier to use for the whole order. Re-applies to every item currently in the order, not just ones named this call; falls back to that item's own cheapest option if this supplier doesn't actually carry it.",
                            },
                            "remove_items": {
                                "type": "array",
                                "description": "Product name(s) or numeric ID(s) (as strings, e.g. \"15\") to drop from the order entirely - e.g. to resolve a supplier_conflict by splitting them into a separate order instead.",
                                "items": {"type": "string"},
                            },
                            "notes": {
                                "type": "string",
                                "description": "Any notes for this order, once the user has answered whether they want to add any.",
                            },
                            "notes_not_specified": {
                                "type": "boolean",
                                "description": "Set true once the user has been asked about notes and explicitly declined. Do not set this just because it hasn't come up yet - ask first.",
                            },
                            "reset": {
                                "type": "boolean",
                                "description": "Set true to discard everything accumulated so far and start this order over from scratch - only when the user explicitly wants that.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": CREATE_PO_TOOL_NAME,
                "description": (
                    "Step 2 of creating a purchase order - the actual write action that changes "
                    "real data. Takes no input - it records exactly what was already validated "
                    "and presented by propose_create_purchase_order, re-checked fresh in case a "
                    "product's supplier cost-link changed since the proposal. Only call this "
                    "after propose_create_purchase_order has been called in an earlier reply AND "
                    "the user has since explicitly confirmed in a later message. Calling it "
                    "without a matching prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_MARK_PO_PAID_TOOL_NAME,
                "description": (
                    "Step 1 of marking a purchase order as paid (recording that the supplier "
                    "has been paid). Read-only - does not change any data. Look up a purchase "
                    "order by its numeric ID and return its details (supplier, total, order "
                    "status, payment status) so you can present them to the user. Marking a PO "
                    "paid means money actually changed hands, so - exactly like marking a sale "
                    "paid - you must also gather HOW it was paid before this is ready to "
                    "confirm: call this tool again once you have payment_method (and "
                    "payment_reference if that method needs one) to complete the proposal. "
                    "Cash is never a valid payment_method here - only card, cheque, or bank "
                    "transfer, unlike marking a sale paid which also allows cash. Only once the "
                    "response has no missing_fields should you present the full details "
                    "(including payment method/reference) to the user and ask them to confirm - "
                    "never call mark_po_paid in the same reply as this tool. If you don't know "
                    "which order the user means, use check_purchase_orders or check_po_payments "
                    "to find candidates first - do not guess a po_id."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "po_id": {
                                "type": "integer",
                                "description": "The numeric ID of the purchase order to mark as paid.",
                            },
                            "payment_method": {
                                "type": "string",
                                "enum": ["card", "cheque", "bank_transfer"],
                                "description": "How the supplier was paid, once the user has said. Required to complete the proposal - ask if not yet known. Never cash - that's not a valid option for a purchase order.",
                            },
                            "payment_reference": {
                                "type": "string",
                                "description": "Structured proof/traceability for how it was paid, once payment_method is known - same rules as marking a sale paid: card needs exactly the last 4 digits (4 digits only), cheque needs the cheque number, bank_transfer needs the transaction/reference number. Required for all three of this tool's payment methods (unlike a sale, where cash makes it optional) - ask for it explicitly right after the user states the payment method.",
                            },
                        },
                        "required": ["po_id"],
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": MARK_PO_PAID_TOOL_NAME,
                "description": (
                    "Step 2 of marking a purchase order as paid - this is the actual write "
                    "action that changes real data. Only call this after propose_mark_po_paid "
                    "has returned a COMPLETE proposal (no missing_fields, payment_method already "
                    "resolved) for this exact po_id in an earlier reply AND the user has since "
                    "explicitly confirmed in a later message (e.g. 'yes', 'confirm', 'do it'). "
                    "The payment method/reference already gathered by propose_mark_po_paid are "
                    "what gets recorded - you don't need to (and can't) pass them again here. "
                    "Calling this without a matching prior confirmed proposal will be rejected. "
                    "If the user's confirmation is ambiguous, or they decline or change their "
                    "mind, do not call this tool at all."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "po_id": {
                                "type": "integer",
                                "description": "The numeric ID of the purchase order to mark as paid - must match the po_id already proposed and confirmed.",
                            },
                        },
                        "required": ["po_id"],
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": GET_DATETIME_TOOL_NAME,
                "description": (
                    "Get the current date and time (UTC). Use this to resolve a relative date "
                    "or period within a business question or action - a due-date preset, "
                    "'this week'/'last month' for a sales/expenses/purchase-order lookup, or "
                    "confirming today's date for an expense_date - rather than guessing. Not "
                    "for answering a standalone 'what time is it' out of curiosity; that's "
                    "outside what this assistant handles."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_CREATE_USER_TOOL_NAME,
                "description": (
                    "Step 1 of creating a new employee user account. Owner-only - if the caller "
                    "isn't business_owner, this reports that plainly instead of a proposal. "
                    "Read-only - does not change any data. Call this as soon as you have ANY of "
                    "the fields, not only once you have all of them - it validates whatever's "
                    "given right away (e.g. a malformed email, or one already in use) and tells "
                    "you what's still missing via a status of 'incomplete' plus a missing_fields "
                    "list. Ask about name, email, and role individually. role must be one of "
                    "sales_manager, inventory_manager, or financial_analyst - never "
                    "business_owner, there can only ever be one. For password, ask whether they "
                    "want to set a specific temporary password themselves or have you generate a "
                    "secure one - pass password for the former, or password_not_specified=true "
                    "for the latter; either way a password always ends up set, this only decides "
                    "who picks it. Once every field is present and valid, this returns the full "
                    "account preview for you to present and ask the user to confirm, then stop - "
                    "never call create_user in the same reply as this tool. If a password was "
                    "generated (password_generated=true in the response), you MUST show the "
                    "user the exact temporary_password value now and mention it's the only time "
                    "it will be shown - never invent or guess a password value yourself."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "description": "The new employee's full name."},
                            "email": {"type": "string", "description": "The new employee's email address - must be unique."},
                            "role": {
                                "type": "string",
                                "enum": list(USER_ASSIGNABLE_ROLES),
                                "description": "The new account's role. Required - ask which of the three it should be.",
                            },
                            "password": {
                                "type": "string",
                                "description": "A specific temporary password the user wants to set, at least 8 characters - only if they said they want to choose one themselves.",
                            },
                            "password_not_specified": {
                                "type": "boolean",
                                "description": "Set true once the user has said to just generate a secure temporary password for them, rather than choosing one themselves.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": CREATE_USER_TOOL_NAME,
                "description": (
                    "Step 2 of creating a user account - the actual write action that changes "
                    "real data. Takes no input - it records exactly what was already validated "
                    "and presented by propose_create_user, re-checked fresh in case the email was "
                    "taken by someone else since the proposal. Only call this after "
                    "propose_create_user has been called in an earlier reply AND the user has "
                    "since explicitly confirmed in a later message. Calling it without a matching "
                    "prior confirmed proposal will be rejected."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": PROPOSE_EDIT_USER_TOOL_NAME,
                "description": (
                    "Step 1 of editing an existing employee's account - changing their role, "
                    "deactivating or reactivating their access, and/or resetting their password. "
                    "Owner-only, and the business owner's own account can never be edited here. "
                    "Read-only - does not change any data. Identify the account with user_id if "
                    "known, otherwise user_email (exact) or user_name (fuzzy match - if more than "
                    "one matches, this returns the candidates; ask the user which one they mean "
                    "rather than guessing). Give only whichever of role / set_active / "
                    "reset_password actually applies - any combination is fine in one call (e.g. "
                    "changing role AND deactivating at once), but at least one is required. There "
                    "is no delete_user tool - deactivating (set_active=false) is the only way to "
                    "remove someone's access; their history is preserved, never erased. Returns a "
                    "before -> after diff for each changed field for you to present, then ask the "
                    "user to confirm - never call edit_user in the same reply as this tool. If "
                    "reset_password is set, mention a new temporary password will be generated "
                    "and shown once they confirm - never invent what it'll be ahead of time."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "user_id": {"type": "integer", "description": "The account's numeric ID, if known."},
                            "user_email": {
                                "type": "string",
                                "description": "The account's exact email address, if known - used when user_id isn't known.",
                            },
                            "user_name": {
                                "type": "string",
                                "description": "The account holder's name, or part of it - used when neither user_id nor user_email is known.",
                            },
                            "role": {
                                "type": "string",
                                "enum": list(USER_ASSIGNABLE_ROLES),
                                "description": "The account's new role, only if it's changing.",
                            },
                            "set_active": {
                                "type": "boolean",
                                "description": "true to (re)activate the account, false to deactivate it - only if this is changing.",
                            },
                            "reset_password": {
                                "type": "boolean",
                                "description": "Set true to generate a new temporary password for this account, invalidating their old one.",
                            },
                        },
                        "required": ["user_id"],
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": EDIT_USER_TOOL_NAME,
                "description": (
                    "Step 2 of editing a user account - the actual write action that changes real "
                    "data. Takes no input - it applies exactly the change(s) already validated and "
                    "presented by propose_edit_user. Only call this after propose_edit_user has "
                    "been called in an earlier reply AND the user has since explicitly confirmed "
                    "in a later message. Calling it without a matching prior confirmed proposal "
                    "will be rejected. If a password was reset, the response's temporary_password "
                    "MUST be shown to the user now, exactly as returned - it will never be shown "
                    "again after this."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": CHECK_ACTIVITY_LOG_TOOL_NAME,
                "description": (
                    "Look up entries from the audit trail of actions taken across the whole "
                    "business (sales created, products edited, users deactivated, AI-driven "
                    "changes, etc.) - owner-only, matching the real Activity Log page. Filter by "
                    "user (user_id or user_name), action (partial match against the internal "
                    "action name, e.g. 'sale' or 'deactivated'), source ('manual' for actions "
                    "taken directly in the app, 'ai' for actions taken through you), and/or a "
                    "date range. Returns a matched_count (the true total), a returned_count (how "
                    "many rows are included below the cap), and a list of the most recent "
                    "matching entries with who did what and when. Each entry's timestamp is "
                    "already converted to the business's local time (the same clock time the "
                    "Activity Log page itself shows) - state it exactly as given, never label it "
                    "UTC or convert it yourself. Read-only."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "user_id": {"type": "integer", "description": "Only include entries by this user, by numeric ID."},
                            "user_name": {
                                "type": "string",
                                "description": "Only include entries by this user, by name or part of it - used when user_id isn't known. If more than one user matches, this returns the candidates instead of guessing.",
                            },
                            "action": {
                                "type": "string",
                                "description": "Only include entries whose action contains this text (e.g. 'sale', 'deactivated', 'created') - partial, case-insensitive match.",
                            },
                            "source": {
                                "type": "string",
                                "enum": ["manual", "ai"],
                                "description": "Only include entries from this source - 'manual' for actions taken directly in the app, 'ai' for actions taken through you.",
                            },
                            "date_from": {
                                "type": "string",
                                "description": "Only include entries on or after this date, format YYYY-MM-DD. Compute this yourself from the current date for relative periods like 'this week' - use get_current_datetime if needed.",
                            },
                            "date_to": {
                                "type": "string",
                                "description": "Only include entries on or before this date, format YYYY-MM-DD.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": CHECK_BUSINESS_SUMMARY_TOOL_NAME,
                "description": (
                    "Get an aggregate business-health snapshot over a date range - the same "
                    "figures the Reports page shows: net revenue, cost of goods sold, total "
                    "expenses, gross profit, net profit, total discount given, number of sales, "
                    "top 5 products by revenue and by units sold, top 5 customers by revenue, and "
                    "a returns summary (total returns, total refunded, refunded as a percentage of "
                    "gross revenue). Revenue is already net of returns recorded in the same range; "
                    "cost of goods sold is not reduced by returns (returned stock is never restored "
                    "to inventory, so that cost was genuinely incurred). Use this whenever the user "
                    "asks an open-ended question about how the business is doing, what to focus "
                    "on, or whether there are any concerns - don't just recite the numbers back, "
                    "give real analysis grounded in them (e.g. which products are underperforming, "
                    "whether expenses look high relative to revenue, whether returns are unusually "
                    "high) the way an analyst reviewing them would, while staying honest that you're "
                    "reading patterns in the numbers, not asserting causes you can't actually see. "
                    "If date_from/date_to are omitted, defaults to the current calendar month to "
                    "date. Read-only, open to every role (same as the Reports page itself)."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "date_from": {
                                "type": "string",
                                "description": "Start of the period, format YYYY-MM-DD. Omit together with date_to to default to this month so far. Compute relative periods ('last month', 'this quarter') yourself - use get_current_datetime if needed.",
                            },
                            "date_to": {
                                "type": "string",
                                "description": "End of the period (inclusive), format YYYY-MM-DD. Must be given together with date_from, never alone.",
                            },
                        },
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": CHECK_LOW_STOCK_TOOL_NAME,
                "description": (
                    "List every product currently at or below its reorder level - the same set "
                    "the Dashboard's 'Low stock' figure and Reports' Inventory report are based "
                    "on. Returns a matched_count (the true total) and a list of the lowest-stock "
                    "products first, each with its current stock and reorder level. Use this for "
                    "'what's low on stock' / 'what needs reordering' questions, or as a quick "
                    "health check. Read-only."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": CHECK_AGING_REPORT_TOOL_NAME,
                "description": (
                    "Accounts-receivable aging: every currently-unpaid sale, bucketed by how "
                    "many days past its due_date it is - the same data as Reports' Receivables "
                    "section. Returns overall_total_owed, overall_count, and a list of buckets "
                    "(not yet due, 0-30 / 31-60 / 61-90 / 90+ days overdue), each with its own "
                    "total_owed, count, and the individual sales in it (sale_id, customer_name, "
                    "amount_owed, due_date, days_overdue - amount_owed already accounts for any "
                    "returns against that sale, so it's what's actually still owed, not the "
                    "original sale total). Use this for 'who owes us money', 'what's overdue', "
                    "'what's overdue by more than 30 days', or similar accounts-receivable "
                    "questions - filter/summarize the returned buckets yourself rather than "
                    "asking a differently-shaped question of check_sales. Read-only."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
        {
            "toolSpec": {
                "name": CHECK_PO_PAYMENTS_TOOL_NAME,
                "description": (
                    "Accounts-payable: every currently-unpaid, non-cancelled purchase order, "
                    "bucketed by how many days since it was ordered - the same data as Reports' "
                    "Payables section. A purchase order has no due_date field (no payment-terms "
                    "concept exists in this business), so this buckets by days-since-order_date "
                    "instead of days-overdue. Returns overall_total_owed, overall_count, and a "
                    "list of buckets (0-30 / 31-60 / 61-90 / 90+ days), each with its own "
                    "total_owed, count, and the individual orders in it (po_id, supplier_name, "
                    "amount_owed, order_date, days_outstanding). Use this for 'who do we owe "
                    "money to', 'what purchase orders are unpaid', 'what haven't we paid "
                    "suppliers for yet', or similar accounts-payable questions - filter/"
                    "summarize the returned buckets yourself rather than asking a differently-"
                    "shaped question of check_purchase_orders. Entirely separate from "
                    "check_aging_report above - that one is accounts receivable (money owed TO "
                    "the business by customers), this one is accounts payable (money the "
                    "business owes suppliers); never mix the two up or combine their totals. "
                    "Read-only."
                ),
                "inputSchema": {"json": {"type": "object", "properties": {}}},
            }
        },
    ]
}


def _parse_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def _find_product_by_name(name):
    """Resolve a product by fuzzy name match. Returns (product, error) -
    exactly one of the two is None. Shared by _check_product_stock and the
    create_sale line-item resolver below, so both give the same
    disambiguation behavior for an ambiguous name.
    """
    like = f"%{name}%"
    matches = Product.query.filter(Product.name.ilike(like)).order_by(Product.name).limit(10).all()
    if not matches:
        return None, {"error": f"No product found matching '{name}'."}
    if len(matches) > 1:
        exact = [p for p in matches if p.name.lower() == name.lower()]
        if len(exact) == 1:
            return exact[0], None
        return None, {
            "error": f"Multiple products match '{name}'. Ask the user which one they mean, or look it up by ID.",
            "matches": [{"id": p.id, "name": p.name} for p in matches],
        }
    return matches[0], None


def _find_service_by_name(name):
    """Same as _find_product_by_name, for services - used by the create_sale
    line-item resolver below.
    """
    like = f"%{name}%"
    matches = Service.query.filter(Service.name.ilike(like)).order_by(Service.name).limit(10).all()
    if not matches:
        return None, {"error": f"No service found matching '{name}'."}
    if len(matches) > 1:
        exact = [s for s in matches if s.name.lower() == name.lower()]
        if len(exact) == 1:
            return exact[0], None
        return None, {
            "error": f"Multiple services match '{name}'. Ask the user which one they mean, or look it up by ID.",
            "matches": [{"id": s.id, "name": s.name} for s in matches],
        }
    return matches[0], None


def _find_product_by_id_or_name(product_id, product_name):
    """Resolve a product by numeric ID (preferred, when given) or fuzzy
    name match - shared by the create_sale and create_purchase_order
    line-item resolvers below, so a user referencing a product by its
    numeric ID ("product 15", or just "15") resolves as reliably as by
    name. Returns (product, error) - exactly one is None.
    """
    if product_id is not None:
        try:
            product_id = int(product_id)
        except (TypeError, ValueError):
            return None, {"error": f"product_id must be a number, got {product_id!r}."}
        product = Product.query.get(product_id)
        if not product:
            return None, {"error": f"No product found with id {product_id}."}
        return product, None
    return _find_product_by_name((product_name or "").strip())


def _find_service_by_id_or_name(service_id, service_name):
    """Same as _find_product_by_id_or_name, for services."""
    if service_id is not None:
        try:
            service_id = int(service_id)
        except (TypeError, ValueError):
            return None, {"error": f"service_id must be a number, got {service_id!r}."}
        service = Service.query.get(service_id)
        if not service:
            return None, {"error": f"No service found with id {service_id}."}
        return service, None
    return _find_service_by_name((service_name or "").strip())


def _find_customer_by_name(name):
    """Same as _find_product_by_name, for customers - used by the
    create_sale customer resolver below.
    """
    like = f"%{name}%"
    matches = Customer.query.filter(Customer.name.ilike(like)).order_by(Customer.name).limit(10).all()
    if not matches:
        return None, {"error": f"No customer found matching '{name}'. For a walk-in sale, omit customer_name entirely."}
    if len(matches) > 1:
        exact = [c for c in matches if c.name.lower() == name.lower()]
        if len(exact) == 1:
            return exact[0], None
        return None, {
            "error": f"Multiple customers match '{name}'. Ask the user which one they mean.",
            "matches": [{"id": c.id, "name": c.name} for c in matches],
        }
    return matches[0], None


def _find_category_by_name(name):
    """Same as _find_product_by_name, for categories - used by the
    edit/delete category tools below.
    """
    like = f"%{name}%"
    matches = Category.query.filter(Category.name.ilike(like)).order_by(Category.name).limit(10).all()
    if not matches:
        return None, {"error": f"No category found matching '{name}'."}
    if len(matches) > 1:
        exact = [c for c in matches if c.name.lower() == name.lower()]
        if len(exact) == 1:
            return exact[0], None
        return None, {
            "error": f"Multiple categories match '{name}'. Ask the user which one they mean.",
            "matches": [{"id": c.id, "name": c.name} for c in matches],
        }
    return matches[0], None


def _find_supplier_by_name(name):
    """Same as _find_product_by_name, for suppliers - used by the
    edit/delete supplier tools below.
    """
    like = f"%{name}%"
    matches = Supplier.query.filter(Supplier.name.ilike(like)).order_by(Supplier.name).limit(10).all()
    if not matches:
        return None, {"error": f"No supplier found matching '{name}'."}
    if len(matches) > 1:
        exact = [s for s in matches if s.name.lower() == name.lower()]
        if len(exact) == 1:
            return exact[0], None
        return None, {
            "error": f"Multiple suppliers match '{name}'. Ask the user which one they mean.",
            "matches": [{"id": s.id, "name": s.name} for s in matches],
        }
    return matches[0], None


def _find_sale_item_by_name(sale, name):
    """Resolve a line item within `sale` (a top-level product line, or a
    service attached to one) by fuzzy product/service name match. Returns
    (sale_item, error) - exactly one is None.

    Scoped to this one sale's own items rather than the whole catalog -
    a return always targets an already-sold line, not a product/service in
    the abstract. Deliberately always asks on 2+ matches, even if one is an
    exact match - same reasoning as _resolve_entity_by_id_or_name (a return
    is a write against a specific existing record, not a read-only lookup
    or create-time convenience resolution, so a silent wrong pick here
    would record a refund against something the customer never actually
    returned).
    """
    like = name.lower()
    matches = [
        item
        for item in sale.sale_items
        if (item.product and like in item.product.name.lower())
        or (item.service and like in item.service.name.lower())
    ]
    if not matches:
        return None, {"error": f"No line item matching '{name}' found on sale {sale.id}."}
    if len(matches) > 1:
        return None, {
            "error": f"Multiple line items on sale {sale.id} match '{name}'. Ask the user which one they mean.",
            "matches": [
                {"name": item.product.name if item.product else item.service.name, "quantity": item.quantity}
                for item in matches
            ],
        }
    return matches[0], None


def _resolve_entity_by_id_or_name(tool_input, id_field, name_field, model, label):
    """Resolve an edit/delete target by numeric id or fuzzy name match -
    shared by the Category/Supplier/Customer/Product/Service edit and
    delete propose tools below. Returns (entity, error) - exactly one is
    None, same contract as _find_product_by_name/_find_customer_by_name/
    etc. id takes priority over name when both are given, matching
    _check_product_stock's own id-then-name precedence.

    Deliberately does its own name lookup rather than delegating to
    _find_product_by_name/etc: those helpers silently pick the exact-match
    candidate when other substring matches also exist, which is fine for
    read-only lookups and create-time line-item resolution (a wrong pick
    there is at worst a preview the user still has to confirm) but not for
    a write target - silently editing the wrong record (e.g. "office
    table" matching both a real product and a similarly-named other one)
    would show an internally-consistent proposal for the wrong row with no
    chance to notice. So this always asks when 2+ names match, even if one
    of them is an exact match.
    """
    raw_id = tool_input.get(id_field)
    name = (tool_input.get(name_field) or "").strip()

    if raw_id is None and not name:
        return None, {"error": f"Provide either {id_field} or {name_field}."}

    if raw_id is not None:
        try:
            raw_id = int(raw_id)
        except (TypeError, ValueError):
            return None, {"error": f"{id_field} must be a number, got {raw_id!r}."}
        entity = model.query.get(raw_id)
        if not entity:
            return None, {"error": f"No {label} found with id {raw_id}."}
        return entity, None

    like = f"%{name}%"
    matches = model.query.filter(model.name.ilike(like)).order_by(model.name).limit(10).all()
    if not matches:
        return None, {"error": f"No {label} found matching '{name}'."}
    if len(matches) > 1:
        return None, {
            "error": f"Multiple {label}s match '{name}'. Ask the user which one they mean, or look it up by ID.",
            "matches": [{"id": m.id, "name": m.name} for m in matches],
        }
    return matches[0], None


def _check_product_stock(tool_input, user):
    # This is the same VIEW_ROLES tuple GET /api/products enforces via
    # roles_required() - the AI executes with exactly the permissions the
    # logged-in user already has via the REST API, never more. Currently
    # every role can view stock, but this check is what keeps that true if
    # VIEW_ROLES is ever narrowed, and is the pattern every other tool
    # below follows against its own route's role tuple.
    if user["role"] not in PRODUCT_VIEW_ROLES:
        return {"error": "You don't have permission to view product stock levels."}

    product_id = tool_input.get("product_id")
    product_name = (tool_input.get("product_name") or "").strip()

    if product_id is None and not product_name:
        return {"error": "Provide either product_id or product_name."}

    product = None

    if product_id is not None:
        try:
            product = Product.query.get(int(product_id))
        except (TypeError, ValueError):
            return {"error": f"product_id must be a number, got {product_id!r}."}
        if not product:
            return {"error": f"No product found with id {product_id}."}
    else:
        product, error = _find_product_by_name(product_name)
        if error:
            return error

    log_activity(
        user_id=user["id"],
        action="chatbot.check_product_stock",
        details=f"AI checked stock for product '{product.name}' (id={product.id})",
        source=ActivitySource.ai,
    )

    return {
        "id": product.id,
        "name": product.name,
        "stock_quantity": product.stock_quantity,
        "reorder_level": product.reorder_level,
        "low_stock": product.stock_quantity <= product.reorder_level,
    }


def _serialize_sale_summary(sale):
    return {
        "id": sale.id,
        "date": sale.sale_date.date().isoformat() if sale.sale_date else None,
        "customer": sale.customer.name if sale.customer else "Walk-in",
        "total_amount": float(sale.total_amount),
        "payment_status": sale.payment_status.value,
        "due_date": sale.due_date.isoformat() if sale.due_date else None,
        "channel": sale.channel.value,
    }


def _check_sales(tool_input, user):
    # Same VIEW_ROLES tuple GET /api/sales enforces - see the comment on
    # _check_product_stock above for why this matters.
    if user["role"] not in SALES_VIEW_ROLES:
        return {"error": "You don't have permission to view sales data."}

    payment_status = tool_input.get("payment_status")
    if payment_status is not None and payment_status not in ("paid", "unpaid"):
        return {"error": "payment_status must be 'paid' or 'unpaid'."}

    query = Sale.query.order_by(Sale.sale_date.desc(), Sale.id.desc())
    if payment_status:
        query = query.filter(Sale.payment_status == PaymentStatus(payment_status))

    date_from = _parse_date(tool_input.get("date_from"))
    if tool_input.get("date_from") and date_from is None:
        return {"error": "date_from must be in YYYY-MM-DD format."}
    if date_from:
        query = query.filter(Sale.sale_date >= date_from)

    date_to = _parse_date(tool_input.get("date_to"))
    if tool_input.get("date_to") and date_to is None:
        return {"error": "date_to must be in YYYY-MM-DD format."}
    if date_to:
        # Inclusive of the whole day, same convention GET /api/sales uses
        # for a bare (no time component) date_to.
        query = query.filter(Sale.sale_date < date_to + timedelta(days=1))

    matches = query.all()
    limited = matches[:MAX_LIST_RESULTS]

    log_activity(
        user_id=user["id"],
        action="chatbot.check_sales",
        details=f"AI looked up sales (payment_status={payment_status or 'any'}, {len(matches)} matched)",
        source=ActivitySource.ai,
    )

    return {
        "matched_count": len(matches),
        "returned_count": len(limited),
        "total_amount": float(sum((s.total_amount for s in matches), 0)),
        "sales": [_serialize_sale_summary(s) for s in limited],
    }


def _load_sale_draft(conversation):
    """The in-progress create_sale state accumulated so far this flow, or
    {} if there isn't one (or it's unreadable). See
    ChatConversation.pending_sale_draft.
    """
    if not conversation.pending_sale_draft:
        return {}
    try:
        return json.loads(conversation.pending_sale_draft)
    except (TypeError, ValueError):
        return {}


def _save_sale_draft(conversation, draft):
    conversation.pending_sale_draft = json.dumps(draft)
    db.session.commit()


def _merge_items_into_draft(draft_items, new_resolved_items):
    """Merges newly-resolved {product_id, quantity, services: [...]}
    items into the draft's own items list, by product first and then by
    service within that product's line. Returns a new list - doesn't
    mutate `draft_items`.

    An item/service already in the draft that isn't mentioned again in
    `new_resolved_items` is left exactly as it was; one that IS mentioned
    again has its quantity updated. This is what lets a service chosen on
    one turn survive a later turn that's really about something else
    entirely (e.g. payment_status) and doesn't happen to repeat it - the
    model only ever needs to describe what's *new*, not reconstruct the
    whole sale from scratch on every call.
    """
    merged = [dict(item, services=list(item.get("services", []))) for item in draft_items]
    by_product = {item["product_id"]: item for item in merged}

    for new_item in new_resolved_items:
        product_id = new_item["product_id"]
        existing = by_product.get(product_id)
        if existing is None:
            existing = {"product_id": product_id, "quantity": new_item["quantity"], "services": []}
            merged.append(existing)
            by_product[product_id] = existing
        else:
            existing["quantity"] = new_item["quantity"]

        existing_services_by_id = {s["service_id"]: s for s in existing["services"]}
        for new_service in new_item.get("services", []):
            service_id = new_service["service_id"]
            if service_id in existing_services_by_id:
                existing_services_by_id[service_id]["quantity"] = new_service["quantity"]
            else:
                entry = {"service_id": service_id, "quantity": new_service["quantity"]}
                existing["services"].append(entry)
                existing_services_by_id[service_id] = entry

    return merged


def _pending_action_key(tool_name, **params):
    """Normalized JSON string identifying one specific pending write action.

    sort_keys=True so the comparison in _mark_sale_as_paid doesn't depend
    on dict insertion order matching between where a key is written
    (_propose_mark_sale_paid) and where it's checked.
    """
    return json.dumps({"tool": tool_name, **params}, sort_keys=True)


# --- Duplicate-write safety net --------------------------------------------
#
# Two independent layers guard against a write happening more than once for
# what the user experiences as a single request:
#
# Layer 1 (_pending_action_still_live): every write handler below checks
# pending_action_at_turn_start - a snapshot frozen once before this turn's
# tool-iteration loop even starts (see routes/chatbot.py's generate()) - to
# confirm a propose_* tool actually set up this exact action in an earlier
# turn. That snapshot alone never changes for the rest of this turn, even
# though the handler nulls out the *live* conversation.pending_action the
# first time it runs. So if the same write tool gets called more than once
# within one turn (a duplicated tool-use block, model confusion, anything),
# every call still passes that check and would otherwise repeat the write.
# _pending_action_still_live closes that gap by also requiring the live
# value to still match at the moment of execution - true only for the
# first call this turn, since any earlier call already cleared it.
#
# Layer 2 (_recent_duplicate_create / _recent_duplicate_sale): even with
# Layer 1 in place, a turn that fails outright (hits MAX_TOOL_ITERATIONS or
# a BedrockError) never gets a chat_messages row persisted for it (see
# routes/chatbot.py), so the model has no memory of what it already did if
# the user then says "try again" - it can legitimately re-propose and
# re-confirm a write that already succeeded moments ago. These two
# functions catch that by checking whether an identical create was already
# recorded in roughly the last minute, independent of anything turn-scoped.


def _pending_action_still_live(conversation, pending_action_at_turn_start):
    """True only for the first write-tool call this turn that's authorized
    by pending_action_at_turn_start - see the module note above. Every
    write handler must check this immediately after confirming
    pending_action_at_turn_start itself represents a valid, matching
    proposal, and before doing anything else.
    """
    return pending_action_at_turn_start is not None and conversation.pending_action == pending_action_at_turn_start


def _already_consumed_this_turn_error():
    return {
        "error": (
            "This exact action already completed earlier in this same turn - no further "
            "action was taken. Do not describe anything else as created, updated, deleted, "
            "marked paid, or received; the earlier result already covers it."
        )
    }


# How far back Layer 2 looks for a matching prior create - long enough to
# cover a realistic "try again" a few seconds or tens of seconds after a
# failed-looking turn, short enough that a genuinely separate, later
# request for the same name is never mistaken for a retry.
DUPLICATE_CREATE_WINDOW_SECONDS = 60


def _recent_duplicate_create(user_id, action, details):
    """True if log_activity already recorded this exact create (same
    action + same details text, e.g. "Created supplier 'Acme Corp'") for
    this same user within DUPLICATE_CREATE_WINDOW_SECONDS.

    Matches on the exact details string log_activity already records for
    that action (built the same way create_X_core builds it), rather than
    re-deriving identity from raw field values - this stays byte-for-byte
    in sync with what actually got written, with no separate parsing
    logic to drift out of sync.

    Scoped to the same user rather than the same conversation -
    activity_log has no conversation reference, and adding one is out of
    scope for this fix - which is a safe, slightly broader proxy: a
    genuine same-conversation retry is always made by the same user.
    """
    cutoff = datetime.utcnow() - timedelta(seconds=DUPLICATE_CREATE_WINDOW_SECONDS)
    return (
        ActivityLog.query.filter_by(user_id=user_id, action=action, details=details)
        .filter(ActivityLog.timestamp >= cutoff)
        .order_by(ActivityLog.id.desc())
        .first()
        is not None
    )


def _duplicate_create_error(entity_label):
    return {
        "error": (
            f"An identical {entity_label} was just created moments ago - this looks like a "
            "duplicate retry, so nothing new was created. Tell the user it already exists "
            "rather than reporting a new one; if a genuinely separate record with the exact "
            "same details is intended, that needs the user's explicit confirmation first."
        )
    }


def _recent_duplicate_sale(context):
    """Sale-specific counterpart to _recent_duplicate_create - a sale's own
    activity_log details string embeds its id (see create_sale_core in
    routes/sales.py), which doesn't exist yet at check time, so this
    matches directly against the Sale table's own sale_date instead of
    activity_log. context is validate_and_build_sale's return value - see
    _create_sale below.
    """
    cutoff = datetime.utcnow() - timedelta(seconds=DUPLICATE_CREATE_WINDOW_SECONDS)
    return (
        Sale.query.filter_by(
            user_id=context["user"].id,
            customer_id=context["customer"].id if context["customer"] else None,
            total_amount=context["total_amount"],
            payment_status=context["payment_status"],
            channel=context["channel"],
        )
        .filter(Sale.sale_date >= cutoff)
        .order_by(Sale.id.desc())
        .first()
        is not None
    )


def _propose_mark_sale_paid(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to the REST route this eventually calls
    # (PUT /api/sales/<id>/mark-paid uses MARK_PAID_ROLES, a superset of
    # CREATE_ROLES that also includes financial_analyst) - proposing is
    # part of the same write flow, not a separate read-only permission tier.
    if user["role"] not in SALES_MARK_PAID_ROLES:
        return {"error": "You don't have permission to mark sales as paid."}

    sale_id = tool_input.get("sale_id")
    if sale_id is None:
        return {"error": "sale_id is required."}
    try:
        sale_id = int(sale_id)
    except (TypeError, ValueError):
        return {"error": f"sale_id must be a number, got {sale_id!r}."}

    sale = Sale.query.get(sale_id)
    if not sale:
        return {"error": f"Sale {sale_id} not found."}
    if sale.payment_status == PaymentStatus.paid:
        return {"error": f"Sale {sale_id} is already marked as paid - no action needed."}

    # Marking a sale paid is a real payment event, same as create_sale - so
    # payment_method (and payment_reference, for methods that need one) must
    # be gathered before the proposal is complete, not left to silently flip
    # the status with "Not recorded" forever after. Mirrors
    # _propose_add_expense's incomplete/complete gathering shape.
    payment_method = tool_input.get("payment_method")
    if payment_method is not None and payment_method not in ("cash", "card", "cheque", "bank_transfer"):
        return {"error": "payment_method must be one of: cash, card, cheque, bank_transfer."}

    if not payment_method:
        return {
            "id": sale.id,
            "customer": sale.customer.name if sale.customer else "Walk-in",
            "total_amount": float(sale.total_amount),
            "payment_status": sale.payment_status.value,
            "due_date": sale.due_date.isoformat() if sale.due_date else None,
            "sale_date": sale.sale_date.date().isoformat() if sale.sale_date else None,
            "status": "incomplete",
            "missing_fields": ["payment_method"],
            "next_step": (
                "Ask the user how this was paid (cash, card, cheque, or bank transfer), then "
                "call propose_mark_sale_paid again with sale_id and payment_method (and "
                "payment_reference once that method needs one)."
            ),
        }

    payment_reference, error = validate_payment_reference(payment_method, tool_input.get("payment_reference"))
    if error:
        return {"error": f"payment_reference {error}"}

    # Recorded now so mark_sale_as_paid can later verify a proposal for
    # this exact sale (with this exact payment info) existed *before the
    # turn that tries to execute it* - see the comment on
    # ChatConversation.pending_action for why that matters (it's what makes
    # same-turn propose+execute impossible). The full payment details are
    # embedded in the key itself (not just sale_id) so mark_sale_as_paid can
    # read them back out rather than trusting whatever the model passes to
    # it a second time - same approach _propose_add_expense uses for its
    # own field values.
    conversation.pending_action = _pending_action_key(
        MARK_SALE_PAID_TOOL_NAME, sale_id=sale.id, payment_method=payment_method, payment_reference=payment_reference
    )
    db.session.commit()

    return {
        "id": sale.id,
        "customer": sale.customer.name if sale.customer else "Walk-in",
        "total_amount": float(sale.total_amount),
        "payment_status": sale.payment_status.value,
        "due_date": sale.due_date.isoformat() if sale.due_date else None,
        "sale_date": sale.sale_date.date().isoformat() if sale.sale_date else None,
        "payment_method": payment_method,
        "payment_reference": payment_reference,
        "next_step": (
            "Present these details (including how it was paid) to the user in plain language "
            "and ask them to confirm. Do not call mark_sale_as_paid in this same reply - wait "
            "for their next message."
        ),
    }


def _mark_sale_as_paid(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in SALES_MARK_PAID_ROLES:
        return {"error": "You don't have permission to mark sales as paid."}

    sale_id = tool_input.get("sale_id")
    if sale_id is None:
        return {"error": "sale_id is required."}
    try:
        sale_id = int(sale_id)
    except (TypeError, ValueError):
        return {"error": f"sale_id must be a number, got {sale_id!r}."}

    # The core guard: this only succeeds if propose_mark_sale_paid set a
    # pending action for this exact sale_id in a *previous* turn. Comparing
    # against the value captured at the start of the current turn (not the
    # current, possibly-just-updated value) is what blocks a model from
    # calling propose then this tool back-to-back in one reply - the two can
    # never be satisfied within the same request no matter what the model
    # does. payment_method/payment_reference are read back out of the
    # pending JSON itself (set by propose), not re-supplied here - so a
    # confirm call can't record different payment details than what was
    # actually shown to the user for confirmation.
    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != MARK_SALE_PAID_TOOL_NAME or pending.get("sale_id") != sale_id:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call "
                "propose_mark_sale_paid first, present the sale details (including how it was "
                "paid) to the user, and only call mark_sale_as_paid after they explicitly "
                "confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    sale = Sale.query.get(sale_id)
    if not sale:
        conversation.pending_action = None
        db.session.commit()
        return {"error": f"Sale {sale_id} not found."}
    if sale.payment_status == PaymentStatus.paid:
        conversation.pending_action = None
        db.session.commit()
        return {"error": f"Sale {sale_id} is already marked as paid."}

    mark_sale_paid_core(
        sale,
        user["id"],
        PaymentMethod(pending["payment_method"]),
        pending.get("payment_reference"),
        source=ActivitySource.ai,
    )
    conversation.pending_action = None
    db.session.commit()

    return {
        "id": sale.id,
        "status": "marked_paid",
        "customer": sale.customer.name if sale.customer else "Walk-in",
        "total_amount": float(sale.total_amount),
        "payment_method": pending["payment_method"],
        "payment_reference": pending.get("payment_reference"),
    }


def _propose_add_expense(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to POST /api/expenses (MUTATE_ROLES) - proposing
    # is part of the same write flow, not a separate read-only tier.
    if user["role"] not in EXPENSE_MUTATE_ROLES:
        return {"error": "You don't have permission to add expenses."}

    # Only the fields actually given so far - lets validate_expense_payload
    # run in partial mode (checks each present field, doesn't demand every
    # field be present) so a bad amount or date is caught the instant it's
    # given, not only once every other field has also been collected.
    given = {
        field: tool_input.get(field)
        for field in EXPENSE_REQUIRED_FIELDS
        if tool_input.get(field) not in (None, "")
    }

    error = validate_expense_payload(given, partial=True)
    if error:
        return {"error": error}

    missing = [field for field in EXPENSE_REQUIRED_FIELDS if field not in given]
    if missing:
        return {
            "status": "incomplete",
            "confirmed_so_far": given,
            "missing_fields": missing,
            "next_step": (
                "Everything in confirmed_so_far is already validated - don't ask about it "
                "again. Ask the user for the next field in missing_fields, then call "
                "propose_add_expense again with everything gathered so far."
            ),
        }

    # The full payload is what's stored, not just an id - unlike marking a
    # sale paid (an existing row identified by sale_id), there's no record
    # yet, so what gets confirmed and later created must be these exact
    # field values, not whatever the model passes to add_expense.
    conversation.pending_action = _pending_action_key(ADD_EXPENSE_TOOL_NAME, **given)
    db.session.commit()

    return {
        "description": given["description"],
        "category": given["category"],
        "amount": float(given["amount"]),
        "expense_date": given["expense_date"],
        "next_step": (
            "Present these details to the user in plain language and ask them to confirm. "
            "Do not call add_expense in this same reply - wait for their next message."
        ),
    }


def _add_expense(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in EXPENSE_MUTATE_ROLES:
        return {"error": "You don't have permission to add expenses."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != ADD_EXPENSE_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call propose_add_expense "
                "first, present the expense details to the user, and only call add_expense "
                "after they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    data = {k: pending[k] for k in ("description", "category", "amount", "expense_date")}
    conversation.pending_action = None
    expense, error = create_expense_core(data, user["id"], source=ActivitySource.ai)
    if error:
        # Shouldn't normally happen since propose already validated this
        # exact payload, but stay defensive rather than assume it can't.
        db.session.commit()
        return {"error": error}

    return {
        "id": expense.id,
        "status": "created",
        "description": expense.description,
        "category": expense.category,
        "amount": float(expense.amount),
        "expense_date": expense.expense_date.date().isoformat() if expense.expense_date else None,
    }


def _serialize_po_summary(po, now):
    days_pending = None
    if po.status == PurchaseOrderStatus.pending and po.order_date:
        days_pending = (now - po.order_date).days
    return {
        "id": po.id,
        "supplier": po.supplier.name if po.supplier else None,
        "order_date": po.order_date.date().isoformat() if po.order_date else None,
        "status": po.status.value,
        "days_pending": days_pending,
        "item_count": len(po.items),
    }


def _check_purchase_orders(tool_input, user):
    # Same VIEW_ROLES tuple GET /api/purchase-orders enforces - notably
    # this excludes sales_manager, unlike sales/products.
    if user["role"] not in PO_VIEW_ROLES:
        return {"error": "You don't have permission to view purchase order data."}

    status = tool_input.get("status")
    if status is not None and status not in VALID_PO_STATUSES:
        return {"error": f"status must be one of: {', '.join(VALID_PO_STATUSES)}."}

    query = PurchaseOrder.query.order_by(PurchaseOrder.order_date.desc(), PurchaseOrder.id.desc())
    if status:
        query = query.filter(PurchaseOrder.status == PurchaseOrderStatus(status))

    now = datetime.utcnow()
    min_age_days = tool_input.get("min_age_days")
    if min_age_days is not None:
        try:
            min_age_days = int(min_age_days)
        except (TypeError, ValueError):
            return {"error": "min_age_days must be an integer."}
        if min_age_days < 0:
            return {"error": "min_age_days must not be negative."}
        query = query.filter(PurchaseOrder.order_date <= now - timedelta(days=min_age_days))

    matches = query.all()
    limited = matches[:MAX_LIST_RESULTS]

    log_activity(
        user_id=user["id"],
        action="chatbot.check_purchase_orders",
        details=f"AI looked up purchase orders (status={status or 'any'}, {len(matches)} matched)",
        source=ActivitySource.ai,
    )

    return {
        "matched_count": len(matches),
        "returned_count": len(limited),
        "purchase_orders": [_serialize_po_summary(po, now) for po in limited],
    }


def _propose_receive_purchase_order(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to PUT /api/purchase-orders/<id>/receive
    # (MUTATE_ROLES) - notably excludes sales_manager, same as the other
    # PO tools above.
    if user["role"] not in PO_MUTATE_ROLES:
        return {"error": "You don't have permission to receive purchase orders."}

    po_id = tool_input.get("po_id")
    if po_id is None:
        return {"error": "po_id is required."}
    try:
        po_id = int(po_id)
    except (TypeError, ValueError):
        return {"error": f"po_id must be a number, got {po_id!r}."}

    po = PurchaseOrder.query.get(po_id)
    if not po:
        return {"error": f"Purchase order {po_id} not found."}
    if po.status != PurchaseOrderStatus.pending:
        return {"error": f"Purchase order {po_id} is {po.status.value}; only pending orders can be received."}

    conversation.pending_action = _pending_action_key(RECEIVE_PO_TOOL_NAME, po_id=po.id)
    db.session.commit()

    return {
        "id": po.id,
        "supplier": po.supplier.name if po.supplier else None,
        "order_date": po.order_date.date().isoformat() if po.order_date else None,
        "items": [
            {"product": item.product.name if item.product else None, "quantity": item.quantity}
            for item in po.items
        ],
        "next_step": (
            "Present the supplier and line items to the user, explain that receiving will "
            "increase stock by these quantities, and ask them to confirm. Do not call "
            "receive_purchase_order in this same reply - wait for their next message."
        ),
    }


def _receive_purchase_order(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in PO_MUTATE_ROLES:
        return {"error": "You don't have permission to receive purchase orders."}

    po_id = tool_input.get("po_id")
    if po_id is None:
        return {"error": "po_id is required."}
    try:
        po_id = int(po_id)
    except (TypeError, ValueError):
        return {"error": f"po_id must be a number, got {po_id!r}."}

    expected = _pending_action_key(RECEIVE_PO_TOOL_NAME, po_id=po_id)
    if pending_action_at_turn_start != expected:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call "
                "propose_receive_purchase_order first, present the order details to the "
                "user, and only call receive_purchase_order after they explicitly confirm "
                "in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    po = PurchaseOrder.query.get(po_id)
    if not po:
        conversation.pending_action = None
        db.session.commit()
        return {"error": f"Purchase order {po_id} not found."}
    if po.status != PurchaseOrderStatus.pending:
        conversation.pending_action = None
        db.session.commit()
        return {"error": f"Purchase order {po_id} is {po.status.value}; only pending orders can be received."}

    receive_purchase_order_core(po, user["id"], source=ActivitySource.ai)
    conversation.pending_action = None
    db.session.commit()

    return {
        "id": po.id,
        "status": "received",
        "supplier": po.supplier.name if po.supplier else None,
        "items_received": [
            {"product": item.product.name if item.product else None, "quantity": item.quantity}
            for item in po.items
        ],
    }


def _po_total(po):
    return sum(float(item.unit_cost) * item.quantity for item in po.items)


def _propose_mark_po_paid(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to the REST route this eventually calls
    # (PUT /api/purchase-orders/<id>/mark-paid uses MARK_PAID_ROLES) -
    # proposing is part of the same write flow, not a separate read-only
    # permission tier. Mirrors _propose_mark_sale_paid exactly.
    if user["role"] not in PO_MARK_PAID_ROLES:
        return {"error": "You don't have permission to mark purchase orders as paid."}

    po_id = tool_input.get("po_id")
    if po_id is None:
        return {"error": "po_id is required."}
    try:
        po_id = int(po_id)
    except (TypeError, ValueError):
        return {"error": f"po_id must be a number, got {po_id!r}."}

    po = PurchaseOrder.query.get(po_id)
    if not po:
        return {"error": f"Purchase order {po_id} not found."}
    if po.payment_status == PaymentStatus.paid:
        return {"error": f"Purchase order {po_id} is already marked as paid - no action needed."}
    if po.status == PurchaseOrderStatus.cancelled:
        return {"error": f"Purchase order {po_id} is cancelled and cannot be marked paid."}

    # Marking a PO paid is a real payment event, same as marking a sale
    # paid - payment_method (and payment_reference, for methods that need
    # one) must be gathered before the proposal is complete. Cash is never
    # a valid answer here (PO_MARK_PAID_METHODS - card, cheque, or bank
    # transfer only), unlike marking a sale paid.
    payment_method = tool_input.get("payment_method")
    if payment_method is not None and payment_method not in PO_MARK_PAID_METHODS:
        return {"error": f"payment_method must be one of: {', '.join(PO_MARK_PAID_METHODS)}."}

    # order_status (not "status") for the PO's own pending/received/
    # cancelled lifecycle field, deliberately - "status" itself is reserved
    # for the incomplete/complete flow-state signal every propose_* tool
    # uses the same way (see _propose_add_expense/_propose_create_sale),
    # and a Sale has no separate lifecycle field to collide with the way a
    # PurchaseOrder's own status does.
    if not payment_method:
        return {
            "id": po.id,
            "supplier": po.supplier.name if po.supplier else None,
            "total_amount": _po_total(po),
            "order_status": po.status.value,
            "payment_status": po.payment_status.value,
            "order_date": po.order_date.date().isoformat() if po.order_date else None,
            "status": "incomplete",
            "missing_fields": ["payment_method"],
            "next_step": (
                "Ask the user how this was paid (card, cheque, or bank transfer - never cash, "
                "that's not a valid option for a supplier payment here), then call "
                "propose_mark_po_paid again with po_id and payment_method (and "
                "payment_reference once that method needs one)."
            ),
        }

    payment_reference, error = validate_payment_reference(payment_method, tool_input.get("payment_reference"))
    if error:
        return {"error": f"payment_reference {error}"}

    # Same "embed the full validated payload in pending_action" pattern
    # _propose_mark_sale_paid uses - mark_po_paid reads payment_method/
    # payment_reference back out of this rather than trusting the model to
    # re-supply them, so a confirm call can never record different payment
    # details than what was actually shown to the user for confirmation.
    conversation.pending_action = _pending_action_key(
        MARK_PO_PAID_TOOL_NAME, po_id=po.id, payment_method=payment_method, payment_reference=payment_reference
    )
    db.session.commit()

    return {
        "id": po.id,
        "supplier": po.supplier.name if po.supplier else None,
        "total_amount": _po_total(po),
        "order_status": po.status.value,
        "payment_status": po.payment_status.value,
        "order_date": po.order_date.date().isoformat() if po.order_date else None,
        "payment_method": payment_method,
        "payment_reference": payment_reference,
        "next_step": (
            "Present these details (including how it was paid) to the user in plain language "
            "and ask them to confirm. Do not call mark_po_paid in this same reply - wait for "
            "their next message."
        ),
    }


def _mark_po_paid(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in PO_MARK_PAID_ROLES:
        return {"error": "You don't have permission to mark purchase orders as paid."}

    po_id = tool_input.get("po_id")
    if po_id is None:
        return {"error": "po_id is required."}
    try:
        po_id = int(po_id)
    except (TypeError, ValueError):
        return {"error": f"po_id must be a number, got {po_id!r}."}

    # Same core guard as _mark_sale_as_paid: only succeeds against a
    # pending_action set by propose_mark_po_paid in a *previous* turn, for
    # this exact po_id - see that function's own comment for why this is
    # what makes same-turn propose+execute impossible.
    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != MARK_PO_PAID_TOOL_NAME or pending.get("po_id") != po_id:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call propose_mark_po_paid "
                "first, present the order details (including how it was paid) to the user, and "
                "only call mark_po_paid after they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    po = PurchaseOrder.query.get(po_id)
    if not po:
        conversation.pending_action = None
        db.session.commit()
        return {"error": f"Purchase order {po_id} not found."}
    if po.payment_status == PaymentStatus.paid:
        conversation.pending_action = None
        db.session.commit()
        return {"error": f"Purchase order {po_id} is already marked as paid."}
    if po.status == PurchaseOrderStatus.cancelled:
        conversation.pending_action = None
        db.session.commit()
        return {"error": f"Purchase order {po_id} is cancelled and cannot be marked paid."}

    mark_purchase_order_paid_core(
        po,
        user["id"],
        PaymentMethod(pending["payment_method"]),
        pending.get("payment_reference"),
        source=ActivitySource.ai,
    )
    conversation.pending_action = None
    db.session.commit()

    return {
        "id": po.id,
        "status": "marked_paid",
        "supplier": po.supplier.name if po.supplier else None,
        "total_amount": _po_total(po),
        "payment_method": pending["payment_method"],
        "payment_reference": pending.get("payment_reference"),
    }


def _serialize_expense_summary(expense):
    return {
        "id": expense.id,
        "description": expense.description,
        "category": expense.category,
        "amount": float(expense.amount),
        "date": expense.expense_date.date().isoformat() if expense.expense_date else None,
    }


def _check_expenses(tool_input, user):
    # Same VIEW_ROLES tuple GET /api/expenses enforces - deliberately the
    # narrowest of the four (business_owner, financial_analyst only). A
    # sales_manager or inventory_manager asking the AI about expenses must
    # be blocked exactly as they would be clicking into /expenses
    # themselves, never routed to the Reports aggregate endpoint instead -
    # that would be a different (elevated) permission path.
    if user["role"] not in EXPENSE_VIEW_ROLES:
        return {"error": "You don't have permission to view expense data."}

    query = Expense.query.order_by(Expense.expense_date.desc(), Expense.id.desc())

    category = tool_input.get("category")
    if category:
        query = query.filter(Expense.category.ilike(f"%{category}%"))

    date_from = _parse_date(tool_input.get("date_from"))
    if tool_input.get("date_from") and date_from is None:
        return {"error": "date_from must be in YYYY-MM-DD format."}
    if date_from:
        query = query.filter(Expense.expense_date >= date_from)

    date_to = _parse_date(tool_input.get("date_to"))
    if tool_input.get("date_to") and date_to is None:
        return {"error": "date_to must be in YYYY-MM-DD format."}
    if date_to:
        query = query.filter(Expense.expense_date < date_to + timedelta(days=1))

    matches = query.all()
    limited = matches[:MAX_LIST_RESULTS]

    log_activity(
        user_id=user["id"],
        action="chatbot.check_expenses",
        details=f"AI looked up expenses (category={category or 'any'}, {len(matches)} matched)",
        source=ActivitySource.ai,
    )

    return {
        "matched_count": len(matches),
        "returned_count": len(limited),
        "total_amount": float(sum((e.amount for e in matches), 0)),
        "expenses": [_serialize_expense_summary(e) for e in limited],
    }


def _resolve_sale_line_item(raw_item, index):
    """Resolve one line item - a product name + quantity, with an optional
    list of services attached to it - into the
    {product_id, quantity, services: [{service_id, quantity}, ...]} shape
    resolve_sale_items expects. Returns (resolved, error) - exactly one is
    None. Existence, stock, and pricing are left entirely to
    resolve_sale_items/validate_and_build_sale - this only turns names into
    ids.

    A top-level item is always a product (services attach to one, they're
    never a line of their own - see propose_create_sale's tool
    description), so there's no ambiguity to resolve here the way there
    used to be: product names/IDs are only ever looked up as products, and
    each attached service's name/ID only ever as a service.
    """
    if not isinstance(raw_item, dict):
        return None, {"error": f"items[{index}] must be an object."}

    product_id = raw_item.get("product_id")
    product_name = (raw_item.get("product_name") or "").strip()
    if product_id is None and not product_name:
        return None, {"error": f"items[{index}]: either product_id or product_name is required."}

    product, error = _find_product_by_id_or_name(product_id, product_name)
    if error:
        return None, {
            "error": f"items[{index}]: {error['error']}",
            **{k: v for k, v in error.items() if k != "error"},
        }

    resolved = {"product_id": product.id, "quantity": raw_item.get("quantity")}

    raw_services = raw_item.get("services") or []
    if raw_services:
        resolved_services = []
        for service_index, raw_service in enumerate(raw_services):
            if not isinstance(raw_service, dict):
                return None, {"error": f"items[{index}].services[{service_index}] must be an object."}
            service_id = raw_service.get("service_id")
            service_name = (raw_service.get("service_name") or "").strip()
            if service_id is None and not service_name:
                return None, {
                    "error": f"items[{index}].services[{service_index}]: either service_id or service_name is required."
                }
            service, service_error = _find_service_by_id_or_name(service_id, service_name)
            if service_error:
                return None, {
                    "error": f"items[{index}].services[{service_index}]: {service_error['error']}",
                    **{k: v for k, v in service_error.items() if k != "error"},
                }
            # Defaults to 1 rather than erroring if omitted - most services
            # are a flat one-time attachment (installation, wrapping) and
            # the model is instructed not to pester the user for a
            # quantity on those; a service the user does give a quantity
            # for (e.g. wrapping 3 of 5 units) still passes it through.
            resolved_services.append(
                {"service_id": service.id, "quantity": raw_service.get("quantity") or 1}
            )
        resolved["services"] = resolved_services

    return resolved, None


def _build_sale_preview(context):
    """Shared shape returned by both propose_create_sale (for the model to
    present) and used internally - mirrors serialize_sale's fields but
    from a validate_and_build_sale `context` (pre-creation) rather than a
    persisted Sale row. Services nest under their product line, matching
    how serialize_sale itself nests them for a persisted sale.
    """
    return {
        "customer": context["customer"].name if context["customer"] else "Walk-in",
        "payment_status": context["payment_status"].value,
        "payment_method": context["payment_method"].value if context["payment_method"] else None,
        "payment_reference": context["payment_reference"],
        "due_date": context["due_date"].isoformat() if context["due_date"] else None,
        "channel": context["channel"].value,
        "items": [
            {
                "name": item["product"].name,
                "quantity": item["quantity"],
                "unit_price": float(item["unit_price"]),
                "subtotal": float(item["subtotal"]),
                "services": [
                    {
                        "name": service_item["service"].name,
                        "quantity": service_item["quantity"],
                        "unit_price": float(service_item["unit_price"]),
                        "subtotal": float(service_item["subtotal"]),
                    }
                    for service_item in item["services"]
                ],
            }
            for item in context["items"]
        ],
        "subtotal": float(context["subtotal"]),
        "discount_amount": float(context["discount_amount"]),
        "total_amount": float(context["total_amount"]),
    }


def _propose_create_sale(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to POST /api/sales (CREATE_ROLES).
    if user["role"] not in SALES_CREATE_ROLES:
        return {"error": "You don't have permission to create sales."}

    draft = {} if tool_input.get("reset") else _load_sale_draft(conversation)

    # ---------- validate everything new in this call first - nothing is
    # written to the draft until the whole call passes, so one bad field
    # (e.g. an ambiguous customer name) never leaves other, valid new info
    # from the same call half-applied. ----------
    raw_items = tool_input.get("items")
    new_items = None
    # Truthy check, not `is not None`: a model that doesn't yet know the
    # items still sometimes sends items=[] rather than omitting the key
    # entirely - that must be treated as "nothing new this call", not a
    # validation error.
    if raw_items:
        if not isinstance(raw_items, list):
            return {"error": "items must be a list."}
        name_resolved = []
        for index, raw_item in enumerate(raw_items):
            resolved, error = _resolve_sale_line_item(raw_item, index)
            if error:
                return error
            name_resolved.append(resolved)
        new_items = _merge_items_into_draft(draft.get("items", []), name_resolved)
        error, _ = resolve_sale_items(new_items)
        if error:
            return {"error": error}

    customer_name = (tool_input.get("customer_name") or "").strip()
    new_customer = None
    if customer_name:
        new_customer, error = _find_customer_by_name(customer_name)
        if error:
            return error

    new_payment_status = tool_input.get("payment_status")
    if new_payment_status is not None and new_payment_status not in ("paid", "unpaid"):
        return {"error": "payment_status must be 'paid' or 'unpaid'."}

    new_due_date = tool_input.get("due_date")
    if new_due_date and _parse_date(new_due_date) is None:
        return {"error": "due_date must be a valid date in YYYY-MM-DD format."}

    new_channel = tool_input.get("channel")
    if new_channel is not None and new_channel not in ("in_store", "online"):
        return {"error": "channel must be 'in_store' or 'online'."}

    new_payment_method = tool_input.get("payment_method")
    if new_payment_method is not None and new_payment_method not in ("cash", "card", "cheque", "bank_transfer"):
        return {"error": "payment_method must be one of: cash, card, cheque, bank_transfer."}

    # Validated against whichever payment_method actually applies once this
    # call's own new_payment_method (if any) is accounted for - a reference
    # given in the same call as its method (e.g. "card, last 4 9876" in one
    # message) must be checked against that new method, not a stale/absent
    # one still sitting in the draft from before.
    new_payment_reference = tool_input.get("payment_reference")
    if new_payment_reference is not None:
        effective_payment_method = new_payment_method if new_payment_method is not None else draft.get("payment_method")
        _, error = validate_payment_reference(effective_payment_method, new_payment_reference)
        if error:
            return {"error": f"payment_reference {error}"}

    new_discount = tool_input.get("discount_amount")
    if new_discount is not None:
        try:
            new_discount = float(new_discount)
        except (TypeError, ValueError):
            return {"error": "discount_amount must be a number."}
        if new_discount < 0:
            return {"error": "discount_amount must not be negative."}

    # ---------- everything given this call is individually valid - apply
    # it all to the draft together and persist it. ----------
    if new_items is not None:
        draft["items"] = new_items
    if customer_name:
        draft["customer_id"] = new_customer.id
        draft.pop("is_walk_in", None)
    elif tool_input.get("is_walk_in"):
        draft["is_walk_in"] = True
        draft.pop("customer_id", None)
    if new_payment_status is not None:
        draft["payment_status"] = new_payment_status
        if new_payment_status == "paid":
            draft.pop("due_date", None)
    if new_due_date:
        draft["due_date"] = new_due_date
    if new_channel is not None:
        draft["channel"] = new_channel
    if new_payment_method is not None:
        if draft.get("payment_method") != new_payment_method:
            # A reference already on file (e.g. a card's last 4) is
            # meaningless for whatever method just replaced it - dropped
            # rather than left to silently masquerade as this new
            # method's own reference.
            draft.pop("payment_reference", None)
        draft["payment_method"] = new_payment_method
    if new_payment_reference is not None:
        draft["payment_reference"] = new_payment_reference
    if new_discount is not None:
        draft["discount_amount"] = new_discount

    _save_sale_draft(conversation, draft)

    # ---------- resolve the CURRENT (merged) draft for the response - this
    # reflects everything confirmed so far, this call and every earlier
    # one, never just what arrived in tool_input this time. ----------
    resolved_items = []
    if draft.get("items"):
        error, resolved_items = resolve_sale_items(draft["items"])
        if error:
            return {"error": error}

    customer = Customer.query.get(draft["customer_id"]) if draft.get("customer_id") else None

    confirmed = {}
    missing = []

    if resolved_items:
        confirmed["items"] = [
            {
                "name": item["product"].name,
                "quantity": item["quantity"],
                "services": [
                    {"name": s["service"].name, "quantity": s["quantity"]} for s in item["services"]
                ],
            }
            for item in resolved_items
        ]
    else:
        missing.append("items (which products and quantities)")

    if customer is not None:
        confirmed["customer"] = customer.name
    elif draft.get("is_walk_in"):
        confirmed["customer"] = "Walk-in"
    else:
        missing.append("customer (a name, or confirm it's a walk-in sale)")

    if draft.get("channel"):
        confirmed["channel"] = draft["channel"]
    else:
        missing.append("channel (in-store or online)")

    payment_status = draft.get("payment_status")
    if payment_status:
        confirmed["payment_status"] = payment_status
    else:
        missing.append("payment_status (paid or unpaid)")

    if payment_status == "unpaid":
        if draft.get("due_date"):
            confirmed["due_date"] = draft["due_date"]
        else:
            missing.append("due_date (required since this sale is unpaid)")

    # Required only when the sale is being created already paid - the
    # assistant must ask how it was paid before the proposal is complete,
    # the same way it would for marking an existing sale paid. Never asked
    # at all for an unpaid sale (that was the actual bug this replaces:
    # the previous version skipped asking for BOTH paid and unpaid, too
    # broad a fix). Note the manual Create Sale form itself (Sales.jsx's
    # SaleModal) technically leaves payment_method optional even when
    # creating an already-paid sale - canSubmitSale never requires it -
    # so this is a deliberate assistant-side requirement layered on top of
    # that, not a mirror of an enforced manual-form rule.
    if draft.get("payment_method"):
        confirmed["payment_method"] = draft["payment_method"]
    elif payment_status == "paid":
        missing.append("payment_method (cash, card, cheque, or bank_transfer)")

    # payment_reference only ever blocks the flow for card/cheque/
    # bank_transfer, where the backend itself requires a real value - cash
    # (or no method at all yet) never adds a missing_fields entry for this,
    # so the model never has to ask about it there; a value volunteered
    # anyway is still recorded via confirmed_so_far.
    resolved_payment_method = draft.get("payment_method")
    if resolved_payment_method in ("card", "cheque", "bank_transfer"):
        if draft.get("payment_reference"):
            confirmed["payment_reference"] = draft["payment_reference"]
        else:
            reference_hint = {
                "card": "payment_reference (the last 4 digits of the card)",
                "cheque": "payment_reference (the cheque number)",
                "bank_transfer": "payment_reference (the transaction/reference number)",
            }[resolved_payment_method]
            missing.append(reference_hint)
    elif draft.get("payment_reference"):
        confirmed["payment_reference"] = draft["payment_reference"]

    if "discount_amount" in draft:
        confirmed["discount_amount"] = draft["discount_amount"]
    else:
        missing.append("discount (a percent or fixed amount off the subtotal, or say none)")

    if missing:
        response = {
            "status": "incomplete",
            "confirmed_so_far": confirmed,
            "missing_fields": missing,
            "next_step": (
                "Everything in confirmed_so_far is already saved server-side - don't ask "
                "about it again, and don't repeat it back to this tool on your next call, "
                "only send what's new. Ask the user for the next thing in missing_fields, one "
                "at a time. QUICK_REPLIES must only ever contain options for the ONE specific "
                "question you are asking right now - never mix in unrelated candidates (e.g. "
                "customer name matches from an earlier lookup) with a different question's "
                "options. Use QUICK_REPLIES for payment_status (Paid | Unpaid). For the "
                "customer question, ask who the customer is or whether it's a walk-in sale, "
                "with QUICK_REPLIES offering Walk-in as one option - the user can still type a "
                "name instead. Use QUICK_REPLIES for channel too: In-store | Online - always ask "
                "this one explicitly, the same choice the manual Create Sale form always presents "
                "to a human user; never assume in_store just because the user didn't mention a "
                "channel. For due_date, ask with QUICK_REPLIES using plain relative "
                "labels only - Today | +7 days | +30 days - never the resolved calendar date "
                "on the button itself; work out the actual date yourself once they pick one. "
                "payment_method only ever appears in missing_fields when payment_status is "
                "'paid' - never ask about it for an unpaid sale, silence is correct there "
                "(missing_fields will simply never include it in that case). When it IS in "
                "missing_fields, ask with QUICK_REPLIES: Cash | Card | Cheque | Bank transfer. "
                "The instant payment_method resolves to card, cheque, or bank_transfer - "
                "whether you asked for it or the user volunteered it unprompted on an unpaid "
                "sale - a payment_reference for it becomes required: ask for it in the very "
                "next message (open-ended, not QUICK_REPLIES: the last 4 card digits, the "
                "cheque number, or the transaction/reference number, matching whichever "
                "method they gave) before moving on to anything else. Never ask about "
                "payment_reference at all when payment_method is cash, or when no "
                "payment_method applies at all - it's optional there and this tool will never "
                "list it in missing_fields for that case, so silence means genuinely nothing "
                "more is needed for it. For discount, ask in plain text "
                "whether there's a "
                "discount (a percent or a fixed amount off the subtotal) or none - this is "
                "open-ended, not a QUICK_REPLIES question. Once items are confirmed and "
                "available_services is present (see below), ask about services before moving "
                "on to any other missing_fields."
            ),
        }
        # Only offered once there's at least one product line to attach a
        # service to, and only if the catalog actually has any - no point
        # prompting the model to ask about services that don't exist.
        if resolved_items:
            catalog_services = Service.query.order_by(Service.name).all()
            if catalog_services:
                response["available_services"] = [
                    {"name": s.name, "price": float(s.price)} for s in catalog_services
                ]
                # Capped for QUICK_REPLIES purposes only - available_services
                # above still has the full catalog, so any real name the
                # user types (shown as a button or not) still resolves.
                response["suggested_services"] = [s.name for s in catalog_services[:3]]
                response["next_step"] += (
                    " Ask about services one product line at a time (if there's more than one "
                    "line), plainly and practically - you're talking to a staff member "
                    "recording a sale, not pitching a customer, so never use sales-pitch "
                    "language like 'we also offer' or 'as an add-on'. Use a neutral phrasing "
                    "such as: 'Any services for this <product>? (or say none)'. For "
                    "QUICK_REPLIES, use only the names in suggested_services (already capped "
                    "to at most 3) plus 'No services' - never list every name in "
                    "available_services if there are more than that. If available_services has "
                    "more entries than suggested_services, also mention in your message that "
                    "they can type a different service name if they don't see it, and add an "
                    "'Other' QUICK_REPLIES option too. Any real service name the user types is "
                    "valid even if it wasn't shown as a button - resolve it normally. Skip this "
                    "product line the moment they decline. Default a service's quantity to 1 "
                    "without asking, unless the user specifies otherwise."
                )
        return response

    # Every field is present and individually valid - run the full,
    # authoritative cross-field pass (pricing, discount-vs-subtotal, etc.)
    # exactly as before. This is the same function POST /api/sales itself
    # calls, and re-checks items/stock again internally by design: the
    # incremental checks above are an early-warning layer for responsive
    # feedback, not a replacement for this final gate.
    data = {
        "payment_status": payment_status,
        "channel": draft.get("channel") or "in_store",
        "items": draft["items"],
    }
    if draft.get("payment_method"):
        data["payment_method"] = draft["payment_method"]
    if draft.get("payment_reference"):
        data["payment_reference"] = draft["payment_reference"]
    if draft.get("due_date"):
        data["due_date"] = draft["due_date"]
    if draft.get("discount_amount"):
        data["discount_amount"] = draft["discount_amount"]
    if customer is not None:
        data["customer_id"] = customer.id

    error, context = validate_and_build_sale(data)
    if error:
        return {"error": error}

    # The resolved, ID-based payload is what's stored (not the name-based
    # tool_input) - create_sale re-runs validate_and_build_sale against
    # this exact payload, re-checking stock and prices fresh rather than
    # trusting this snapshot, since either could change before confirmation.
    conversation.pending_action = _pending_action_key(CREATE_SALE_TOOL_NAME, data=data)
    db.session.commit()

    preview = _build_sale_preview(context)
    preview["next_step"] = (
        "Present this FULL sale preview to the user - restate EVERY field explicitly, even "
        "when the answer is a plain 'none' or 'not specified', never silently omit one: each "
        "item with its quantity and price, each item's attached services with their price (or "
        "say 'No services' for a line that has none), subtotal, discount (the amount, or 'No "
        "discount' if it's 0), total, payment status, due date if unpaid, payment method (or "
        "'Not specified'), payment_reference if one was given (omit this line entirely if it's "
        "null - don't say 'no reference' for a cash sale that never needed one), channel "
        "(in-store or online), and customer "
        "(or 'Walk-in'). Ask them to confirm, then stop - do not call create_sale in this same "
        "reply, wait for their next message."
    )
    return preview


def _create_sale(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in SALES_CREATE_ROLES:
        return {"error": "You don't have permission to create sales."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != CREATE_SALE_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call propose_create_sale "
                "first, present the sale preview to the user, and only call create_sale after "
                "they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    # Re-validated fresh, not reused from the proposal - stock or prices
    # may have changed since propose_create_sale ran (e.g. someone else
    # recording a sale in between could make a line item that was
    # available at propose time insufficient now).
    error, context = validate_and_build_sale(pending["data"])
    if error:
        conversation.pending_action = None
        db.session.commit()
        return {"error": f"This sale can no longer be created as proposed: {error}"}

    if _recent_duplicate_sale(context):
        conversation.pending_action = None
        conversation.pending_sale_draft = None
        db.session.commit()
        return _duplicate_create_error("sale (same customer, total, payment status, and channel)")

    conversation.pending_action = None
    # The gathering flow this draft belonged to is now finished - clear it
    # so a later, unrelated create_sale request starts from a clean slate
    # instead of silently inheriting this sale's items/answers.
    conversation.pending_sale_draft = None
    sale = create_sale_core(context, source=ActivitySource.ai)

    return {
        "id": sale.id,
        "status": "created",
        "customer": sale.customer.name if sale.customer else "Walk-in",
        "total_amount": float(sale.total_amount),
        "payment_status": sale.payment_status.value,
    }


_REFUND_REFERENCE_HINTS = {
    "card": "refund_reference (the last 4 digits of the card)",
    "cheque": "refund_reference (the cheque number)",
    "bank_transfer": "refund_reference (the transaction/reference number)",
}


def _sale_item_label(sale_item):
    if sale_item.product:
        return sale_item.product.name
    if sale_item.service:
        return sale_item.service.name
    return f"item #{sale_item.id}"


def _propose_return_sale_item(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to POST /api/sales/<id>/returns (CREATE_ROLES) - the
    # same tuple that gates marking a sale paid. Returns aren't given their
    # own role tuple in routes/sales.py; this mirrors that same judgment
    # call (see create_sale_return there for the reasoning).
    if user["role"] not in SALES_CREATE_ROLES:
        return {"error": "You don't have permission to process returns."}

    raw_sale_id = tool_input.get("sale_id")
    if raw_sale_id is None:
        return {"error": "sale_id is required."}
    try:
        sale_id = int(raw_sale_id)
    except (TypeError, ValueError):
        return {"error": f"sale_id must be a number, got {raw_sale_id!r}."}

    sale = Sale.query.get(sale_id)
    if not sale:
        return {"error": f"Sale {sale_id} not found."}

    raw_product_id = tool_input.get("product_id")
    item_name = (tool_input.get("item_name") or "").strip()
    if raw_product_id is not None:
        try:
            product_id = int(raw_product_id)
        except (TypeError, ValueError):
            return {"error": f"product_id must be a number, got {raw_product_id!r}."}
        sale_item = next((item for item in sale.sale_items if item.product_id == product_id), None)
        if not sale_item:
            return {"error": f"No line item for product id {product_id} found on sale {sale.id}."}
    elif item_name:
        sale_item, error = _find_sale_item_by_name(sale, item_name)
        if error:
            return error
    else:
        return {"error": "Provide either product_id or item_name - which line item on this sale is being returned."}

    if sale_item.product_id is None:
        return {
            "error": (
                f"'{_sale_item_label(sale_item)}' is a service, not a product - only product line "
                "items can be returned. Do not propose a return for it."
            )
        }

    already_returned = sum(r.quantity for r in sale_item.returns)
    remaining = sale_item.quantity - already_returned
    item_label = _sale_item_label(sale_item)
    sale_is_unpaid = sale.payment_status == PaymentStatus.unpaid

    quantity = None
    if tool_input.get("quantity") is not None:
        try:
            as_float = float(tool_input["quantity"])
        except (TypeError, ValueError):
            return {"error": "quantity must be a number."}
        if not as_float.is_integer() or as_float <= 0:
            return {"error": "quantity must be a positive whole number."}
        quantity = int(as_float)
        if quantity > remaining:
            return {
                "error": (
                    f"Cannot return {quantity} of '{item_label}' - only {remaining} of "
                    f"{sale_item.quantity} remain returnable on this line (sale {sale.id})."
                )
            }

    reason = (tool_input.get("reason") or "").strip() or None

    # A refund is only ever relevant for a PAID sale - an unpaid sale never
    # had money change hands, so there's nothing to refund. Skip gathering
    # refund_method/refund_reference entirely in that case (never add them
    # to missing_fields, never validate whatever the model might still
    # send) - matches validate_return_payload's own unpaid-sale branch,
    # which likewise forces both to None regardless of input.
    if sale_is_unpaid:
        refund_method = None
        refund_reference = None
    else:
        refund_method = tool_input.get("refund_method")
        if refund_method is not None and refund_method not in ("cash", "card", "cheque", "bank_transfer"):
            return {"error": "refund_method must be one of: cash, card, cheque, bank_transfer."}

        refund_reference = tool_input.get("refund_reference")
        if refund_reference is not None:
            _, error = validate_payment_reference(refund_method, refund_reference)
            if error:
                return {"error": f"refund_reference {error}"}

    confirmed = {"sale_id": sale.id, "item": item_label, "returnable_before_this_return": remaining}
    missing = []

    if quantity is not None:
        confirmed["quantity"] = quantity
    else:
        missing.append(f"quantity (up to {remaining} of {sale_item.quantity} remain returnable)")

    if reason:
        confirmed["reason"] = reason
    else:
        missing.append("reason (why it's being returned)")

    if sale_is_unpaid:
        confirmed["refund"] = "Not applicable - this sale is unpaid, nothing was ever paid to refund."
    elif refund_method:
        confirmed["refund_method"] = refund_method
    else:
        missing.append("refund_method (cash, card, cheque, or bank_transfer)")

    if not sale_is_unpaid:
        if refund_method in ("card", "cheque", "bank_transfer"):
            if refund_reference:
                confirmed["refund_reference"] = refund_reference
            else:
                missing.append(_REFUND_REFERENCE_HINTS[refund_method])
        elif refund_reference:
            confirmed["refund_reference"] = refund_reference

    if missing:
        return {
            "status": "incomplete",
            "confirmed_so_far": confirmed,
            "missing_fields": missing,
            "next_step": (
                "Everything in confirmed_so_far is already validated - don't ask about it "
                "again, and resend it together with whatever's new on your next call (unlike "
                "propose_create_sale, this tool is NOT stateful - each call needs sale_id, "
                "item_name, and every other field gathered so far, not just what's new). Ask "
                "the user for the next thing in missing_fields, one at a time. This sale is "
                "unpaid - never ask about refund_method or refund_reference at all, there is "
                "nothing to refund; the return only reduces what's still owed. "
                if sale_is_unpaid
                else "Everything in confirmed_so_far is already validated - don't ask about it "
                "again, and resend it together with whatever's new on your next call (unlike "
                "propose_create_sale, this tool is NOT stateful - each call needs sale_id, "
                "item_name, and every other field gathered so far, not just what's new). Ask "
                "the user for the next thing in missing_fields, one at a time. Use "
                "QUICK_REPLIES for refund_method (Cash | Card | Cheque | Bank transfer). The "
                "instant refund_method resolves to card, cheque, or bank_transfer, a "
                "refund_reference for it becomes required - ask for it next, open-ended, not "
                "QUICK_REPLIES. Never ask about refund_reference when refund_method is cash - "
                "it's optional there and this tool will never list it in missing_fields for "
                "that case. quantity and reason are both open-ended questions, not "
                "QUICK_REPLIES."
            ),
        }

    # Every field is present and individually valid - run the same
    # authoritative check POST /api/sales/<id>/returns itself uses.
    data = {
        "quantity": quantity,
        "reason": reason,
        "refund_method": refund_method,
        "refund_reference": refund_reference,
    }
    error, parsed = validate_return_payload(sale_item, data)
    if error:
        return {"error": error}

    # The resolved sale_item_id + raw field values are what's stored (not
    # the name-based tool_input) - return_sale_item re-runs
    # validate_return_payload against this exact payload, re-checking the
    # remaining returnable quantity fresh rather than trusting this
    # snapshot, since another return against the same line could land
    # before this one is confirmed.
    pending_data = {"sale_item_id": sale_item.id, **data}
    conversation.pending_action = _pending_action_key(RETURN_SALE_ITEM_TOOL_NAME, data=pending_data)
    db.session.commit()

    return {
        "sale_id": sale.id,
        "item": item_label,
        "quantity": quantity,
        "reason": reason,
        "refund_method": refund_method,
        "refund_reference": refund_reference,
        "amount": float(sale_item.unit_price) * quantity,
        "sale_payment_status": sale.payment_status.value,
        "next_step": (
            "Present this full return preview to the user - restate the item, quantity, "
            "reason, and the amount - explain this sale is unpaid so nothing is being "
            "refunded, the return simply reduces what's still owed on it - then ask them to "
            "confirm. Mention once, briefly, that the returned stock will NOT be added back "
            "to inventory. Do not call return_sale_item in this same reply, wait for their "
            "next message."
            if sale_is_unpaid
            else "Present this full return preview to the user - restate the item, quantity, "
            "reason, refund method, refund reference (or 'Not needed' if this was cash with "
            "none given), and the amount refunded - then ask them to confirm. Mention once, "
            "briefly, that the returned stock will NOT be added back to inventory. Do not "
            "call return_sale_item in this same reply, wait for their next message."
        ),
    }


def _return_sale_item(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in SALES_CREATE_ROLES:
        return {"error": "You don't have permission to process returns."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != RETURN_SALE_ITEM_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call "
                "propose_return_sale_item first, present the return preview to the user, and "
                "only call return_sale_item after they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    pending_data = pending["data"]
    sale_item = SaleItem.query.get(pending_data["sale_item_id"])
    if not sale_item:
        conversation.pending_action = None
        db.session.commit()
        return {"error": "The line item for this return no longer exists."}

    # Re-validated fresh, not reused from the proposal - another return
    # could have landed against this same line in between (this same
    # conversation's own earlier confirmed action, or someone else
    # entirely), which would make the previously-checked remaining
    # quantity stale.
    error, parsed = validate_return_payload(sale_item, pending_data)
    if error:
        conversation.pending_action = None
        db.session.commit()
        return {"error": f"This return can no longer be recorded as proposed: {error}"}

    conversation.pending_action = None
    ret = create_return_core(sale_item, parsed, user["id"], source=ActivitySource.ai)

    return {
        "id": ret.id,
        "status": "returned",
        "sale_id": sale_item.sale_id,
        "item": _sale_item_label(sale_item),
        "quantity": ret.quantity,
        "amount": float(sale_item.unit_price) * ret.quantity,
        # None when the sale was unpaid - nothing was refunded, the return
        # only reduced what's still owed on the sale.
        "refund_method": ret.refund_method.value if ret.refund_method else None,
        "refund_reference": ret.refund_reference,
    }


def _propose_create_category(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to POST /api/categories (MUTATE_ROLES).
    if user["role"] not in CATEGORY_MUTATE_ROLES:
        return {"error": "You don't have permission to create categories."}

    given = {
        field: tool_input.get(field) for field in ("name", "description") if tool_input.get(field) not in (None, "")
    }

    error = validate_category_payload(given, partial=True)
    if error:
        return {"error": error}

    missing = []
    if "name" not in given:
        missing.append("name")
    # description is optional data-wise, but must still be explicitly asked
    # about rather than silently skipped - description_not_specified is the
    # same "asked and declined" signal create_sale uses for payment_method,
    # so a bare missing description (not yet asked) is treated differently
    # from an explicit "no description" answer.
    if "description" not in given and not tool_input.get("description_not_specified"):
        missing.append("description")

    if missing:
        return {
            "status": "incomplete",
            "confirmed_so_far": given,
            "missing_fields": missing,
            "next_step": (
                "Everything in confirmed_so_far is already validated - don't ask about it "
                "again. Ask the user for the next field in missing_fields. For description, "
                "ask something like \"Would you like to add a description, or leave it "
                "blank?\" - if they decline, call propose_create_category again with "
                "description_not_specified=true rather than omitting the question entirely."
            ),
        }

    conversation.pending_action = _pending_action_key(
        CREATE_CATEGORY_TOOL_NAME, name=given["name"], description=given.get("description")
    )
    db.session.commit()

    return {
        "name": given["name"],
        "description": given.get("description"),
        "next_step": (
            "Present these details to the user in plain language (say 'No description' if "
            "none was given) and ask them to confirm. Do not call create_category in this "
            "same reply - wait for their next message."
        ),
    }


def _create_category(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in CATEGORY_MUTATE_ROLES:
        return {"error": "You don't have permission to create categories."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != CREATE_CATEGORY_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call "
                "propose_create_category first, present the category details to the user, and "
                "only call create_category after they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    data = {k: v for k, v in pending.items() if k != "tool"}
    conversation.pending_action = None

    if _recent_duplicate_create(user["id"], "category.created", f"Created category '{data['name']}'"):
        db.session.commit()
        return _duplicate_create_error(f"category ('{data['name']}')")

    category, error = create_category_core(data, user["id"], source=ActivitySource.ai)
    if error:
        # Shouldn't normally happen since propose already validated this
        # exact payload, but stay defensive rather than assume it can't.
        db.session.commit()
        return {"error": error}

    return {"status": "created", **serialize_category(category)}


def _propose_edit_category(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to PUT /api/categories/<id> (MUTATE_ROLES).
    if user["role"] not in CATEGORY_MUTATE_ROLES:
        return {"error": "You don't have permission to edit categories."}

    category, error = _resolve_entity_by_id_or_name(tool_input, "category_id", "category_name", Category, "category")
    if error:
        return error

    given = {
        field: tool_input.get(field) for field in ("name", "description") if tool_input.get(field) not in (None, "")
    }

    error = validate_category_payload(given, partial=True)
    if error:
        return {"error": error}

    changes = {
        field: {"before": getattr(category, field), "after": new_value}
        for field, new_value in given.items()
        if new_value != getattr(category, field)
    }
    if not changes:
        return {
            "error": (
                "No changes given, or the given value(s) already match the current record. "
                "Ask the user what they'd like to change."
            )
        }

    conversation.pending_action = _pending_action_key(
        EDIT_CATEGORY_TOOL_NAME,
        category_id=category.id,
        changes={field: diff["after"] for field, diff in changes.items()},
    )
    db.session.commit()

    return {
        "id": category.id,
        "name": category.name,
        "changes": changes,
        "next_step": (
            "Present the change(s) to the user as before -> after, and ask them to confirm. "
            "Do not call edit_category in this same reply - wait for their next message."
        ),
    }


def _edit_category(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in CATEGORY_MUTATE_ROLES:
        return {"error": "You don't have permission to edit categories."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != EDIT_CATEGORY_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call propose_edit_category "
                "first, present the change(s) to the user, and only call edit_category after "
                "they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    category = Category.query.get(pending["category_id"])
    conversation.pending_action = None
    if not category:
        db.session.commit()
        return {"error": f"Category {pending['category_id']} no longer exists."}

    error = update_category_core(category, pending["changes"], user["id"], source=ActivitySource.ai)
    if error:
        db.session.commit()
        return {"error": f"This edit can no longer be applied as proposed: {error}"}

    return {"status": "updated", **serialize_category(category)}


def _propose_delete_category(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to DELETE /api/categories/<id> (MUTATE_ROLES).
    if user["role"] not in CATEGORY_MUTATE_ROLES:
        return {"error": "You don't have permission to delete categories."}

    category, error = _resolve_entity_by_id_or_name(tool_input, "category_id", "category_name", Category, "category")
    if error:
        return error

    # Blocks outright, same as DELETE /api/categories/<id> - a category
    # with dependent products is never just warned about, this refuses the
    # proposal entirely rather than letting it reach a pending confirmation.
    blocked = check_category_deletable(category)
    if blocked:
        return {"error": blocked}

    conversation.pending_action = _pending_action_key(DELETE_CATEGORY_TOOL_NAME, category_id=category.id)
    db.session.commit()

    return {
        **serialize_category(category),
        "next_step": (
            "Present this category to the user and ask them to confirm deletion. Do not call "
            "delete_category in this same reply - wait for their next message."
        ),
    }


def _delete_category(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in CATEGORY_MUTATE_ROLES:
        return {"error": "You don't have permission to delete categories."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != DELETE_CATEGORY_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call "
                "propose_delete_category first, present the category to the user, and only "
                "call delete_category after they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    category = Category.query.get(pending["category_id"])
    conversation.pending_action = None
    if not category:
        db.session.commit()
        return {"error": f"Category {pending['category_id']} no longer exists."}

    # Re-checked fresh in case a product was assigned to this category
    # since the proposal.
    blocked = check_category_deletable(category)
    if blocked:
        db.session.commit()
        return {"error": blocked}

    category_name = category.name
    delete_category_core(category, user["id"], source=ActivitySource.ai)

    return {"id": pending["category_id"], "status": "deleted", "name": category_name}


def _propose_create_supplier(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to POST /api/suppliers (MUTATE_ROLES).
    if user["role"] not in SUPPLIER_MUTATE_ROLES:
        return {"error": "You don't have permission to create suppliers."}

    given = {
        field: tool_input.get(field)
        for field in ("name", "contact_person", "email", "phone", "address")
        if tool_input.get(field) not in (None, "")
    }

    error = validate_supplier_payload(given, partial=True)
    if error:
        return {"error": error}

    missing = [field for field in SUPPLIER_REQUIRED_FIELDS if field not in given]
    # contact_person and address are optional data-wise, but must still be
    # explicitly asked about rather than silently skipped - same
    # asked-and-declined pattern propose_create_category uses for
    # description (see description_not_specified there).
    if "contact_person" not in given and not tool_input.get("contact_person_not_specified"):
        missing.append("contact_person")
    if "address" not in given and not tool_input.get("address_not_specified"):
        missing.append("address")

    if missing:
        return {
            "status": "incomplete",
            "confirmed_so_far": given,
            "missing_fields": missing,
            "next_step": (
                "Everything in confirmed_so_far is already validated - don't ask about it "
                "again. Ask the user for the next field in missing_fields, one at a time. For "
                "contact_person, ask something like \"Is there a contact person for this "
                "supplier, or should I skip it?\" - if they decline, call "
                "propose_create_supplier again with contact_person_not_specified=true rather "
                "than omitting the question entirely. For address, ask something like \"Do you "
                "have an address for them, or should I leave it blank?\" - if they decline, "
                "call again with address_not_specified=true."
            ),
        }

    conversation.pending_action = _pending_action_key(CREATE_SUPPLIER_TOOL_NAME, **given)
    db.session.commit()

    response = dict(given)
    response["next_step"] = (
        "Present these details to the user in plain language (say 'No contact person' / 'No "
        "address' for anything declined) and ask them to confirm. Do not call create_supplier "
        "in this same reply - wait for their next message."
    )
    return response


def _create_supplier(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in SUPPLIER_MUTATE_ROLES:
        return {"error": "You don't have permission to create suppliers."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != CREATE_SUPPLIER_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call "
                "propose_create_supplier first, present the supplier details to the user, and "
                "only call create_supplier after they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    data = {k: v for k, v in pending.items() if k != "tool"}
    conversation.pending_action = None

    if _recent_duplicate_create(user["id"], "supplier.created", f"Created supplier '{data['name']}'"):
        db.session.commit()
        return _duplicate_create_error(f"supplier ('{data['name']}')")

    supplier, error = create_supplier_core(data, user["id"], source=ActivitySource.ai)
    if error:
        db.session.commit()
        return {"error": error}

    return {"status": "created", **serialize_supplier(supplier)}


def _propose_edit_supplier(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to PUT /api/suppliers/<id> (MUTATE_ROLES).
    if user["role"] not in SUPPLIER_MUTATE_ROLES:
        return {"error": "You don't have permission to edit suppliers."}

    supplier, error = _resolve_entity_by_id_or_name(tool_input, "supplier_id", "supplier_name", Supplier, "supplier")
    if error:
        return error

    given = {
        field: tool_input.get(field)
        for field in ("name", "contact_person", "email", "phone", "address")
        if tool_input.get(field) not in (None, "")
    }

    error = validate_supplier_payload(given, partial=True)
    if error:
        return {"error": error}

    changes = {
        field: {"before": getattr(supplier, field), "after": new_value}
        for field, new_value in given.items()
        if new_value != getattr(supplier, field)
    }
    if not changes:
        return {
            "error": (
                "No changes given, or the given value(s) already match the current record. "
                "Ask the user what they'd like to change."
            )
        }

    conversation.pending_action = _pending_action_key(
        EDIT_SUPPLIER_TOOL_NAME,
        supplier_id=supplier.id,
        changes={field: diff["after"] for field, diff in changes.items()},
    )
    db.session.commit()

    return {
        "id": supplier.id,
        "name": supplier.name,
        "changes": changes,
        "next_step": (
            "Present the change(s) to the user as before -> after, and ask them to confirm. "
            "Do not call edit_supplier in this same reply - wait for their next message."
        ),
    }


def _edit_supplier(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in SUPPLIER_MUTATE_ROLES:
        return {"error": "You don't have permission to edit suppliers."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != EDIT_SUPPLIER_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call propose_edit_supplier "
                "first, present the change(s) to the user, and only call edit_supplier after "
                "they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    supplier = Supplier.query.get(pending["supplier_id"])
    conversation.pending_action = None
    if not supplier:
        db.session.commit()
        return {"error": f"Supplier {pending['supplier_id']} no longer exists."}

    error = update_supplier_core(supplier, pending["changes"], user["id"], source=ActivitySource.ai)
    if error:
        db.session.commit()
        return {"error": f"This edit can no longer be applied as proposed: {error}"}

    return {"status": "updated", **serialize_supplier(supplier)}


def _propose_delete_supplier(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to DELETE /api/suppliers/<id> (MUTATE_ROLES).
    if user["role"] not in SUPPLIER_MUTATE_ROLES:
        return {"error": "You don't have permission to delete suppliers."}

    supplier, error = _resolve_entity_by_id_or_name(tool_input, "supplier_id", "supplier_name", Supplier, "supplier")
    if error:
        return error

    # Blocks outright, same as DELETE /api/suppliers/<id> - a supplier with
    # purchase order history is never just warned about, this refuses the
    # proposal entirely rather than letting it reach a pending confirmation.
    blocked = check_supplier_deletable(supplier)
    if blocked:
        return {"error": blocked}

    conversation.pending_action = _pending_action_key(DELETE_SUPPLIER_TOOL_NAME, supplier_id=supplier.id)
    db.session.commit()

    return {
        **serialize_supplier(supplier),
        "next_step": (
            "Present this supplier to the user and ask them to confirm deletion. Do not call "
            "delete_supplier in this same reply - wait for their next message."
        ),
    }


def _delete_supplier(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in SUPPLIER_MUTATE_ROLES:
        return {"error": "You don't have permission to delete suppliers."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != DELETE_SUPPLIER_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call "
                "propose_delete_supplier first, present the supplier to the user, and only "
                "call delete_supplier after they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    supplier = Supplier.query.get(pending["supplier_id"])
    conversation.pending_action = None
    if not supplier:
        db.session.commit()
        return {"error": f"Supplier {pending['supplier_id']} no longer exists."}

    # Re-checked fresh in case a purchase order was placed with this
    # supplier since the proposal.
    blocked = check_supplier_deletable(supplier)
    if blocked:
        db.session.commit()
        return {"error": blocked}

    supplier_name = supplier.name
    delete_supplier_core(supplier, user["id"], source=ActivitySource.ai)

    return {"id": pending["supplier_id"], "status": "deleted", "name": supplier_name}


def _propose_create_customer(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to POST /api/customers (MUTATE_ROLES).
    if user["role"] not in CUSTOMER_MUTATE_ROLES:
        return {"error": "You don't have permission to create customers."}

    given = {
        field: tool_input.get(field)
        for field in ("name", "contact_person", "email", "phone", "address")
        if tool_input.get(field) not in (None, "")
    }
    # Every customer created going forward is 'corporate' - 'walk_in' never
    # reflected anything real (an actual walk-in sale never creates a
    # customer record at all, see check_customer_deletable's docstring) and
    # is no longer a choice the user is asked about here.
    given["type"] = "corporate"

    error = validate_customer_payload(given, partial=True)
    if error:
        return {"error": error}

    missing = [field for field in CUSTOMER_REQUIRED_FIELDS if field != "type" and field not in given]
    # contact_person and address are optional data-wise, but must still be
    # explicitly asked about rather than silently skipped - same
    # asked-and-declined pattern propose_create_category uses for
    # description (see description_not_specified there).
    if "contact_person" not in given and not tool_input.get("contact_person_not_specified"):
        missing.append("contact_person")
    if "address" not in given and not tool_input.get("address_not_specified"):
        missing.append("address")

    if missing:
        return {
            "status": "incomplete",
            "confirmed_so_far": given,
            "missing_fields": missing,
            "next_step": (
                "Everything in confirmed_so_far is already validated - don't ask about it "
                "again. type is always 'corporate' now and is never something to ask the user "
                "about. Ask the user for the next field in missing_fields, one at a time. For "
                "contact_person, ask something like \"Is there a contact person for this "
                "customer, or should I skip it?\" - if they decline, call "
                "propose_create_customer again with contact_person_not_specified=true rather "
                "than omitting the question entirely. For address, ask something like \"Do you "
                "have an address for them, or should I leave it blank?\" - if they decline, "
                "call again with address_not_specified=true."
            ),
        }

    conversation.pending_action = _pending_action_key(CREATE_CUSTOMER_TOOL_NAME, **given)
    db.session.commit()

    response = dict(given)
    response["next_step"] = (
        "Present these details to the user in plain language (say 'No contact person' / 'No "
        "address' for anything declined) and ask them to confirm. Do not call create_customer "
        "in this same reply - wait for their next message."
    )
    return response


def _create_customer(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in CUSTOMER_MUTATE_ROLES:
        return {"error": "You don't have permission to create customers."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != CREATE_CUSTOMER_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call "
                "propose_create_customer first, present the customer details to the user, and "
                "only call create_customer after they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    data = {k: v for k, v in pending.items() if k != "tool"}
    conversation.pending_action = None

    if _recent_duplicate_create(user["id"], "customer.created", f"Created customer '{data['name']}'"):
        db.session.commit()
        return _duplicate_create_error(f"customer ('{data['name']}')")

    customer, error = create_customer_core(data, user["id"], source=ActivitySource.ai)
    if error:
        db.session.commit()
        return {"error": error}

    return {"status": "created", **serialize_customer(customer)}


def _propose_edit_customer(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to PUT /api/customers/<id> (MUTATE_ROLES).
    if user["role"] not in CUSTOMER_MUTATE_ROLES:
        return {"error": "You don't have permission to edit customers."}

    customer, error = _resolve_entity_by_id_or_name(tool_input, "customer_id", "customer_name", Customer, "customer")
    if error:
        return error

    given = {
        field: tool_input.get(field)
        for field in ("name", "type", "contact_person", "email", "phone", "address")
        if tool_input.get(field) not in (None, "")
    }

    error = validate_customer_payload(given, partial=True)
    if error:
        return {"error": error}

    changes = {}
    for field, new_value in given.items():
        current_value = customer.type.value if field == "type" else getattr(customer, field)
        if new_value != current_value:
            changes[field] = {"before": current_value, "after": new_value}
    if not changes:
        return {
            "error": (
                "No changes given, or the given value(s) already match the current record. "
                "Ask the user what they'd like to change."
            )
        }

    conversation.pending_action = _pending_action_key(
        EDIT_CUSTOMER_TOOL_NAME,
        customer_id=customer.id,
        changes={field: diff["after"] for field, diff in changes.items()},
    )
    db.session.commit()

    return {
        "id": customer.id,
        "name": customer.name,
        "changes": changes,
        "next_step": (
            "Present the change(s) to the user as before -> after, and ask them to confirm. "
            "Do not call edit_customer in this same reply - wait for their next message."
        ),
    }


def _edit_customer(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in CUSTOMER_MUTATE_ROLES:
        return {"error": "You don't have permission to edit customers."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != EDIT_CUSTOMER_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call propose_edit_customer "
                "first, present the change(s) to the user, and only call edit_customer after "
                "they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    customer = Customer.query.get(pending["customer_id"])
    conversation.pending_action = None
    if not customer:
        db.session.commit()
        return {"error": f"Customer {pending['customer_id']} no longer exists."}

    error = update_customer_core(customer, pending["changes"], user["id"], source=ActivitySource.ai)
    if error:
        db.session.commit()
        return {"error": f"This edit can no longer be applied as proposed: {error}"}

    return {"status": "updated", **serialize_customer(customer)}


def _propose_delete_customer(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to DELETE /api/customers/<id> (MUTATE_ROLES).
    if user["role"] not in CUSTOMER_MUTATE_ROLES:
        return {"error": "You don't have permission to delete customers."}

    customer, error = _resolve_entity_by_id_or_name(tool_input, "customer_id", "customer_name", Customer, "customer")
    if error:
        return error

    # Blocks outright, same as DELETE /api/customers/<id> - a customer with
    # sales history is never just warned about, this refuses the proposal
    # entirely rather than letting it reach a pending confirmation.
    blocked = check_customer_deletable(customer)
    if blocked:
        return {"error": blocked}

    conversation.pending_action = _pending_action_key(DELETE_CUSTOMER_TOOL_NAME, customer_id=customer.id)
    db.session.commit()

    return {
        **serialize_customer(customer),
        "next_step": (
            "Present this customer to the user and ask them to confirm deletion. Do not call "
            "delete_customer in this same reply - wait for their next message."
        ),
    }


def _delete_customer(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in CUSTOMER_MUTATE_ROLES:
        return {"error": "You don't have permission to delete customers."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != DELETE_CUSTOMER_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call "
                "propose_delete_customer first, present the customer to the user, and only "
                "call delete_customer after they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    customer = Customer.query.get(pending["customer_id"])
    conversation.pending_action = None
    if not customer:
        db.session.commit()
        return {"error": f"Customer {pending['customer_id']} no longer exists."}

    # Re-checked fresh in case a sale was recorded for this customer since
    # the proposal.
    blocked = check_customer_deletable(customer)
    if blocked:
        db.session.commit()
        return {"error": blocked}

    customer_name = customer.name
    delete_customer_core(customer, user["id"], source=ActivitySource.ai)

    return {"id": pending["customer_id"], "status": "deleted", "name": customer_name}


def _propose_create_product(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to POST /api/products (MUTATE_ROLES).
    if user["role"] not in PRODUCT_MUTATE_ROLES:
        return {"error": "You don't have permission to create products."}

    given = {
        field: tool_input.get(field)
        for field in ("name", "selling_price")
        if tool_input.get(field) not in (None, "")
    }

    missing = [
        field
        for field in PRODUCT_REQUIRED_FIELDS
        if field not in ("cost_price", "category_id") and field not in given
    ]

    # description and reorder_level are optional data-wise, but must still
    # be explicitly asked about rather than silently skipped - same
    # asked-and-declined pattern used throughout (see
    # description_not_specified on propose_create_category). category is
    # NOT optional - every product must be classified, matching the manual
    # Add Product form's own required category field - there is no decline
    # option for it.
    if tool_input.get("description") not in (None, ""):
        given["description"] = tool_input["description"]
    elif not tool_input.get("description_not_specified"):
        missing.append("description")

    category_name = (tool_input.get("category_name") or "").strip()
    category = None
    if category_name:
        category, error = _find_category_by_name(category_name)
        if error:
            return error
        given["category_id"] = category.id
    else:
        missing.append("category")

    if tool_input.get("reorder_level") not in (None, ""):
        given["reorder_level"] = tool_input["reorder_level"]
    elif tool_input.get("reorder_level_not_specified"):
        given["reorder_level"] = 0
    else:
        missing.append("reorder_level")

    # stock_quantity is deliberately never asked about here (see the tool's
    # own description) - it's accepted only if explicitly given, and
    # otherwise defaults to 0 via create_product_core, matching the manual
    # Add Product form's own pre-filled-but-optional starting value.
    if tool_input.get("stock_quantity") not in (None, ""):
        given["stock_quantity"] = tool_input["stock_quantity"]

    supplier_link = None
    supplier_name = (tool_input.get("supplier_name") or "").strip()
    supplier_cost = tool_input.get("supplier_cost_price")
    if supplier_name and supplier_cost not in (None, ""):
        supplier, error = _find_supplier_by_name(supplier_name)
        if error:
            return error
        cost_error = validate_cost_price({"cost_price": supplier_cost})
        if cost_error:
            return {"error": f"supplier_cost_price {cost_error}"}
        supplier_link = {"supplier_id": supplier.id, "supplier_name": supplier.name, "cost_price": float(supplier_cost)}
    elif supplier_name or supplier_cost not in (None, ""):
        return {
            "error": (
                "supplier_name and supplier_cost_price are both needed together to link a "
                "supplier - ask the user for whichever is still missing, or skip this entirely."
            )
        }
    elif not tool_input.get("supplier_not_specified"):
        missing.append("supplier")

    error = validate_product_payload(given, partial=True)
    if error:
        return {"error": error}

    if missing:
        return {
            "status": "incomplete",
            "confirmed_so_far": given,
            "missing_fields": missing,
            "next_step": (
                "Everything in confirmed_so_far is already validated - don't ask about it "
                "again. Ask the user for the next field in missing_fields, one at a time. "
                "Never ask about or accept a starting stock_quantity - it's not in "
                "missing_fields and never will be; stock starts at 0 and only changes "
                "afterward via a Purchase Order or a sale. category is required - there is no "
                "decline option for it, keep asking until you have a real category_name that "
                "resolves. For description/reorder_level, ask plainly whether they want one "
                "and accept a decline (description_not_specified / "
                "reorder_level_not_specified). For supplier, ask whether to link one now and "
                "at what cost (supplier_not_specified to skip) - see the supplier_cost_price "
                "field's own description for a hard rule about where that price must come "
                "from."
            ),
        }

    # cost_price is never asked about or exposed - matches the manual Add
    # Product form exactly (hardcoded 0 there too; real cost now lives
    # solely in per-supplier links).
    payload = dict(given)
    payload["cost_price"] = 0

    pending_extra = dict(payload)
    if supplier_link:
        pending_extra["supplier_link"] = supplier_link

    conversation.pending_action = _pending_action_key(CREATE_PRODUCT_TOOL_NAME, **pending_extra)
    db.session.commit()

    response = dict(given)
    if category is not None:
        response["category"] = category.name
        del response["category_id"]
    if supplier_link:
        response["supplier"] = supplier_link["supplier_name"]
        response["supplier_cost_price"] = supplier_link["cost_price"]
    response["next_step"] = (
        "Present these details to the user in plain language (say 'No description'/'No "
        "category'/'No supplier link' for anything declined, and mention stock starts at 0) "
        "and ask them to confirm. Do not call create_product in this same reply - wait for "
        "their next message."
    )
    return response


def _create_product(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in PRODUCT_MUTATE_ROLES:
        return {"error": "You don't have permission to create products."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != CREATE_PRODUCT_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call "
                "propose_create_product first, present the product details to the user, and "
                "only call create_product after they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    supplier_link = pending.pop("supplier_link", None)
    data = {k: v for k, v in pending.items() if k != "tool"}
    conversation.pending_action = None

    if _recent_duplicate_create(user["id"], "product.created", f"Created product '{data['name']}'"):
        db.session.commit()
        return _duplicate_create_error(f"product ('{data['name']}')")

    product, error = create_product_core(data, user["id"], source=ActivitySource.ai)
    if error:
        # Shouldn't normally happen since propose already validated this
        # exact payload, but stay defensive rather than assume it can't.
        db.session.commit()
        return {"error": error}

    result = {"status": "created", **serialize_product(product)}

    if supplier_link:
        supplier = Supplier.query.get(supplier_link["supplier_id"])
        if not supplier:
            # The product itself was created successfully - report that
            # plainly rather than treating the whole action as failed just
            # because the supplier disappeared between propose and confirm.
            result["supplier_link_error"] = "The selected supplier no longer exists."
        else:
            link, link_error = create_product_supplier_link_core(
                product, supplier, supplier_link["cost_price"], user["id"], source=ActivitySource.ai
            )
            if link_error:
                result["supplier_link_error"] = link_error
            else:
                result["supplier"] = supplier.name
                result["supplier_cost_price"] = float(link.cost_price)

    # A natural follow-up, not a blocking part of creation - the product
    # already exists at this point regardless of how the user answers.
    result["next_step"] = (
        "The product has been created - present the details above as confirmation first. "
        "Then, as a separate, natural follow-up (not a requirement), ask whether they'd like "
        "to set up bulk/tiered pricing for it, e.g. \"Would you like to add bulk pricing for "
        "this product - like a lower price per unit when someone buys 10 or more? (or skip)\". "
        "If they want one, use propose_add_price_tier with this product's id, a quantity "
        "threshold, and the per-unit price at that threshold - call it again for each "
        "additional tier they want. If they decline or don't engage with the question, drop it "
        "and move on without insisting."
    )

    return result


def _propose_edit_product(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to PUT /api/products/<id> (MUTATE_ROLES).
    if user["role"] not in PRODUCT_MUTATE_ROLES:
        return {"error": "You don't have permission to edit products."}

    # Rejected outright, exactly like PUT /api/products/<id> - stock only
    # ever changes via a Purchase Order (receiving) or a sale, never a
    # direct edit, no exceptions.
    if "stock_quantity" in tool_input:
        return {
            "error": (
                "stock_quantity can never be changed through this tool - stock only changes "
                "via a Purchase Order (receiving) or recording a sale, never a direct edit. "
                "Tell the user that plainly and suggest one of those instead - do not retry "
                "this with a different value or phrasing."
            )
        }

    product, error = _resolve_entity_by_id_or_name(tool_input, "product_id", "product_name", Product, "product")
    if error:
        return error

    given = {
        field: tool_input.get(field)
        for field in ("name", "description", "selling_price", "reorder_level")
        if tool_input.get(field) not in (None, "")
    }

    category_name = (tool_input.get("category_name") or "").strip()
    category = None
    if category_name:
        category, error = _find_category_by_name(category_name)
        if error:
            return error
        given["category_id"] = category.id

    error = validate_product_payload(given, partial=True)
    if error:
        return {"error": error}

    changes = {}
    for field, new_value in given.items():
        if field == "category_id":
            before_name = product.category.name if product.category else None
            if category.name != before_name:
                changes["category"] = {"before": before_name, "after": category.name}
            continue
        current_value = getattr(product, field)
        if field == "selling_price":
            current_value = float(current_value)
        if new_value != current_value:
            changes[field] = {"before": current_value, "after": new_value}

    supplier_change = None
    supplier_name = (tool_input.get("supplier_name") or "").strip()
    supplier_cost = tool_input.get("supplier_cost_price")
    if supplier_name or supplier_cost not in (None, ""):
        if not supplier_name or supplier_cost in (None, ""):
            return {
                "error": (
                    "supplier_name and supplier_cost_price are both needed together to link or "
                    "re-price a supplier - ask the user for whichever is still missing."
                )
            }
        supplier, error = _find_supplier_by_name(supplier_name)
        if error:
            return error
        cost_error = validate_cost_price({"cost_price": supplier_cost})
        if cost_error:
            return {"error": f"supplier_cost_price {cost_error}"}
        existing_link = ProductSupplier.query.filter_by(product_id=product.id, supplier_id=supplier.id).first()
        before_cost = float(existing_link.cost_price) if existing_link else None
        if before_cost != float(supplier_cost):
            supplier_change = {
                "supplier_id": supplier.id,
                "supplier_name": supplier.name,
                "before_cost_price": before_cost,
                "after_cost_price": float(supplier_cost),
                "already_linked": existing_link is not None,
            }

    if not changes and not supplier_change:
        return {
            "error": (
                "No changes given, or the given value(s) already match the current record. "
                "Ask the user what they'd like to change."
            )
        }

    pending_extra = {"product_id": product.id}
    field_updates = {field: diff["after"] for field, diff in changes.items() if field != "category"}
    if "category" in changes:
        field_updates["category_id"] = category.id
    if field_updates:
        pending_extra["changes"] = field_updates
    if supplier_change:
        pending_extra["supplier_change"] = {
            "supplier_id": supplier_change["supplier_id"],
            "cost_price": supplier_change["after_cost_price"],
        }

    conversation.pending_action = _pending_action_key(EDIT_PRODUCT_TOOL_NAME, **pending_extra)
    db.session.commit()

    response = {"id": product.id, "name": product.name}
    if changes:
        response["changes"] = changes
    if supplier_change:
        response["supplier_change"] = supplier_change
    response["next_step"] = (
        "Present the change(s) to the user as before -> after (including any supplier_change), "
        "and ask them to confirm. If supplier_change.already_linked is true, say so explicitly - "
        "e.g. \"[supplier] is already linked to this product at RM[before_cost_price], I'll "
        "update it to RM[after_cost_price]\" - and never describe it as adding a new link, even "
        "if the user's own wording said \"add\" or \"link\". If already_linked is false, this is "
        "a brand new link - present it as such. Do not call edit_product in this same reply - "
        "wait for their next message."
    )
    return response


def _edit_product(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in PRODUCT_MUTATE_ROLES:
        return {"error": "You don't have permission to edit products."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != EDIT_PRODUCT_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call propose_edit_product "
                "first, present the change(s) to the user, and only call edit_product after "
                "they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    product = Product.query.get(pending["product_id"])
    conversation.pending_action = None
    if not product:
        db.session.commit()
        return {"error": f"Product {pending['product_id']} no longer exists."}

    field_updates = pending.get("changes") or {}
    error = update_product_core(product, field_updates, user["id"], source=ActivitySource.ai) if field_updates else None
    if error:
        db.session.commit()
        return {"error": f"This edit can no longer be applied as proposed: {error}"}

    result = {"status": "updated", **serialize_product(product)}

    supplier_change = pending.get("supplier_change")
    if supplier_change:
        supplier = Supplier.query.get(supplier_change["supplier_id"])
        if not supplier:
            result["supplier_link_error"] = "The selected supplier no longer exists."
        else:
            existing_link = ProductSupplier.query.filter_by(product_id=product.id, supplier_id=supplier.id).first()
            if existing_link:
                link_error = update_product_supplier_cost_core(
                    existing_link, supplier_change["cost_price"], user["id"], source=ActivitySource.ai
                )
            else:
                _, link_error = create_product_supplier_link_core(
                    product, supplier, supplier_change["cost_price"], user["id"], source=ActivitySource.ai
                )
            if link_error:
                result["supplier_link_error"] = link_error
            else:
                result["supplier"] = supplier.name
                result["supplier_cost_price"] = supplier_change["cost_price"]

    return result


def _propose_delete_product(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to DELETE /api/products/<id> (MUTATE_ROLES).
    if user["role"] not in PRODUCT_MUTATE_ROLES:
        return {"error": "You don't have permission to delete products."}

    product, error = _resolve_entity_by_id_or_name(tool_input, "product_id", "product_name", Product, "product")
    if error:
        return error

    # Blocks outright, same as DELETE /api/products/<id> - a product with
    # sales/stock/PO history is never just warned about, this refuses the
    # proposal entirely rather than letting it reach a pending confirmation.
    blocked = check_product_deletable(product)
    if blocked:
        return {"error": blocked}

    conversation.pending_action = _pending_action_key(DELETE_PRODUCT_TOOL_NAME, product_id=product.id)
    db.session.commit()

    return {
        **serialize_product(product),
        "next_step": (
            "Present this product to the user and ask them to confirm deletion. Do not call "
            "delete_product in this same reply - wait for their next message."
        ),
    }


def _delete_product(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in PRODUCT_MUTATE_ROLES:
        return {"error": "You don't have permission to delete products."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != DELETE_PRODUCT_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call "
                "propose_delete_product first, present the product to the user, and only call "
                "delete_product after they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    product = Product.query.get(pending["product_id"])
    conversation.pending_action = None
    if not product:
        db.session.commit()
        return {"error": f"Product {pending['product_id']} no longer exists."}

    # Re-checked fresh in case history was recorded for this product since
    # the proposal.
    blocked = check_product_deletable(product)
    if blocked:
        db.session.commit()
        return {"error": blocked}

    product_name = product.name
    delete_product_core(product, user["id"], source=ActivitySource.ai)

    return {"id": pending["product_id"], "status": "deleted", "name": product_name}


def _propose_create_service(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to POST /api/services (MUTATE_ROLES).
    if user["role"] not in SERVICE_MUTATE_ROLES:
        return {"error": "You don't have permission to create services."}

    given = {
        field: tool_input.get(field) for field in ("name", "price") if tool_input.get(field) not in (None, "")
    }

    missing = [field for field in SERVICE_REQUIRED_FIELDS if field not in given]

    if tool_input.get("description") not in (None, ""):
        given["description"] = tool_input["description"]
    elif not tool_input.get("description_not_specified"):
        missing.append("description")

    error = validate_service_payload(given, partial=True)
    if error:
        return {"error": error}

    if missing:
        return {
            "status": "incomplete",
            "confirmed_so_far": given,
            "missing_fields": missing,
            "next_step": (
                "Everything in confirmed_so_far is already validated - don't ask about it "
                "again. Ask the user for the next field in missing_fields, one at a time. For "
                "description, ask something like \"Would you like to add a description, or "
                "leave it blank?\" - if they decline, call propose_create_service again with "
                "description_not_specified=true rather than omitting the question entirely."
            ),
        }

    conversation.pending_action = _pending_action_key(CREATE_SERVICE_TOOL_NAME, **given)
    db.session.commit()

    response = dict(given)
    response["next_step"] = (
        "Present these details to the user in plain language (say 'No description' if none "
        "was given) and ask them to confirm. Do not call create_service in this same reply - "
        "wait for their next message."
    )
    return response


def _create_service(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in SERVICE_MUTATE_ROLES:
        return {"error": "You don't have permission to create services."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != CREATE_SERVICE_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call "
                "propose_create_service first, present the service details to the user, and "
                "only call create_service after they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    data = {k: v for k, v in pending.items() if k != "tool"}
    conversation.pending_action = None

    if _recent_duplicate_create(user["id"], "service.created", f"Created service '{data['name']}'"):
        db.session.commit()
        return _duplicate_create_error(f"service ('{data['name']}')")

    service, error = create_service_core(data, user["id"], source=ActivitySource.ai)
    if error:
        db.session.commit()
        return {"error": error}

    return {"status": "created", **serialize_service(service)}


def _propose_edit_service(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to PUT /api/services/<id> (MUTATE_ROLES).
    if user["role"] not in SERVICE_MUTATE_ROLES:
        return {"error": "You don't have permission to edit services."}

    service, error = _resolve_entity_by_id_or_name(tool_input, "service_id", "service_name", Service, "service")
    if error:
        return error

    given = {
        field: tool_input.get(field)
        for field in ("name", "description", "price")
        if tool_input.get(field) not in (None, "")
    }

    error = validate_service_payload(given, partial=True)
    if error:
        return {"error": error}

    changes = {}
    for field, new_value in given.items():
        current_value = getattr(service, field)
        if field == "price":
            current_value = float(current_value)
        if new_value != current_value:
            changes[field] = {"before": current_value, "after": new_value}
    if not changes:
        return {
            "error": (
                "No changes given, or the given value(s) already match the current record. "
                "Ask the user what they'd like to change."
            )
        }

    conversation.pending_action = _pending_action_key(
        EDIT_SERVICE_TOOL_NAME,
        service_id=service.id,
        changes={field: diff["after"] for field, diff in changes.items()},
    )
    db.session.commit()

    return {
        "id": service.id,
        "name": service.name,
        "changes": changes,
        "next_step": (
            "Present the change(s) to the user as before -> after, and ask them to confirm. "
            "Do not call edit_service in this same reply - wait for their next message."
        ),
    }


def _edit_service(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in SERVICE_MUTATE_ROLES:
        return {"error": "You don't have permission to edit services."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != EDIT_SERVICE_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call propose_edit_service "
                "first, present the change(s) to the user, and only call edit_service after "
                "they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    service = Service.query.get(pending["service_id"])
    conversation.pending_action = None
    if not service:
        db.session.commit()
        return {"error": f"Service {pending['service_id']} no longer exists."}

    error = update_service_core(service, pending["changes"], user["id"], source=ActivitySource.ai)
    if error:
        db.session.commit()
        return {"error": f"This edit can no longer be applied as proposed: {error}"}

    return {"status": "updated", **serialize_service(service)}


def _propose_delete_service(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to DELETE /api/services/<id> (MUTATE_ROLES).
    if user["role"] not in SERVICE_MUTATE_ROLES:
        return {"error": "You don't have permission to delete services."}

    service, error = _resolve_entity_by_id_or_name(tool_input, "service_id", "service_name", Service, "service")
    if error:
        return error

    blocked = check_service_deletable(service)
    if blocked:
        return {"error": blocked}

    conversation.pending_action = _pending_action_key(DELETE_SERVICE_TOOL_NAME, service_id=service.id)
    db.session.commit()

    return {
        **serialize_service(service),
        "next_step": (
            "Present this service to the user and ask them to confirm deletion. Do not call "
            "delete_service in this same reply - wait for their next message."
        ),
    }


def _delete_service(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in SERVICE_MUTATE_ROLES:
        return {"error": "You don't have permission to delete services."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != DELETE_SERVICE_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call "
                "propose_delete_service first, present the service to the user, and only call "
                "delete_service after they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    service = Service.query.get(pending["service_id"])
    conversation.pending_action = None
    if not service:
        db.session.commit()
        return {"error": f"Service {pending['service_id']} no longer exists."}

    blocked = check_service_deletable(service)
    if blocked:
        db.session.commit()
        return {"error": blocked}

    service_name = service.name
    delete_service_core(service, user["id"], source=ActivitySource.ai)

    return {"id": pending["service_id"], "status": "deleted", "name": service_name}


def _propose_add_price_tier(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to POST /products/<id>/price-tiers (MUTATE_ROLES).
    if user["role"] not in PRICE_TIER_MUTATE_ROLES:
        return {"error": "You don't have permission to add price tiers."}

    product, error = _resolve_entity_by_id_or_name(tool_input, "product_id", "product_name", Product, "product")
    if error:
        return error

    given = {
        field: tool_input.get(field)
        for field in ("min_quantity", "unit_price")
        if tool_input.get(field) not in (None, "")
    }

    error = validate_tier_payload(product.id, given, partial=True)
    if error:
        return {"error": error}

    missing = [field for field in ("min_quantity", "unit_price") if field not in given]
    if missing:
        return {
            "status": "incomplete",
            "confirmed_so_far": given,
            "missing_fields": missing,
            "next_step": (
                "Everything in confirmed_so_far is already validated - don't ask about it "
                "again. Ask the user for the next field in missing_fields, then call "
                "propose_add_price_tier again with everything gathered so far (including "
                "product_id or product_name)."
            ),
        }

    conversation.pending_action = _pending_action_key(
        ADD_PRICE_TIER_TOOL_NAME,
        product_id=product.id,
        min_quantity=given["min_quantity"],
        unit_price=given["unit_price"],
    )
    db.session.commit()

    return {
        "product": product.name,
        "min_quantity": given["min_quantity"],
        "unit_price": given["unit_price"],
        "next_step": (
            "Present this tier to the user (e.g. 'buy X or more and pay RM Y each') and ask them "
            "to confirm. Do not call add_price_tier in this same reply - wait for their next "
            "message."
        ),
    }


def _add_price_tier(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in PRICE_TIER_MUTATE_ROLES:
        return {"error": "You don't have permission to add price tiers."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != ADD_PRICE_TIER_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call "
                "propose_add_price_tier first, present the tier to the user, and only call "
                "add_price_tier after they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    product = Product.query.get(pending["product_id"])
    conversation.pending_action = None
    if not product:
        db.session.commit()
        return {"error": f"Product {pending['product_id']} no longer exists."}

    data = {"min_quantity": pending["min_quantity"], "unit_price": pending["unit_price"]}
    tier, error = create_price_tier_core(product, data, user["id"], source=ActivitySource.ai)
    if error:
        db.session.commit()
        return {"error": error}

    return {"status": "created", "product": product.name, **serialize_tier(tier)}


def _load_po_draft(conversation):
    """The in-progress create_purchase_order state accumulated so far this
    flow, or {} if there isn't one (or it's unreadable). See
    ChatConversation.pending_po_draft - same shape/purpose as
    _load_sale_draft, for a different resource.
    """
    if not conversation.pending_po_draft:
        return {}
    try:
        return json.loads(conversation.pending_po_draft)
    except (TypeError, ValueError):
        return {}


def _save_po_draft(conversation, draft):
    conversation.pending_po_draft = json.dumps(draft)
    db.session.commit()


def _parse_po_quantity(value):
    """Same whole-number-positive parsing rule every REST route's own
    private _parse_positive_int already applies (products.py,
    purchase_orders.py, price_tiers.py) - duplicated locally rather than
    importing a private helper, matching how those route files each already
    carry their own copy rather than sharing one.
    """
    if isinstance(value, bool):
        return None, "must be an integer"
    try:
        as_float = float(value)
    except (TypeError, ValueError):
        return None, "must be an integer"
    if not as_float.is_integer():
        return None, "must be a whole number, not a fraction"
    parsed = int(as_float)
    if parsed <= 0:
        return None, "must be a positive integer"
    return parsed, None


def _propose_create_purchase_order(tool_input, user, conversation, pending_action_at_turn_start):
    # Gated identically to POST /api/purchase-orders (MUTATE_ROLES) - same
    # tuple receive_purchase_order already uses (sales_manager has zero
    # access to purchase orders at all, not even view).
    if user["role"] not in PO_MUTATE_ROLES:
        return {"error": "You don't have permission to create purchase orders."}

    draft = {} if tool_input.get("reset") else _load_po_draft(conversation)
    items_by_product = {item["product_id"]: item for item in draft.get("items", [])}

    # ---------- drop any items the user wants removed (e.g. to resolve a
    # supplier conflict below by splitting into a separate order) ----------
    raw_removals = tool_input.get("remove_items")
    if raw_removals:
        if not isinstance(raw_removals, list):
            return {"error": "remove_items must be a list."}
        for raw_entry in raw_removals:
            entry = str(raw_entry if raw_entry is not None else "").strip()
            if not entry:
                return {"error": "remove_items entries must be non-empty product names or numeric IDs."}
            # A bare numeric entry (e.g. "15", or an int the model sent
            # directly) is treated as a product_id, not a name - lets the
            # user say "remove product 15" as reliably as "remove the
            # stapler".
            if entry.isdigit():
                product, error = _find_product_by_id_or_name(int(entry), None)
            else:
                product, error = _find_product_by_name(entry)
            if error:
                return error
            items_by_product.pop(product.id, None)

    # ---------- an optional preferred supplier - a convenience for
    # resolving a conflict ("use Acme for the whole order") or just steering
    # the auto-suggestion, never a prerequisite for adding items at all
    # (unlike before). Re-applied to EVERY item currently in the draft, not
    # just ones named this call, so a single "use Acme" instruction can
    # resolve a conflict across the whole order in one step. ----------
    preferred_supplier = None
    preferred_supplier_name = (tool_input.get("supplier_name") or "").strip()
    if preferred_supplier_name:
        preferred_supplier, error = _find_supplier_by_name(preferred_supplier_name)
        if error:
            return error

    # ---------- resolve any new items this call - each one independently
    # auto-suggests its cheapest linked supplier (or preferred_supplier
    # above, if that supplier actually carries it). unit_cost is never asked
    # from or supplied by you - matches PurchaseOrderModal's own locked
    # unit-cost field, just resolved per-product now instead of per-order. ----------
    raw_items = tool_input.get("items")
    if raw_items:
        if not isinstance(raw_items, list):
            return {"error": "items must be a list."}
        for index, raw_item in enumerate(raw_items):
            if not isinstance(raw_item, dict):
                return {"error": f"items[{index}] must be an object."}
            product_id = raw_item.get("product_id")
            product_name = (raw_item.get("product_name") or "").strip()
            if product_id is None and not product_name:
                return {"error": f"items[{index}]: either product_id or product_name is required."}
            product, error = _find_product_by_id_or_name(product_id, product_name)
            if error:
                return {
                    "error": f"items[{index}]: {error['error']}",
                    **{k: v for k, v in error.items() if k != "error"},
                }
            quantity, qty_error = _parse_po_quantity(raw_item.get("quantity"))
            if qty_error:
                return {"error": f"items[{index}].quantity {qty_error}."}

            links = ProductSupplier.query.filter_by(product_id=product.id).all()
            if not links:
                return {
                    "error": (
                        f"items[{index}]: '{product.name}' has no supplier linked at any cost, "
                        "so it can't be ordered through this tool yet - that needs to be set up "
                        "from the Products page first."
                    )
                }
            links_sorted = sorted(links, key=lambda link: float(link.cost_price))
            chosen = links_sorted[0]
            if preferred_supplier is not None:
                match = next((link for link in links_sorted if link.supplier_id == preferred_supplier.id), None)
                if match is not None:
                    chosen = match
                # else: preferred supplier doesn't carry this product -
                # fall back to cheapest rather than erroring, so a broad
                # preference doesn't block an unrelated item.

            items_by_product[product.id] = {
                "product_id": product.id,
                "quantity": quantity,
                "unit_cost": float(chosen.cost_price),
                "supplier_id": chosen.supplier_id,
                "supplier_options": [
                    {
                        "supplier_id": link.supplier_id,
                        "supplier_name": link.supplier.name,
                        "cost_price": float(link.cost_price),
                    }
                    for link in links_sorted
                ],
            }

    # Re-resolve every item against the preferred supplier, not just ones
    # named this call - see the comment above on why.
    if preferred_supplier is not None:
        for item in items_by_product.values():
            match = next(
                (opt for opt in item["supplier_options"] if opt["supplier_id"] == preferred_supplier.id), None
            )
            if match is not None:
                item["supplier_id"] = match["supplier_id"]
                item["unit_cost"] = match["cost_price"]

    draft["items"] = list(items_by_product.values())

    # ---------- notes ----------
    if tool_input.get("notes") not in (None, ""):
        draft["notes"] = tool_input["notes"]
        draft.pop("notes_not_specified", None)
    elif tool_input.get("notes_not_specified"):
        draft["notes_not_specified"] = True
        draft.pop("notes", None)

    _save_po_draft(conversation, draft)

    # ---------- a PO can only carry one supplier_id - if the items
    # currently in the draft resolve to more than one, this is a real
    # conflict to surface and block on, never something to silently resolve
    # by picking a winner (matches PurchaseOrderModal's own hasConflict
    # check exactly). ----------
    resolved_items = draft.get("items") or []
    distinct_supplier_ids = {item["supplier_id"] for item in resolved_items}
    if len(distinct_supplier_ids) > 1:
        items_by_supplier = {}
        for item in resolved_items:
            supplier = Supplier.query.get(item["supplier_id"])
            product = Product.query.get(item["product_id"])
            items_by_supplier.setdefault(supplier.name if supplier else f"#{item['supplier_id']}", []).append(
                product.name if product else f"#{item['product_id']}"
            )
        return {
            "status": "supplier_conflict",
            "items_by_supplier": items_by_supplier,
            "next_step": (
                "These items resolve to more than one supplier (see items_by_supplier) - a "
                "purchase order can only go to one, so do NOT proceed to confirm. Explain the "
                "conflict to the user plainly (which items map to which supplier) and ask them "
                "to either: (1) name ONE supplier for the whole order - call this tool again "
                "with just supplier_name set to it (no items needed), which re-resolves "
                "everything already in the order against that supplier; anything that supplier "
                "doesn't actually carry will still conflict, so remove it via remove_items - or "
                "(2) split into separate orders - call remove_items with the product name(s) "
                "that should NOT be in this order, confirm this one once it's down to a single "
                "supplier, then start a fresh order (reset=true) for the rest."
            ),
        }

    # ---------- resolve the CURRENT (merged) draft for the response ----------
    confirmed = {}
    missing = []

    supplier = Supplier.query.get(next(iter(distinct_supplier_ids))) if distinct_supplier_ids else None

    if resolved_items:
        item_lines = []
        for item in resolved_items:
            product = Product.query.get(item["product_id"])
            item_lines.append(
                {
                    "product": product.name if product else None,
                    "quantity": item["quantity"],
                    "unit_cost": item["unit_cost"],
                    "supplier": supplier.name if supplier else None,
                }
            )
        confirmed["items"] = item_lines
    else:
        missing.append("items (which products and quantities)")

    if "notes" in draft:
        confirmed["notes"] = draft["notes"]
    elif draft.get("notes_not_specified"):
        confirmed["notes"] = None
    else:
        missing.append("notes (any notes for this order, or say none)")

    if missing:
        return {
            "status": "incomplete",
            "confirmed_so_far": confirmed,
            "missing_fields": missing,
            "next_step": (
                "Everything in confirmed_so_far is already saved server-side - don't ask about "
                "it again, and don't repeat it back to this tool on your next call, only send "
                "what's new. Ask the user for the next thing in missing_fields, one at a time. "
                "There is no supplier to ask about up front anymore - naming a product "
                "auto-suggests its cheapest linked supplier, shown once items exist. For notes, "
                "ask in plain text whether they want to add any, or say none "
                "(notes_not_specified=true)."
            ),
        }

    data = {"supplier_id": supplier.id, "items": resolved_items, "notes": draft.get("notes")}
    error, context = validate_and_build_purchase_order(data)
    if error:
        return {"error": error}

    conversation.pending_action = _pending_action_key(CREATE_PO_TOOL_NAME, data=data)
    db.session.commit()

    total_cost = sum(item["quantity"] * item["unit_cost"] for item in resolved_items)
    return {
        "supplier": supplier.name,
        "items": confirmed["items"],
        "total_cost": total_cost,
        "notes": confirmed["notes"],
        "next_step": (
            "Present this FULL purchase order preview to the user - supplier, every item with "
            "quantity and unit cost, the total cost, and notes (or 'No notes') - and ask them "
            "to confirm. Do not call create_purchase_order in this same reply - wait for their "
            "next message."
        ),
    }


def _create_purchase_order(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] not in PO_MUTATE_ROLES:
        return {"error": "You don't have permission to create purchase orders."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != CREATE_PO_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call "
                "propose_create_purchase_order first, present the order preview to the user, "
                "and only call create_purchase_order after they explicitly confirm in a later "
                "message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    # Re-validated fresh, not reused from the proposal - a product's
    # supplier cost-link could have changed (or been removed) since
    # propose_create_purchase_order ran, same reasoning create_sale
    # re-checks stock/prices at this same step.
    error, context = validate_and_build_purchase_order(pending["data"])
    if error:
        conversation.pending_action = None
        db.session.commit()
        return {"error": f"This purchase order can no longer be created as proposed: {error}"}

    conversation.pending_action = None
    conversation.pending_po_draft = None
    po = create_purchase_order_core(context, source=ActivitySource.ai)

    return {
        "id": po.id,
        "status": "created",
        "supplier": po.supplier.name if po.supplier else None,
        "items": [
            {
                "product": item.product.name if item.product else None,
                "quantity": item.quantity,
                "unit_cost": float(item.unit_cost),
            }
            for item in po.items
        ],
        "notes": po.notes,
    }


def _resolve_user(tool_input):
    """Resolve a target employee account by user_id (priority), user_email
    (exact match), or user_name (fuzzy, disambiguates on 2+ matches) -
    used by propose_edit_user. Returns (user, error) - exactly one is
    None. Deliberately its own lookup (not delegating to a generic
    by-name helper) since User has no existing fuzzy-match helper the way
    Product/Category/etc. do, and email needs its own exact-match branch
    no other resource has.
    """
    raw_id = tool_input.get("user_id")
    email = (tool_input.get("user_email") or "").strip()
    name = (tool_input.get("user_name") or "").strip()

    if raw_id is not None:
        try:
            raw_id = int(raw_id)
        except (TypeError, ValueError):
            return None, {"error": f"user_id must be a number, got {raw_id!r}."}
        target = User.query.get(raw_id)
        if not target:
            return None, {"error": f"No user found with id {raw_id}."}
        return target, None

    if email:
        target = User.query.filter_by(email=email).first()
        if not target:
            return None, {"error": f"No user found with email '{email}'."}
        return target, None

    if not name:
        return None, {"error": "Provide user_id, user_email, or user_name."}

    like = f"%{name}%"
    matches = User.query.filter(User.name.ilike(like)).order_by(User.name).limit(10).all()
    if not matches:
        return None, {"error": f"No user found matching '{name}'."}
    if len(matches) > 1:
        return None, {
            "error": f"Multiple users match '{name}'. Ask the user which one they mean, or look them up by ID/email.",
            "matches": [{"id": u.id, "name": u.name, "email": u.email} for u in matches],
        }
    return matches[0], None


def _propose_create_user(tool_input, user, conversation, pending_action_at_turn_start):
    # Owner-only, matching POST /api/auth/register's own roles_required -
    # this is the one write-tool RBAC check in this file that isn't a
    # plain role-tuple membership test, since only ONE role qualifies.
    if user["role"] != "business_owner":
        return {"error": "You don't have permission to create user accounts."}

    given = {
        field: tool_input.get(field)
        for field in ("name", "email", "role")
        if tool_input.get(field) not in (None, "")
    }

    if "email" in given and not EMAIL_RE.match(given["email"]):
        return {"error": "email must be a valid email address."}
    length_error = validate_field_lengths(given, {"name": 150, "email": 120})
    if length_error:
        return {"error": length_error}
    if "role" in given and given["role"] not in USER_ASSIGNABLE_ROLES:
        return {"error": f"role must be one of: {', '.join(USER_ASSIGNABLE_ROLES)}."}
    if given.get("email") and User.query.filter_by(email=given["email"]).first():
        return {"error": f"A user with email {given['email']} already exists."}

    missing = [field for field in ("name", "email", "role") if field not in given]

    # Password: always explicitly asked about, same asked-and-declined
    # shape as every other must-ask field elsewhere in this file - here
    # "declined" means "generate one for me" rather than "skip it", since
    # an account always needs SOME password, this only decides who picks it.
    raw_password = tool_input.get("password")
    password_given = raw_password.strip() if isinstance(raw_password, str) else None
    if password_given:
        if len(password_given) < 8:
            return {"error": "password must be at least 8 characters."}
    else:
        password_given = None
    password_auto = bool(tool_input.get("password_not_specified"))
    if password_given is None and not password_auto:
        missing.append(
            "password (ask whether they want to set a specific temporary password themselves, "
            "or have you generate a secure one)"
        )

    if missing:
        return {
            "status": "incomplete",
            "confirmed_so_far": given,
            "missing_fields": missing,
            "next_step": (
                "Everything in confirmed_so_far is already validated - don't ask about it "
                "again. Ask the user for the next field in missing_fields, one at a time. Use "
                "QUICK_REPLIES for role (Sales Manager | Inventory Manager | Finance "
                "Manager). For password, ask open-ended whether they want to set one themselves "
                "or have you generate a secure temporary one - call this again with password set "
                "for the former, or password_not_specified=true for the latter."
            ),
        }

    if password_given:
        password = password_given
        generated = False
    else:
        password = generate_temporary_password()
        generated = True

    pending_data = {**given, "password": password}
    conversation.pending_action = _pending_action_key(CREATE_USER_TOOL_NAME, **pending_data)
    db.session.commit()

    response = dict(given)
    response["password_generated"] = generated
    if generated:
        response["temporary_password"] = password
    response["next_step"] = (
        "Present these details to the user and ask them to confirm. If password_generated is "
        "true, you MUST show them the exact temporary_password value now (they'll need it to "
        "hand to the new employee) and mention this is the only time it will be shown - if "
        "false, don't repeat the password they gave you back to them, just confirm one was set. "
        "Do not call create_user in this same reply - wait for their next message."
    )
    return response


def _create_user(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] != "business_owner":
        return {"error": "You don't have permission to create user accounts."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != CREATE_USER_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call propose_create_user "
                "first, present the account details to the user, and only call create_user after "
                "they explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    # No Layer-2 recent-duplicate check needed here, unlike the other
    # create_X handlers - register_user_core already refuses a second
    # create with the same email outright (User.email is also unique at
    # the DB level), so a same-email retry is already naturally rejected
    # without needing a time-window check.
    data = {k: v for k, v in pending.items() if k != "tool"}
    conversation.pending_action = None
    new_user, error = register_user_core(data, user["id"], source=ActivitySource.ai)
    if error:
        db.session.commit()
        return {"error": error}

    return {"status": "created", **serialize_user(new_user)}


def _propose_edit_user(tool_input, user, conversation, pending_action_at_turn_start):
    # Owner-only, matching every one of the underlying REST routes this
    # can trigger (PUT .../role change, .../deactivate, .../reactivate,
    # .../reset-password - all roles_required("business_owner")).
    if user["role"] != "business_owner":
        return {"error": "You don't have permission to edit user accounts."}

    target, error = _resolve_user(tool_input)
    if error:
        return error

    # Same single-owner protection every one of those REST routes already
    # enforces - the account that can't be edited/deactivated/reset there
    # can't be here either.
    if target.role == UserRole.business_owner:
        return {"error": "The business owner account cannot be edited here."}

    role = tool_input.get("role")
    if role is not None and role not in USER_ASSIGNABLE_ROLES:
        return {"error": f"role must be one of: {', '.join(USER_ASSIGNABLE_ROLES)}."}

    set_active = tool_input.get("set_active")
    if set_active is not None and not isinstance(set_active, bool):
        return {"error": "set_active must be true or false."}

    reset_password = bool(tool_input.get("reset_password"))

    if role is None and set_active is None and not reset_password:
        return {
            "error": (
                "Nothing to change - specify a new role, set_active (true/false), and/or "
                "reset_password. Ask the user what they'd like to change."
            )
        }

    changes = {}
    if role is not None and role != target.role.value:
        changes["role"] = {"before": target.role.value, "after": role}
    if set_active is not None and set_active != target.is_active:
        changes["is_active"] = {"before": target.is_active, "after": set_active}
    if reset_password:
        changes["password"] = {"before": "(hidden)", "after": "a new temporary password will be generated"}

    if not changes:
        return {
            "error": (
                "No changes given, or the given value(s) already match the current record. Ask "
                "the user what they'd like to change."
            )
        }

    conversation.pending_action = _pending_action_key(
        EDIT_USER_TOOL_NAME,
        user_id=target.id,
        role=role,
        set_active=set_active,
        reset_password=reset_password,
    )
    db.session.commit()

    return {
        "id": target.id,
        "name": target.name,
        "email": target.email,
        "changes": changes,
        "next_step": (
            "Present the change(s) to the user as before -> after, and ask them to confirm. If "
            "password is being reset, mention that a new temporary password will be generated "
            "and shown once they confirm - don't invent what it'll be. Do not call edit_user in "
            "this same reply - wait for their next message."
        ),
    }


def _edit_user(tool_input, user, conversation, pending_action_at_turn_start):
    if user["role"] != "business_owner":
        return {"error": "You don't have permission to edit user accounts."}

    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None

    if not pending or pending.get("tool") != EDIT_USER_TOOL_NAME:
        return {
            "error": (
                "This action has not been proposed and confirmed yet. Call propose_edit_user "
                "first, present the change(s) to the user, and only call edit_user after they "
                "explicitly confirm in a later message."
            )
        }

    if not _pending_action_still_live(conversation, pending_action_at_turn_start):
        return _already_consumed_this_turn_error()

    target = User.query.get(pending["user_id"])
    conversation.pending_action = None
    if not target:
        db.session.commit()
        return {"error": f"User {pending['user_id']} no longer exists."}
    if target.role == UserRole.business_owner:
        db.session.commit()
        return {"error": "The business owner account cannot be edited here."}

    result = {"id": target.id, "name": target.name, "email": target.email, "status": "updated"}

    # Each sub-action calls its own dedicated *_core function (imported
    # from routes/users.py) and logs its own distinct activity_log entry -
    # exactly as if done manually through the three separate real
    # endpoints, not one merged/invented action string.
    if pending.get("role") is not None:
        update_user_role_core(target, pending["role"], user["id"], source=ActivitySource.ai)
        result["role"] = target.role.value

    if pending.get("set_active") is not None and pending["set_active"] != target.is_active:
        if pending["set_active"]:
            reactivate_user_core(target, user["id"], source=ActivitySource.ai)
        else:
            deactivate_user_core(target, user["id"], source=ActivitySource.ai)
        result["is_active"] = target.is_active

    if pending.get("reset_password"):
        result["temporary_password"] = reset_password_core(target, user["id"], source=ActivitySource.ai)

    return result


def _check_activity_log(tool_input, user):
    # Owner-only, matching GET /api/activity-log's own roles_required.
    if user["role"] != "business_owner":
        return {"error": "You don't have permission to view the activity log."}

    query = ActivityLog.query.order_by(ActivityLog.timestamp.desc(), ActivityLog.id.desc())

    raw_user_id = tool_input.get("user_id")
    user_name = (tool_input.get("user_name") or "").strip()
    if raw_user_id is not None:
        try:
            raw_user_id = int(raw_user_id)
        except (TypeError, ValueError):
            return {"error": f"user_id must be a number, got {raw_user_id!r}."}
        if not User.query.get(raw_user_id):
            return {"error": f"No user found with id {raw_user_id}."}
        query = query.filter(ActivityLog.user_id == raw_user_id)
    elif user_name:
        like = f"%{user_name}%"
        matches = User.query.filter(User.name.ilike(like)).all()
        if not matches:
            return {"error": f"No user found matching '{user_name}'."}
        if len(matches) > 1:
            return {
                "error": f"Multiple users match '{user_name}'. Ask the user which one they mean, or look up by ID.",
                "matches": [{"id": u.id, "name": u.name} for u in matches],
            }
        query = query.filter(ActivityLog.user_id == matches[0].id)

    action = (tool_input.get("action") or "").strip()
    if action:
        query = query.filter(ActivityLog.action.ilike(f"%{action}%"))

    source = tool_input.get("source")
    if source is not None and source not in ("manual", "ai"):
        return {"error": "source must be 'manual' or 'ai'."}
    if source:
        query = query.filter(ActivityLog.source == ActivitySource(source))

    date_from = _parse_date(tool_input.get("date_from"))
    if tool_input.get("date_from") and date_from is None:
        return {"error": "date_from must be in YYYY-MM-DD format."}
    if date_from:
        query = query.filter(ActivityLog.timestamp >= date_from)

    date_to = _parse_date(tool_input.get("date_to"))
    if tool_input.get("date_to") and date_to is None:
        return {"error": "date_to must be in YYYY-MM-DD format."}
    if date_to:
        query = query.filter(ActivityLog.timestamp < date_to + timedelta(days=1))

    matches = query.all()
    limited = matches[:MAX_LIST_RESULTS]

    log_activity(
        user_id=user["id"],
        action="chatbot.check_activity_log",
        details=f"AI looked up the activity log ({len(matches)} matched)",
        source=ActivitySource.ai,
    )

    return {
        "matched_count": len(matches),
        "returned_count": len(limited),
        # serialize_activity_log_entry's own "timestamp" is naive UTC (what
        # the real Activity Log page's own API response carries too, before
        # the frontend converts it to local time for display) - overridden
        # here with the local-time equivalent so the model relays the same
        # clock time a user would see on that page, not the raw UTC value.
        "entries": [
            {**serialize_activity_log_entry(e), "timestamp": _format_activity_log_timestamp(e.timestamp)}
            for e in limited
        ],
    }


def _check_business_summary(tool_input, user):
    # No role restriction beyond being logged in - matches Reports.jsx's
    # own accessibility (no route-level RBAC) and expense-summary's own
    # precedent: aggregate-only figures are open to every role even though
    # some of the raw itemized data behind them (expenses, some PO views)
    # is more restricted at its own dedicated endpoint/tool.
    raw_from = tool_input.get("date_from")
    raw_to = tool_input.get("date_to")

    if raw_from or raw_to:
        if not (raw_from and raw_to):
            return {"error": "Provide both date_from and date_to, or neither (defaults to this month so far)."}
        date_from = _parse_date(raw_from)
        if date_from is None:
            return {"error": "date_from must be in YYYY-MM-DD format."}
        date_to = _parse_date(raw_to)
        if date_to is None:
            return {"error": "date_to must be in YYYY-MM-DD format."}
        if date_to < date_from:
            return {"error": "date_to must not be before date_from."}
    else:
        now = datetime.utcnow()
        date_from = datetime(now.year, now.month, 1)
        date_to = now

    summary = compute_business_summary(date_from, date_to + timedelta(days=1))

    log_activity(
        user_id=user["id"],
        action="chatbot.check_business_summary",
        details=f"AI looked up the business summary ({summary['date_from']} to {summary['date_to']})",
        source=ActivitySource.ai,
    )

    return summary


def _check_low_stock_products(tool_input, user):
    # Same VIEW_ROLES tuple GET /api/products enforces - see the comment
    # on _check_product_stock above for why this matters.
    if user["role"] not in PRODUCT_VIEW_ROLES:
        return {"error": "You don't have permission to view product stock levels."}

    matches = (
        Product.query.filter(Product.stock_quantity <= Product.reorder_level)
        .order_by(Product.stock_quantity)
        .all()
    )
    limited = matches[:MAX_LIST_RESULTS]

    log_activity(
        user_id=user["id"],
        action="chatbot.check_low_stock_products",
        details=f"AI looked up low-stock products ({len(matches)} matched)",
        source=ActivitySource.ai,
    )

    return {
        "matched_count": len(matches),
        "returned_count": len(limited),
        "products": [
            {
                "id": p.id,
                "name": p.name,
                "stock_quantity": p.stock_quantity,
                "reorder_level": p.reorder_level,
            }
            for p in limited
        ],
    }


def _check_aging_report(tool_input, user):
    # No role restriction beyond being logged in - same reasoning as
    # _check_business_summary above (aggregate-ish figures, no more
    # exposure than what's already reachable per-role elsewhere).
    report = compute_aging_report()

    log_activity(
        user_id=user["id"],
        action="chatbot.check_aging_report",
        details=f"AI looked up the accounts-receivable aging report ({report['overall_count']} unpaid sales)",
        source=ActivitySource.ai,
    )

    return report


def _check_po_payments(tool_input, user):
    # Unlike _check_aging_report above, this IS role-restricted - PO_VIEW_ROLES
    # (business_owner, inventory_manager, financial_analyst), matching
    # GET /api/reports/payable exactly, since this exposes purchase-order-
    # level data sales_manager has no access to anywhere else in the app.
    if user["role"] not in PO_VIEW_ROLES:
        return {"error": "You don't have permission to view purchase order payment data."}

    report = compute_payable_report()

    log_activity(
        user_id=user["id"],
        action="chatbot.check_po_payments",
        details=f"AI looked up the accounts-payable report ({report['overall_count']} unpaid purchase orders)",
        source=ActivitySource.ai,
    )

    return report


def _get_current_datetime(tool_input, user):
    # No RBAC check and no activity_log entry, unlike every other tool
    # above - this doesn't touch any business or user data, so there is
    # nothing to restrict by role and nothing worth an audit trail entry
    # for (the log_activity calls elsewhere exist specifically to track AI
    # access to business data, not every tool call).
    now = datetime.now(timezone.utc)
    return {
        "utc_datetime": now.isoformat(),
        "utc_date": now.date().isoformat(),
        "utc_time": now.strftime("%H:%M:%S"),
        "day_of_week": now.strftime("%A"),
    }


_TOOL_EXECUTORS = {
    CHECK_STOCK_TOOL_NAME: _check_product_stock,
    CHECK_SALES_TOOL_NAME: _check_sales,
    CHECK_PURCHASE_ORDERS_TOOL_NAME: _check_purchase_orders,
    CHECK_EXPENSES_TOOL_NAME: _check_expenses,
    GET_DATETIME_TOOL_NAME: _get_current_datetime,
    PROPOSE_MARK_SALE_PAID_TOOL_NAME: _propose_mark_sale_paid,
    MARK_SALE_PAID_TOOL_NAME: _mark_sale_as_paid,
    PROPOSE_ADD_EXPENSE_TOOL_NAME: _propose_add_expense,
    ADD_EXPENSE_TOOL_NAME: _add_expense,
    PROPOSE_RECEIVE_PO_TOOL_NAME: _propose_receive_purchase_order,
    RECEIVE_PO_TOOL_NAME: _receive_purchase_order,
    PROPOSE_CREATE_SALE_TOOL_NAME: _propose_create_sale,
    CREATE_SALE_TOOL_NAME: _create_sale,
    PROPOSE_RETURN_SALE_ITEM_TOOL_NAME: _propose_return_sale_item,
    RETURN_SALE_ITEM_TOOL_NAME: _return_sale_item,
    PROPOSE_CREATE_CATEGORY_TOOL_NAME: _propose_create_category,
    CREATE_CATEGORY_TOOL_NAME: _create_category,
    PROPOSE_EDIT_CATEGORY_TOOL_NAME: _propose_edit_category,
    EDIT_CATEGORY_TOOL_NAME: _edit_category,
    PROPOSE_DELETE_CATEGORY_TOOL_NAME: _propose_delete_category,
    DELETE_CATEGORY_TOOL_NAME: _delete_category,
    PROPOSE_CREATE_SUPPLIER_TOOL_NAME: _propose_create_supplier,
    CREATE_SUPPLIER_TOOL_NAME: _create_supplier,
    PROPOSE_EDIT_SUPPLIER_TOOL_NAME: _propose_edit_supplier,
    EDIT_SUPPLIER_TOOL_NAME: _edit_supplier,
    PROPOSE_DELETE_SUPPLIER_TOOL_NAME: _propose_delete_supplier,
    DELETE_SUPPLIER_TOOL_NAME: _delete_supplier,
    PROPOSE_CREATE_CUSTOMER_TOOL_NAME: _propose_create_customer,
    CREATE_CUSTOMER_TOOL_NAME: _create_customer,
    PROPOSE_EDIT_CUSTOMER_TOOL_NAME: _propose_edit_customer,
    EDIT_CUSTOMER_TOOL_NAME: _edit_customer,
    PROPOSE_DELETE_CUSTOMER_TOOL_NAME: _propose_delete_customer,
    DELETE_CUSTOMER_TOOL_NAME: _delete_customer,
    PROPOSE_CREATE_PRODUCT_TOOL_NAME: _propose_create_product,
    CREATE_PRODUCT_TOOL_NAME: _create_product,
    PROPOSE_EDIT_PRODUCT_TOOL_NAME: _propose_edit_product,
    EDIT_PRODUCT_TOOL_NAME: _edit_product,
    PROPOSE_DELETE_PRODUCT_TOOL_NAME: _propose_delete_product,
    DELETE_PRODUCT_TOOL_NAME: _delete_product,
    PROPOSE_CREATE_SERVICE_TOOL_NAME: _propose_create_service,
    CREATE_SERVICE_TOOL_NAME: _create_service,
    PROPOSE_EDIT_SERVICE_TOOL_NAME: _propose_edit_service,
    EDIT_SERVICE_TOOL_NAME: _edit_service,
    PROPOSE_DELETE_SERVICE_TOOL_NAME: _propose_delete_service,
    DELETE_SERVICE_TOOL_NAME: _delete_service,
    PROPOSE_ADD_PRICE_TIER_TOOL_NAME: _propose_add_price_tier,
    ADD_PRICE_TIER_TOOL_NAME: _add_price_tier,
    PROPOSE_CREATE_PO_TOOL_NAME: _propose_create_purchase_order,
    CREATE_PO_TOOL_NAME: _create_purchase_order,
    PROPOSE_MARK_PO_PAID_TOOL_NAME: _propose_mark_po_paid,
    MARK_PO_PAID_TOOL_NAME: _mark_po_paid,
    PROPOSE_CREATE_USER_TOOL_NAME: _propose_create_user,
    CREATE_USER_TOOL_NAME: _create_user,
    PROPOSE_EDIT_USER_TOOL_NAME: _propose_edit_user,
    EDIT_USER_TOOL_NAME: _edit_user,
    CHECK_ACTIVITY_LOG_TOOL_NAME: _check_activity_log,
    CHECK_BUSINESS_SUMMARY_TOOL_NAME: _check_business_summary,
    CHECK_LOW_STOCK_TOOL_NAME: _check_low_stock_products,
    CHECK_AGING_REPORT_TOOL_NAME: _check_aging_report,
    CHECK_PO_PAYMENTS_TOOL_NAME: _check_po_payments,
}

# Tools that participate in the clarify -> confirm -> execute write flow
# need the conversation's pending-action state, unlike the plain
# (tool_input, user) signature every read-only tool above uses.
_CONVERSATION_AWARE_TOOLS = {
    PROPOSE_MARK_SALE_PAID_TOOL_NAME,
    MARK_SALE_PAID_TOOL_NAME,
    PROPOSE_ADD_EXPENSE_TOOL_NAME,
    ADD_EXPENSE_TOOL_NAME,
    PROPOSE_RECEIVE_PO_TOOL_NAME,
    RECEIVE_PO_TOOL_NAME,
    PROPOSE_CREATE_SALE_TOOL_NAME,
    CREATE_SALE_TOOL_NAME,
    PROPOSE_RETURN_SALE_ITEM_TOOL_NAME,
    RETURN_SALE_ITEM_TOOL_NAME,
    PROPOSE_CREATE_CATEGORY_TOOL_NAME,
    CREATE_CATEGORY_TOOL_NAME,
    PROPOSE_EDIT_CATEGORY_TOOL_NAME,
    EDIT_CATEGORY_TOOL_NAME,
    PROPOSE_DELETE_CATEGORY_TOOL_NAME,
    DELETE_CATEGORY_TOOL_NAME,
    PROPOSE_CREATE_SUPPLIER_TOOL_NAME,
    CREATE_SUPPLIER_TOOL_NAME,
    PROPOSE_EDIT_SUPPLIER_TOOL_NAME,
    EDIT_SUPPLIER_TOOL_NAME,
    PROPOSE_DELETE_SUPPLIER_TOOL_NAME,
    DELETE_SUPPLIER_TOOL_NAME,
    PROPOSE_CREATE_CUSTOMER_TOOL_NAME,
    CREATE_CUSTOMER_TOOL_NAME,
    PROPOSE_EDIT_CUSTOMER_TOOL_NAME,
    EDIT_CUSTOMER_TOOL_NAME,
    PROPOSE_DELETE_CUSTOMER_TOOL_NAME,
    DELETE_CUSTOMER_TOOL_NAME,
    PROPOSE_CREATE_PRODUCT_TOOL_NAME,
    CREATE_PRODUCT_TOOL_NAME,
    PROPOSE_EDIT_PRODUCT_TOOL_NAME,
    EDIT_PRODUCT_TOOL_NAME,
    PROPOSE_DELETE_PRODUCT_TOOL_NAME,
    DELETE_PRODUCT_TOOL_NAME,
    PROPOSE_CREATE_SERVICE_TOOL_NAME,
    CREATE_SERVICE_TOOL_NAME,
    PROPOSE_EDIT_SERVICE_TOOL_NAME,
    EDIT_SERVICE_TOOL_NAME,
    PROPOSE_DELETE_SERVICE_TOOL_NAME,
    DELETE_SERVICE_TOOL_NAME,
    PROPOSE_ADD_PRICE_TIER_TOOL_NAME,
    ADD_PRICE_TIER_TOOL_NAME,
    PROPOSE_CREATE_PO_TOOL_NAME,
    CREATE_PO_TOOL_NAME,
    PROPOSE_MARK_PO_PAID_TOOL_NAME,
    MARK_PO_PAID_TOOL_NAME,
    PROPOSE_CREATE_USER_TOOL_NAME,
    CREATE_USER_TOOL_NAME,
    PROPOSE_EDIT_USER_TOOL_NAME,
    EDIT_USER_TOOL_NAME,
}

# Exposed for chatbot.py: which tool names were called in a turn tells it,
# deterministically (no model text-parsing involved), whether that turn just
# proposed a write action - in which case it attaches Confirm/Cancel
# quick-reply buttons itself rather than trusting the model to ask for
# confirmation in a way the frontend can render as buttons.
PROPOSE_TOOL_NAMES = frozenset(
    {
        PROPOSE_MARK_SALE_PAID_TOOL_NAME,
        PROPOSE_ADD_EXPENSE_TOOL_NAME,
        PROPOSE_RECEIVE_PO_TOOL_NAME,
        PROPOSE_CREATE_SALE_TOOL_NAME,
        PROPOSE_RETURN_SALE_ITEM_TOOL_NAME,
        PROPOSE_CREATE_CATEGORY_TOOL_NAME,
        PROPOSE_EDIT_CATEGORY_TOOL_NAME,
        PROPOSE_DELETE_CATEGORY_TOOL_NAME,
        PROPOSE_CREATE_SUPPLIER_TOOL_NAME,
        PROPOSE_EDIT_SUPPLIER_TOOL_NAME,
        PROPOSE_DELETE_SUPPLIER_TOOL_NAME,
        PROPOSE_CREATE_CUSTOMER_TOOL_NAME,
        PROPOSE_EDIT_CUSTOMER_TOOL_NAME,
        PROPOSE_DELETE_CUSTOMER_TOOL_NAME,
        PROPOSE_CREATE_PRODUCT_TOOL_NAME,
        PROPOSE_EDIT_PRODUCT_TOOL_NAME,
        PROPOSE_DELETE_PRODUCT_TOOL_NAME,
        PROPOSE_CREATE_SERVICE_TOOL_NAME,
        PROPOSE_EDIT_SERVICE_TOOL_NAME,
        PROPOSE_DELETE_SERVICE_TOOL_NAME,
        PROPOSE_ADD_PRICE_TIER_TOOL_NAME,
        PROPOSE_CREATE_PO_TOOL_NAME,
        PROPOSE_MARK_PO_PAID_TOOL_NAME,
        PROPOSE_CREATE_USER_TOOL_NAME,
        PROPOSE_EDIT_USER_TOOL_NAME,
    }
)
WRITE_TOOL_NAMES = frozenset(
    {
        MARK_SALE_PAID_TOOL_NAME,
        ADD_EXPENSE_TOOL_NAME,
        RECEIVE_PO_TOOL_NAME,
        CREATE_SALE_TOOL_NAME,
        RETURN_SALE_ITEM_TOOL_NAME,
        CREATE_CATEGORY_TOOL_NAME,
        EDIT_CATEGORY_TOOL_NAME,
        DELETE_CATEGORY_TOOL_NAME,
        CREATE_SUPPLIER_TOOL_NAME,
        EDIT_SUPPLIER_TOOL_NAME,
        DELETE_SUPPLIER_TOOL_NAME,
        CREATE_CUSTOMER_TOOL_NAME,
        EDIT_CUSTOMER_TOOL_NAME,
        DELETE_CUSTOMER_TOOL_NAME,
        CREATE_PRODUCT_TOOL_NAME,
        EDIT_PRODUCT_TOOL_NAME,
        DELETE_PRODUCT_TOOL_NAME,
        CREATE_SERVICE_TOOL_NAME,
        EDIT_SERVICE_TOOL_NAME,
        DELETE_SERVICE_TOOL_NAME,
        ADD_PRICE_TIER_TOOL_NAME,
        CREATE_PO_TOOL_NAME,
        MARK_PO_PAID_TOOL_NAME,
        CREATE_USER_TOOL_NAME,
        EDIT_USER_TOOL_NAME,
    }
)

# Exposed for chatbot.py: which resource list a successful write tool call
# affects, so the frontend can be told which of its own list pages (if
# mounted) to silently refresh - see dataChangeBus.js. Keyed by tool name
# rather than derived from it (e.g. stripping a "create_"/"edit_" prefix)
# so this stays correct even if a tool's naming convention ever changes.
WRITE_TOOL_RESOURCE = {
    MARK_SALE_PAID_TOOL_NAME: "sale",
    ADD_EXPENSE_TOOL_NAME: "expense",
    RECEIVE_PO_TOOL_NAME: "purchase_order",
    CREATE_SALE_TOOL_NAME: "sale",
    # A return is sale-scoped data (it changes what a sale's own line items
    # show, see serialize_sale_item's returns/returned_quantity fields) -
    # reuses the "sale" resource key rather than a separate "return" one so
    # the same pages that already refresh on a sale change (Dashboard,
    # Reports, Sales.jsx) pick this up too, with nothing new to subscribe to.
    RETURN_SALE_ITEM_TOOL_NAME: "sale",
    CREATE_CATEGORY_TOOL_NAME: "category",
    EDIT_CATEGORY_TOOL_NAME: "category",
    DELETE_CATEGORY_TOOL_NAME: "category",
    CREATE_SUPPLIER_TOOL_NAME: "supplier",
    EDIT_SUPPLIER_TOOL_NAME: "supplier",
    DELETE_SUPPLIER_TOOL_NAME: "supplier",
    CREATE_CUSTOMER_TOOL_NAME: "customer",
    EDIT_CUSTOMER_TOOL_NAME: "customer",
    DELETE_CUSTOMER_TOOL_NAME: "customer",
    CREATE_PRODUCT_TOOL_NAME: "product",
    EDIT_PRODUCT_TOOL_NAME: "product",
    DELETE_PRODUCT_TOOL_NAME: "product",
    CREATE_SERVICE_TOOL_NAME: "service",
    EDIT_SERVICE_TOOL_NAME: "service",
    DELETE_SERVICE_TOOL_NAME: "service",
    ADD_PRICE_TIER_TOOL_NAME: "price_tier",
    CREATE_PO_TOOL_NAME: "purchase_order",
    MARK_PO_PAID_TOOL_NAME: "purchase_order",
    CREATE_USER_TOOL_NAME: "user",
    EDIT_USER_TOOL_NAME: "user",
}

# Maps each tool name to the exact role tuple that gates it - reuses the
# same imported REST-route role constants every handler above already
# checks against (SALES_CREATE_ROLES, PRODUCT_MUTATE_ROLES, and so on),
# never a redefined or hand-copied one, so this can never silently drift
# from what execute_tool() itself actually allows. A tool absent from this
# dict is unrestricted (open to every authenticated role) - matches
# check_business_summary/check_aging_report/get_current_datetime, which
# have no role check in their own handler either. Used by
# tool_config_for_role() below to keep the model from ever seeing, and
# therefore from ever suggesting or QUICK_REPLYing, a tool the caller isn't
# actually permitted to invoke.
TOOL_ROLES = {
    CHECK_STOCK_TOOL_NAME: PRODUCT_VIEW_ROLES,
    CHECK_LOW_STOCK_TOOL_NAME: PRODUCT_VIEW_ROLES,
    CHECK_SALES_TOOL_NAME: SALES_VIEW_ROLES,
    CHECK_PURCHASE_ORDERS_TOOL_NAME: PO_VIEW_ROLES,
    CHECK_EXPENSES_TOOL_NAME: EXPENSE_VIEW_ROLES,
    CHECK_ACTIVITY_LOG_TOOL_NAME: ("business_owner",),
    PROPOSE_MARK_SALE_PAID_TOOL_NAME: SALES_MARK_PAID_ROLES,
    MARK_SALE_PAID_TOOL_NAME: SALES_MARK_PAID_ROLES,
    PROPOSE_ADD_EXPENSE_TOOL_NAME: EXPENSE_MUTATE_ROLES,
    ADD_EXPENSE_TOOL_NAME: EXPENSE_MUTATE_ROLES,
    PROPOSE_RECEIVE_PO_TOOL_NAME: PO_MUTATE_ROLES,
    RECEIVE_PO_TOOL_NAME: PO_MUTATE_ROLES,
    PROPOSE_CREATE_SALE_TOOL_NAME: SALES_CREATE_ROLES,
    CREATE_SALE_TOOL_NAME: SALES_CREATE_ROLES,
    PROPOSE_RETURN_SALE_ITEM_TOOL_NAME: SALES_CREATE_ROLES,
    RETURN_SALE_ITEM_TOOL_NAME: SALES_CREATE_ROLES,
    PROPOSE_CREATE_CATEGORY_TOOL_NAME: CATEGORY_MUTATE_ROLES,
    CREATE_CATEGORY_TOOL_NAME: CATEGORY_MUTATE_ROLES,
    PROPOSE_EDIT_CATEGORY_TOOL_NAME: CATEGORY_MUTATE_ROLES,
    EDIT_CATEGORY_TOOL_NAME: CATEGORY_MUTATE_ROLES,
    PROPOSE_DELETE_CATEGORY_TOOL_NAME: CATEGORY_MUTATE_ROLES,
    DELETE_CATEGORY_TOOL_NAME: CATEGORY_MUTATE_ROLES,
    PROPOSE_CREATE_SUPPLIER_TOOL_NAME: SUPPLIER_MUTATE_ROLES,
    CREATE_SUPPLIER_TOOL_NAME: SUPPLIER_MUTATE_ROLES,
    PROPOSE_EDIT_SUPPLIER_TOOL_NAME: SUPPLIER_MUTATE_ROLES,
    EDIT_SUPPLIER_TOOL_NAME: SUPPLIER_MUTATE_ROLES,
    PROPOSE_DELETE_SUPPLIER_TOOL_NAME: SUPPLIER_MUTATE_ROLES,
    DELETE_SUPPLIER_TOOL_NAME: SUPPLIER_MUTATE_ROLES,
    PROPOSE_CREATE_CUSTOMER_TOOL_NAME: CUSTOMER_MUTATE_ROLES,
    CREATE_CUSTOMER_TOOL_NAME: CUSTOMER_MUTATE_ROLES,
    PROPOSE_EDIT_CUSTOMER_TOOL_NAME: CUSTOMER_MUTATE_ROLES,
    EDIT_CUSTOMER_TOOL_NAME: CUSTOMER_MUTATE_ROLES,
    PROPOSE_DELETE_CUSTOMER_TOOL_NAME: CUSTOMER_MUTATE_ROLES,
    DELETE_CUSTOMER_TOOL_NAME: CUSTOMER_MUTATE_ROLES,
    PROPOSE_CREATE_PRODUCT_TOOL_NAME: PRODUCT_MUTATE_ROLES,
    CREATE_PRODUCT_TOOL_NAME: PRODUCT_MUTATE_ROLES,
    PROPOSE_EDIT_PRODUCT_TOOL_NAME: PRODUCT_MUTATE_ROLES,
    EDIT_PRODUCT_TOOL_NAME: PRODUCT_MUTATE_ROLES,
    PROPOSE_DELETE_PRODUCT_TOOL_NAME: PRODUCT_MUTATE_ROLES,
    DELETE_PRODUCT_TOOL_NAME: PRODUCT_MUTATE_ROLES,
    PROPOSE_CREATE_SERVICE_TOOL_NAME: SERVICE_MUTATE_ROLES,
    CREATE_SERVICE_TOOL_NAME: SERVICE_MUTATE_ROLES,
    PROPOSE_EDIT_SERVICE_TOOL_NAME: SERVICE_MUTATE_ROLES,
    EDIT_SERVICE_TOOL_NAME: SERVICE_MUTATE_ROLES,
    PROPOSE_DELETE_SERVICE_TOOL_NAME: SERVICE_MUTATE_ROLES,
    DELETE_SERVICE_TOOL_NAME: SERVICE_MUTATE_ROLES,
    PROPOSE_ADD_PRICE_TIER_TOOL_NAME: PRICE_TIER_MUTATE_ROLES,
    ADD_PRICE_TIER_TOOL_NAME: PRICE_TIER_MUTATE_ROLES,
    PROPOSE_CREATE_PO_TOOL_NAME: PO_MUTATE_ROLES,
    CREATE_PO_TOOL_NAME: PO_MUTATE_ROLES,
    PROPOSE_MARK_PO_PAID_TOOL_NAME: PO_MARK_PAID_ROLES,
    MARK_PO_PAID_TOOL_NAME: PO_MARK_PAID_ROLES,
    CHECK_PO_PAYMENTS_TOOL_NAME: PO_VIEW_ROLES,
    PROPOSE_CREATE_USER_TOOL_NAME: ("business_owner",),
    CREATE_USER_TOOL_NAME: ("business_owner",),
    PROPOSE_EDIT_USER_TOOL_NAME: ("business_owner",),
    EDIT_USER_TOOL_NAME: ("business_owner",),
    # CHECK_BUSINESS_SUMMARY_TOOL_NAME, CHECK_AGING_REPORT_TOOL_NAME, and
    # GET_DATETIME_TOOL_NAME are deliberately absent - open to every
    # authenticated role, see their own handlers above. (CHECK_PO_PAYMENTS_
    # TOOL_NAME is NOT in that group despite being read-only - it's gated
    # to PO_VIEW_ROLES above, since it exposes purchase-order data.)
}


def tool_config_for_role(role):
    """The subset of TOOL_CONFIG a caller with this role can actually
    invoke - the same filter execute_tool()/each handler's own role check
    would apply, just applied before the model ever sees the tool rather
    than after it tries to call one. This is what stops the model from
    suggesting (in plain text or a QUICK_REPLIES option) an action the
    caller has no way to complete - it can't offer what it was never told
    exists. A tool with no entry in TOOL_ROLES is unrestricted, so it's
    always kept regardless of role.
    """
    tools = [
        tool for tool in TOOL_CONFIG["tools"] if role in TOOL_ROLES.get(tool["toolSpec"]["name"], (role,))
    ]
    return {"tools": tools}


def execute_tool(name, tool_input, user, conversation=None, pending_action_at_turn_start=None):
    """Run a tool the model requested and return a JSON-serializable result.

    `user` is g.current_user (the same {"id", "role"} shape every
    roles_required()-protected route works with) - tools use it to
    self-enforce the same RBAC the equivalent REST route would.

    `conversation` and `pending_action_at_turn_start` are only used by
    write-flow tools (see _CONVERSATION_AWARE_TOOLS) - callers that never
    invoke one of those tools can omit both.
    """
    executor = _TOOL_EXECUTORS.get(name)
    if not executor:
        return {"error": f"Unknown tool '{name}'."}
    if name in _CONVERSATION_AWARE_TOOLS:
        return executor(tool_input, user, conversation, pending_action_at_turn_start)
    return executor(tool_input, user)
