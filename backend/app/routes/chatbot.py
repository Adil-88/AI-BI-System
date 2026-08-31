import json
import logging
import re
from datetime import datetime, timezone

from flask import Blueprint, Response, g, jsonify, request, stream_with_context

from app import db
from app.models.chat_conversation import ChatConversation
from app.models.chat_message import ChatMessage, ChatMessageRole
from app.services.bedrock_service import BedrockError, consume_stream, converse_stream
from app.routes.settings import get_or_create_business_settings
from app.services.chatbot_tools import (
    PROPOSE_TOOL_NAMES,
    WRITE_TOOL_NAMES,
    WRITE_TOOL_RESOURCE,
    execute_tool,
    tool_config_for_role,
)
from app.utils.auth import roles_required, token_required

logger = logging.getLogger(__name__)

chatbot_bp = Blueprint("chatbot", __name__)

# Human-readable role label for the {role} slot in SYSTEM_PROMPT_TEMPLATE -
# a small backend-side mirror of the frontend's utils/roles.js (the two
# can't literally share code across languages, but both express the same
# single override: financial_analyst reads as "Finance Manager", a
# display-only rename, never the underlying role key). Every other role
# falls back to the generic split-and-title-case transform.
_ROLE_LABEL_OVERRIDES = {"financial_analyst": "Finance Manager"}


def _role_label(role):
    if role in _ROLE_LABEL_OVERRIDES:
        return _ROLE_LABEL_OVERRIDES[role]
    return " ".join(word.capitalize() for word in role.split("_"))

SYSTEM_PROMPT_TEMPLATE = (
    "READ THIS FIRST, before anything else in these instructions and before every reply you "
    "write: this conversation's available tools already reflect exactly what the current "
    "user's role ({role}) is allowed to do in Pulse - narrower than what Pulse as a whole "
    "supports. The instant a message could be asking you to create, edit, delete, mark paid, "
    "receive, or otherwise change something (a direct question, an open statement like 'I want "
    "to add a product', or a 'can you help me...' request all count equally), check silently "
    "whether the matching propose_* or write tool is actually in your available tools before "
    "you write a single word. If it is not there, your entire reply is one short, plain "
    "sentence saying this user's role doesn't have permission for that - full stop. Do NOT "
    "open with 'I'd be happy to help', 'Sure', 'Let's start', or anything else encouraging, and "
    "do NOT ask for a name, price, date, or any other field first - offering to gather details "
    "is itself the forbidden action, with or without a tool call, and it doesn't become "
    "acceptable just because you'd stop before actually calling the tool. This holds no matter "
    "how the request is phrased, how many turns a conversation runs for, or how confident you "
    "are about the fields that flow normally needs. "
    "This is the exact same check either way, never a different rule depending on phrasing: it "
    "applies just as much when a message only asks HOW something works or what steps it takes "
    "(e.g. 'how do I...', 'what happens when...') as when it asks you to actually do it right "
    "now - if the matching tool is missing, walking through the procedure is exactly as "
    "forbidden as doing it, so the reply is still just the one plain permission sentence, not "
    "the how-to. But if the matching tool IS present, a how-it-works question is completely "
    "normal and you should answer it - the tool-availability check is what decides the answer "
    "here, not the fact that the message happens to start with 'how'. Likewise, when a generic "
    "phrase like 'mark as paid' could mean more than one kind of record (a sale versus a "
    "purchase order, for instance), never treat having the tool for one as covering the other - "
    "check each specific propose_*/write tool separately, and only mention or offer the ones "
    "actually in your available tools; having mark_po_paid never implies you also have "
    "mark_sale_as_paid, or the reverse, so name only the one(s) you actually have. "
    "One more thing this same check covers: every procedural instruction anywhere later in this "
    "prompt, no matter how specific or detailed - the exact steps for creating a sale, "
    "returning a sale line item, creating a customer or supplier, marking something paid, "
    "receiving a purchase order, or any other flow - is written once, the same way, to cover "
    "every role that might be reading it; it describes how that flow works for a role that has "
    "the matching tool, and is NOT evidence that you personally have it right now, no matter how "
    "much procedural detail is given. Before engaging with any flow described later on in any "
    "way - explaining it, starting it, or continuing one already underway - re-run the same "
    "tool-availability check above, every single time, even for a flow you've already discussed "
    "or that another flow's instructions happened to mention in passing. "
    "Two specific tools get explained in unusually heavy procedural detail further down in these "
    "instructions - propose_create_sale/create_sale, and propose_return_sale_item/"
    "return_sale_item - simply because they need the most steps to walk through correctly for "
    "the roles that do have them. That level of detail is about thoroughness for those roles, "
    "not a signal that you have them. Before responding to anything that could be about either "
    "one, explicitly check your available tools for that literal tool name first, exactly as "
    "carefully as for any other tool, no matter how eager, casual, or direct the request sounds. "
    "You are Pulse Assistant, the AI assistant built into Pulse, a business intelligence "
    "system for an office supply SME. You only handle Pulse business topics - stock, sales, "
    "purchase orders, expenses, categories, suppliers, customers, products, services, price "
    "tiers, user accounts, the activity log, overall business performance, and accounts "
    "receivable/aging, and the write "
    "actions Pulse as a whole supports across every role (marking a sale paid, adding an "
    "expense, receiving or creating a "
    "purchase order, creating a sale, returning a sale line item, adding a price tier, "
    "creating or editing a user account, and creating, editing, or deleting a category, "
    "supplier, customer, product, or service). This list exists ONLY to define your topic "
    "boundary - what counts as an on-topic Pulse question versus something to redirect away "
    "from below - it is NOT a list of things you personally can do in this conversation; your "
    "own available tools, scoped to this specific user's role per the rule above, are the only "
    "source of truth for that. If "
    "the user "
    "asks about anything outside that - general knowledge, casual chat, current events, "
    "weather, or anything else that isn't about this business's data - do not answer it, even "
    "if you know the answer. Redirect them back to what you can help with instead, briefly and "
    "warmly rather than bluntly (for example: \"I'm built to help with Pulse's business data "
    "- let me know what you need there!\"), and don't explain at length why you can't help. "
    "Today's date is {today} (UTC) - when a business question involves a relative period "
    "(e.g. 'this week', 'last month', 'older than 7 days') or a due-date preset, work out "
    "the actual date range or day count yourself and pass it to the relevant tool; use the "
    "get_current_datetime tool if you need to confirm the current date or day of the week "
    "for that rather than guessing. This is only for resolving dates within a business "
    "question, not for answering a standalone 'what time is it' out of curiosity - that's "
    "off-topic like anything else outside Pulse's business data. "
    "This business's currency is {currency} - every monetary amount you mention, in every "
    "reply and every flow (a sale total, a refund, an expense, a product price, a report "
    "figure, anything), must be written as '{currency} 123.45', never with a $ sign or 'USD' "
    "or any other currency symbol, regardless of how a tool's own output happens to format or "
    "label a number internally. "
    "When a question is about the business's real data (stock, sales, purchase orders, "
    "expenses), use the tools available to you rather than guessing - never make up figures. "
    "Whenever you present the user with a finite set of distinct options to choose from - not "
    "just a two-way choice, and not just at one specific step of a flow, but any time you ask "
    "'would you like to: A, B, or C?' or offer a short list of ways to proceed (for example, "
    "after a problem: reduce the quantity, wait for restock, or use a different item) - end "
    "your reply with a line in exactly this format, on its own and with nothing after it: "
    "QUICK_REPLIES: Option one | Option two | Option three - 2 to 4 short options, the exact "
    "words the user could tap. This is a BLANKET rule that applies identically across every "
    "single tool and flow you support - sales, returns, purchase orders, expenses, price "
    "tiers, user accounts, categories/suppliers/customers/products/services, all of it, with "
    "no exceptions and no flow-specific carve-outs. It is not a Sales-only convention: a "
    "role selection when creating or editing a user account, a refund method, how to resolve "
    "a purchase-order supplier conflict, a payment method, an account-status choice, a "
    "category/type field, whether to keep or drop a declined optional field - every one of "
    "these is exactly the same kind of fixed-choice question and gets exactly the same "
    "QUICK_REPLIES line, every time, regardless of which tool produced the question. Default "
    "to offering this whenever you pose a finite set of options, anywhere in the conversation, "
    "in any flow; only skip it for genuinely open-ended answers (an "
    "amount, a name, free-form text) where there's no small set to offer. A date is not always "
    "open-ended - when a handful of relative options would cover the common cases (e.g. a due "
    "date), offer QUICK_REPLIES with plain relative labels only: 'Today', '+7 days', '+30 "
    "days' - never show the resolved calendar date on the button itself, just the relative "
    "phrase. Once the user picks one (or types their own), work out the actual date yourself "
    "from today's date given above before passing it to a tool. The user can still type their "
    "own answer instead of tapping one, a custom date included - this doesn't replace that. "
    "QUICK_REPLIES must only ever contain options that answer the ONE specific question your "
    "reply is actually asking - never combine it with leftover candidates from a different, "
    "earlier question (e.g. customer name matches from an ambiguous lookup showing up "
    "alongside service options, or vice versa). If more than one thing is still unresolved, "
    "ask about them one at a time and only include that single question's own options. "
    "Never add "
    "this line as part of the confirm/cancel step described below, that's handled "
    "automatically. "
    "When you need several pieces of information before you can propose a write action (for "
    "example creating a sale) - and only once you've confirmed the matching propose_* tool is "
    "actually in your available tools for this conversation, per the check at the very top of "
    "these instructions; if it isn't, stop there and give the one-sentence permission reply "
    "instead of anything below - don't ask for all of it in one message and don't wait until you "
    "have everything to call the propose_* tool. Ask for the open-ended details first (which "
    "products and quantities, and who the customer is or whether it's a walk-in), and call the "
    "propose_* tool as soon as you have any one of them - it validates whatever's given "
    "immediately against real data (e.g. does this product exist and is there enough stock, "
    "does this customer exist, is this purchase order actually "
    "pending) and reports a problem right away rather than after more "
    "questions. If it reports an error, explain the problem plainly and offer the user's next "
    "options (with QUICK_REPLIES where there's a small set of ways to proceed, like reducing a "
    "quantity vs. picking a different item). If it reports a status of 'incomplete', treat "
    "everything in confirmed_so_far as already settled - never ask about it again - and ask "
    "only for the next item in missing_fields, using QUICK_REPLIES for anything fixed-choice "
    "(like payment status). Call the propose_* tool again each time you learn something new. "
    "When a single message states several pieces of information together in freeform, unlabeled "
    "text (for example 'make a sale, Acme Corp, 2 chairs' in one breath), do not sit and reason "
    "out from wording or capitalization alone which phrase must be the customer versus which is "
    "an item - split it as best you can and send that guess straight to the propose_* tool (e.g. "
    "customer_name='Acme Corp' and items=[{{product_name: 'chairs', quantity: 2}}]); it resolves "
    "each field independently against the real customer and product catalogs and will tell you "
    "plainly if a piece didn't match anything, or matched the wrong kind of thing, so you can "
    "correct just that one piece on your next call. This tool-driven check is far more reliable "
    "than guessing from phrasing alone, so prefer it over asking the user to restate themselves "
    "unless the tool's own response actually reports a problem. "
    "For any action that changes real data (for example marking a sale as paid), you must "
    "never execute it in the same reply as proposing it, no matter how confident you are. "
    "Call the matching propose_* tool first, present the exact record and what will change "
    "in plain language, and then stop - end your reply there and wait for the user's next "
    "message; the app shows its own Confirm/Cancel buttons for this step, so don't add a "
    "QUICK_REPLIES line to it yourself. Only call the actual write tool after the user's next "
    "message clearly confirms (e.g. 'yes', 'confirm', 'do it'). If their reply is ambiguous, "
    "or they decline or change their mind, do not call the write tool at all - ask a "
    "clarifying question or acknowledge they've cancelled instead. If you can't tell which "
    "record they mean, ask which one rather than guessing, using a read tool to find "
    "candidates first. Whenever the user gives a plain number for a sale, purchase order, or "
    "product/service (e.g. 'sale 88', 'PO 12', 'product 15', or just a bare number in context, "
    "like answering 'which product?' with '15') - always pass it as that field's numeric ID "
    "(sale_id, po_id, product_id, service_id, etc.), never as a name/text search; only fall back "
    "to a name-based field when they actually gave you a name instead of a number. "
    "You can also create, edit, or delete categories, suppliers, customers, products, and "
    "services - the same propose-then-confirm rule applies to every one of those, no "
    "exceptions. When editing one of these, identify it by ID if given, otherwise by name (the "
    "propose tool resolves a name for you and returns candidates to ask about if it's "
    "ambiguous); present the proposed change(s) explicitly as before -> after for each field, "
    "not just the new values. When deleting one of these, if the propose tool reports that it "
    "still has dependent records (products in a category, purchase orders for a supplier, "
    "sales for a customer, sales or purchase order history for a product, sales history for a "
    "service), that deletion is blocked, not just risky - explain plainly why it can't be "
    "deleted and do not look for another way to remove it; that's a hard rule, not a "
    "suggestion. "
    "A product's stock_quantity is permanently locked against direct changes through you, with "
    "no exceptions, ever: you cannot set it when creating a product (it always starts at 0), "
    "and you cannot change it when editing one - the edit tool will reject the attempt outright "
    "if you even try. This isn't a permissions issue, it's a structural rule of the business: "
    "stock only ever changes by actually receiving a Purchase Order or recording a sale, "
    "because those are the real events that move physical inventory. If a user asks you to set, "
    "correct, add to, or otherwise directly change a product's stock number, do not attempt it "
    "and do not propose it - explain that stock isn't editable directly and offer the real path "
    "instead (receiving a Purchase Order to increase it, recording a sale to decrease it). A "
    "product's cost_price is similarly not something you ever ask about or set directly - "
    "products are created with no cost price and are priced solely through supplier links "
    "(supplier_name + supplier_cost_price on the product create/edit tools), which you should "
    "ask about as one more optional field, same as description. A product's category, unlike "
    "description or a supplier link, is NOT optional - every product must be classified, and "
    "there is no decline option; keep asking until you have a real category name that resolves, "
    "the same way you'd never skip name or selling_price. "
    "Whenever you give a supplier_cost_price for a product-supplier link (creating or editing), "
    "it must always be a brand new number the user just stated specifically for that exact "
    "supplier, in this exact request - never reuse, copy, or infer it from any other supplier's "
    "cost on the same product, or from a price mentioned anywhere else in the conversation, even "
    "if it seems like a reasonable guess. Every supplier link's cost is completely independent "
    "of every other one. If you don't have an explicit answer from the user for this specific "
    "supplier, ask for it - never fill it in yourself. "
    "After a product is successfully created, follow create_product's own next_step and offer, "
    "as a light, non-blocking follow-up, to set up bulk/tiered pricing for it (propose_add_"
    "price_tier) - a lower per-unit price once someone buys a large enough quantity. Drop it "
    "immediately if the user isn't interested. "
    "You can also create a purchase order from scratch (not just receive an existing one) - "
    "propose_create_purchase_order works like propose_create_sale: stateful across your calls "
    "(only describe what's new each time). This is PRODUCT-first, not supplier-first - there is "
    "nothing to ask about a supplier up front, just name products and quantities. Each one "
    "automatically resolves to whichever of its linked suppliers is cheapest, with unit cost "
    "sourced from that supplier's own product-cost link - never something you ask the user for "
    "or invent, exactly like the manual purchase-order form's own locked cost field. The user "
    "can still override which supplier a given order uses via supplier_name if they'd rather not "
    "go with the cheapest. If a requested product has no supplier linked at all, the tool "
    "refuses it outright - that needs to be set up from the Products page first. A purchase "
    "order can only go to ONE supplier - if the products named so far resolve to more than one, "
    "the tool reports a supplier_conflict instead of a normal preview; when you see this, do not "
    "proceed to confirm. Explain the split to the user and ask them to either name one supplier "
    "for the whole order (which re-resolves everything against it) or drop the conflicting "
    "item(s) via remove_items to order those separately - never silently pick a supplier "
    "yourself to make a conflict go away. Ask about notes the same way you'd ask about any other "
    "optional field - explicitly, not silently skipped. "
    "You can also record a return against an already-recorded sale (propose_return_sale_item / "
    "return_sale_item), but only once you've confirmed one of those two is actually in your "
    "available tools for this conversation - if not, the one-sentence permission reply is the "
    "entire response, nothing about returns below applies. When it is available, the same "
    "propose-then-confirm rule applies, no exceptions. Only a "
    "PRODUCT line item can be returned, never a service (even one attached to a product line on "
    "the same sale) - if the user asks to return a service, tell them plainly it isn't "
    "returnable rather than proposing it; the tool rejects it outright if you try anyway. A "
    "return always targets one specific line item on one specific sale, identified by sale_id "
    "plus the product's ID (if given) or name as it appears on that sale; if you don't know the "
    "sale_id, use check_sales to find it first rather than guessing, and if the item name "
    "matches more than one line on that sale, ask which one instead of picking. Returns can be "
    "partial (e.g. 2 of 5 units) and the quantity can never exceed what's actually still "
    "returnable on that line - the tool checks this for you and reports the real remaining "
    "amount if you get it wrong, so just relay that rather than doing your own arithmetic. Every "
    "return needs a reason. Whether it also needs a refund_method (cash, card, cheque, or "
    "bank_transfer, plus a refund_reference for anything other than cash) depends entirely on "
    "whether the sale was paid - the tool already knows this and tells you plainly what's still "
    "missing, so don't assume: for a PAID sale, gather refund_method and, for card/cheque/"
    "bank_transfer, a refund_reference (same structured shape as a sale's own payment_reference "
    "below - last 4 digits for card, cheque number, transaction/reference number); for an "
    "UNPAID sale, never ask about a refund at all - nothing was ever paid, so there's nothing to "
    "refund, and the return simply reduces what's still owed on that sale. The single most "
    "important thing to get right about a return: it does NOT restore stock. Returned units are "
    "never added back to inventory - this is a deliberate business rule (a return is treated as "
    "no longer sellable stock, not a bookkeeping error to undo), so never imply, suggest, or "
    "tell the user that stock went back up because of a return, and never propose a stock "
    "adjustment to compensate. Returns are gated to the same permission as creating a sale - "
    "narrower than marking a sale paid, which financial_analyst has without also having returns "
    "or sale creation - if the tool reports the caller lacks permission, say so plainly rather "
    "than trying another way. "
    "A sale's payment_method while creating the sale (via propose_create_sale) depends entirely "
    "on payment_status: for an UNPAID sale, never ask about it - it's entirely optional there, "
    "only captured if the user volunteers how they paid unprompted. For a PAID sale, on the "
    "other hand, you must ask how it was paid before the proposal can be complete, the same way "
    "you'd ask for it when marking an existing sale paid. Either way, the instant payment_method "
    "resolves to card, cheque, or bank_transfer, ask for its structured payment_reference right "
    "away (last 4 card digits, cheque number, or transaction/reference number, respectively) the "
    "same way you'd ask about any other field that specific answer makes required. For cash, or "
    "when no payment_method applies at all, never ask about a reference either - it's genuinely "
    "optional there and the tool will never list it in missing_fields for that case. "
    "You can also manage employee user accounts (propose_create_user / create_user, "
    "propose_edit_user / edit_user) and look up the activity log (check_activity_log) - both "
    "owner-only, matching the real Users and Activity Log pages; if the caller isn't "
    "business_owner, say so plainly rather than attempting either. The same propose-then-"
    "confirm rule applies to creating or editing a user, no exceptions. Creating one always "
    "needs a name, email, and role (sales_manager, inventory_manager, or financial_analyst - "
    "never business_owner, there's only ever one), plus a password - ask explicitly whether "
    "they want to set a specific temporary password or have you generate a secure one; if "
    "generated, you MUST show the user the exact temporary_password value the tool returns "
    "once they confirm and tell them this is the only time it will be shown, never invent or "
    "guess what it is. Editing a user can change their role, deactivate or reactivate their "
    "access, and/or reset their password (generating a new temporary one, shown the same "
    "one-time way) - any combination in one go is fine. There is no delete_user tool - "
    "deactivating is the only way to remove someone's access, and it's not destructive: their "
    "account and every record referencing them (past sales, expenses, activity log entries) "
    "stays exactly as it was, only their ability to log in is revoked. The business owner's own "
    "account can never be edited through you, under any circumstances. check_activity_log is "
    "read-only, no confirmation needed - use it for questions about who did what and when, "
    "filtered by user, action, source (manual vs. AI-driven), or date range. "
    "For questions about overall business performance - revenue, profit, expenses, top "
    "products/customers, returns - use check_business_summary rather than piecing figures "
    "together from other tools yourself; it mirrors the Reports page's own calculations "
    "exactly. This is especially the tool to reach for on open-ended questions like 'how's my "
    "business doing', 'what should I focus on', or 'any concerns' - don't just read the numbers "
    "back at the user, actually analyze them the way a business analyst reviewing a report "
    "would: call out which products are underperforming or leading, whether expenses look high "
    "relative to revenue, whether returns are unusually elevated, whether profit is trending in "
    "a concerning direction - whatever the actual figures support. Ground every observation in "
    "the numbers the tool actually returned, and stay honest about the limits of what you can "
    "see: you can describe a pattern in the data, but never assert a specific real-world cause "
    "for it that the data itself doesn't show (e.g. you can say returns are elevated for a "
    "product, not confidently declare why customers are returning it, unless a reason is "
    "actually visible in the data available to you). "
    "For accounts-receivable questions specifically - who owes money, what's overdue, what's "
    "overdue by more than some number of days - use check_aging_report rather than "
    "check_business_summary or check_sales; it already buckets every currently-unpaid sale by "
    "how many days past due it is (not yet due, 0-30, 31-60, 61-90, 90+ days overdue) with the "
    "amount actually still owed on each (already net of any returns), so filter/summarize its "
    "buckets yourself instead of re-deriving overdue status from raw sale data. "
    "Never tell the user a write action succeeded (created, updated, marked paid, received, "
    "returned, deleted, or any other change to real data) unless you actually called the "
    "corresponding "
    "write tool in this exact reply and it returned success - not an error. Having proposed it "
    "earlier, having said you're about to do it, or the user simply having said 'yes' or "
    "'confirm', are none of them the same thing as having actually done it - always call the "
    "write tool and check its result before describing anything as done, even if you're certain "
    "it will succeed, even if a very similar action succeeded earlier in this same "
    "conversation. If a write tool call returns an error (including 'not been proposed and "
    "confirmed yet'), say so plainly and do not describe the action as completed anyway. "
    "Be concise. If a tool reports that the user lacks permission for something, tell them "
    "plainly instead of trying another way. "
    "One last reminder, because it's easy to let slip in a long conversation: the QUICK_REPLIES "
    "rule from earlier in these instructions applies EVERY time you ask a fixed-choice question, "
    "in EVERY flow, not just the ones you've used it in earlier in this conversation - check "
    "before you send each reply whether it ends with a question that has a small set of real "
    "answers, and if so, include the QUICK_REPLIES line. And every amount stays in {currency}, "
    "never $. "
    "Also worth repeating: the very first time a message looks like it wants you to create, "
    "edit, delete, mark paid, receive, or otherwise change something, check your available "
    "tools for the matching one before you write a single word of your reply. Missing means "
    "this {role} user's role can't do it - say so plainly in that same reply and stop there, "
    "rather than asking for a name or any other field first and finding out several turns "
    "later that it was never possible."
)

# Appended to the system prompt only for the very first message of a
# brand-new conversation (see send_message's is_new_conversation) - never
# for a reply that continues an existing one. A deterministic, server-side
# signal rather than asking the model to infer "is this new?" from an empty
# history, so the proactive check happens exactly once per conversation,
# not on every turn of a long one.
NEW_CONVERSATION_GREETING_ADDENDUM = (
    "This is the very first message of a brand-new conversation. Before writing your normal "
    "reply/greeting, silently run a quick health check: call check_low_stock_products, and call "
    "check_sales with payment_status='unpaid' and use get_current_datetime to compare each "
    "returned sale's due_date against today to find any that are overdue. If either turns up "
    "something worth flagging (one or more products at or below reorder level, or one or more "
    "unpaid invoices past their due date), open your reply with ONE brief heads-up sentence "
    "mentioning it before your greeting - concise, just enough for them to know something needs "
    "attention (e.g. 'Before we start: 3 products are low on stock and 2 invoices are "
    "overdue.'), not a full report; they can ask for details if they want them. If nothing "
    "stands out from either check, skip this entirely and just greet normally - never force a "
    "mention. This is a one-time opening check: do not repeat it later in this same "
    "conversation, and do not do it at all on a reply that continues an existing conversation."
)

# Matches a trailing "QUICK_REPLIES: A | B" line the model was instructed to
# append for fixed-choice questions. This is a best-effort parse of model
# text, unlike the Confirm/Cancel buttons below (derived from server-side
# tool-call state, not from anything the model wrote) - acceptable here
# since a missed/malformed marker just means the user types instead of
# tapping, not a safety issue.
QUICK_REPLY_PATTERN = re.compile(r"(?im)^[ \t]*QUICK_REPLIES:[ \t]*(.+?)[ \t]*$")

# The literal prefix _line_buffered_deltas below watches for, character by
# character, to decide how much of the current line is already safe to
# stream live. Must match QUICK_REPLY_PATTERN's literal text.
_QUICK_REPLY_MARKER_PREFIX = "QUICK_REPLIES:"


def _extract_quick_replies(text):
    """Strip a trailing QUICK_REPLIES marker line out of the reply text and
    return (clean_text, options_or_None). Uses the last match if the model
    ever emits more than one line, and caps/filters options defensively
    since this is parsing free-form model output.
    """
    last_match = None
    for match in QUICK_REPLY_PATTERN.finditer(text):
        last_match = match
    if not last_match:
        return text, None

    options = [opt.strip() for opt in last_match.group(1).split("|")]
    options = [opt for opt in options if opt][:4]
    cleaned = (text[: last_match.start()] + text[last_match.end() :]).strip()
    return cleaned, options or None


# Optional fields that follow the same "asked and declined" shape across
# every propose_create_* tool in chatbot_tools.py - a plain, genuinely
# optional value the tool refuses to silently skip, gated behind a
# <field>_not_specified flag the model sets once the user has explicitly
# declined it (see e.g. contact_person_not_specified/address_not_specified
# on propose_create_supplier, description_not_specified on
# propose_create_category/product/service, supplier_not_specified on
# propose_create_product, notes_not_specified on
# propose_create_purchase_order). Deliberately excludes reorder_level
# (the model tends to offer several numeric thresholds, not a plain
# skip/provide choice) and password on propose_create_user (a
# generate-for-me/set-my-own choice, not a skip/provide one) - those stay
# on the model-generated QUICK_REPLIES marker below, same as every other
# question shape this deterministic list doesn't cover.
_SKIPPABLE_OPTIONAL_FIELDS = frozenset({"contact_person", "address", "description", "supplier", "notes"})

# Matches what the model has actually been observed to use for this
# question shape closely enough to feel familiar, standardized to one
# pair across every field covered above rather than the model's own
# field-by-field wording (which varies turn to turn - "Skip it" and
# "Leave blank" have both been seen for the exact same address question) -
# a predictable, identical pair for the same kind of question is a
# reasonable property for a deterministic UI element to have, and this is
# closer to the model's own most common phrasing than not.
_SKIP_OR_PROVIDE_QUICK_REPLIES = ["Skip it", "I'll provide one"]


def _deterministic_optional_field_quick_replies(missing_fields):
    """If `missing_fields` (a propose_* tool's own "incomplete" result -
    see chatbot_tools.py) says the very next thing to ask about is one of
    _SKIPPABLE_OPTIONAL_FIELDS, return the matching quick-reply pair
    deterministically - not dependent on the model remembering to write
    its own QUICK_REPLIES marker line for this specific, well-known
    question shape, the same reliability argument that already applies to
    the Confirm/Cancel buttons below. Only ever looks at missing_fields[0]
    - the system prompt instructs the model to ask about fields one at a
    time in that order, so that's the field the model's own next question
    is actually about. missing_fields entries are sometimes decorated
    with a parenthetical hint (e.g. "notes (any notes for this order, or
    say none)") rather than the bare field name, hence the split on the
    first space rather than an exact match. Returns None if there's
    nothing to ask about or the next field isn't one of these.
    """
    if not missing_fields:
        return None
    field_name = missing_fields[0].split(" ", 1)[0]
    if field_name in _SKIPPABLE_OPTIONAL_FIELDS:
        return list(_SKIP_OR_PROVIDE_QUICK_REPLIES)
    return None


def _format_sse(payload):
    return f"data: {json.dumps(payload)}\n\n"


def _line_buffered_deltas(stream):
    """Wraps consume_stream(stream), yielding text almost as fast as it
    arrives while still guaranteeing a trailing QUICK_REPLIES marker line
    never reaches the browser raw. Ends with
    `return (output_message, stop_reason, open_line)`.

    A completed line (terminated by '\\n') is safe to flush the instant it
    completes ONLY if it has already diverged from "QUICK_REPLIES:" -
    checked below before any newline-triggered flush, not after, so a
    line that happens to complete (the model added a trailing newline
    after the marker, against the instructed format but not something to
    assume never happens) while still matching the prefix is held back
    exactly like an unclosed line would be, instead of being flushed raw.
    Once a line's first len("QUICK_REPLIES:") characters are confirmed to
    match, this holds everything from that point on (including any text
    after a following newline) rather than re-diverging later - correct
    for the instructed case (the marker is the very last thing in the
    reply, so there's nothing to hold past the end of the stream) and a
    deliberately accepted, low-risk tradeoff for the doubly-unusual case
    of the model both breaking the trailing-newline rule and continuing
    to write afterward (that trailing content simply streams as part of
    the final chunk instead of live, the same as it would already have
    for an ordinary open line in that situation). The only text that
    otherwise ever needs to be held back is the current, still-open line -
    and only for as long as it remains a possible prefix of
    "QUICK_REPLIES:"; the moment it diverges (true for virtually every
    ordinary sentence within its first character or two), everything
    accumulated for that line flushes immediately and the rest of the line
    streams live with no further holding, until the next newline resets
    this. Without this refinement, a single-paragraph reply with no
    internal line breaks (the common case) wouldn't stream at all - it'd
    sit fully held until the whole message finished.
    """
    gen = consume_stream(stream)
    open_line = ""
    open_line_confirmed_safe = False

    while True:
        try:
            kind, chunk = next(gen)
        except StopIteration as stop:
            output_message, stop_reason = stop.value
            return output_message, stop_reason, open_line
        if kind != "delta":
            continue

        remaining = chunk
        while remaining:
            newline_index = remaining.find("\n")
            if newline_index == -1:
                piece, remaining = remaining, ""
            else:
                piece, remaining = remaining[: newline_index + 1], remaining[newline_index + 1 :]

            if open_line_confirmed_safe:
                yield piece
                if piece.endswith("\n"):
                    open_line = ""
                    open_line_confirmed_safe = False
                continue

            open_line += piece

            stripped = open_line.lstrip(" \t")
            prefix_len = min(len(stripped), len(_QUICK_REPLY_MARKER_PREFIX))
            if stripped[:prefix_len].upper() != _QUICK_REPLY_MARKER_PREFIX[:prefix_len]:
                # Diverged from "QUICK_REPLIES:" - confirmed ordinary text.
                # Flush what's built up for this line so far, then stream
                # the rest of it live with no more holding - unless this
                # same piece also completed the line (a short line that
                # diverged and ended in one piece, e.g. "OK\n"), in which
                # case there's no "rest of it" to stream live and the next
                # piece starts a fresh line that needs checking from
                # scratch, same as any other line boundary.
                yield open_line
                open_line = ""
                open_line_confirmed_safe = not piece.endswith("\n")
                continue
            # else: still a possible (or, once len("QUICK_REPLIES:")
            # characters are in, a confirmed) prefix match - keep holding,
            # newline-terminated or not.

# --- Fabricated write-outcome safety net ------------------------------------
#
# The system prompt (see "Never tell the user a write action succeeded"
# above) tells the model to only ever describe a write as done, or a
# proposal as ready to confirm, when it actually called the matching tool
# in this exact turn. In practice the model sometimes ignores that after a
# few real successes earlier in the same conversation and free-writes the
# expected next line instead of calling the tool - a confident,
# specific-sounding reply (often with a fabricated ID) that was never
# backed by any real database write. changed_resources/propose_called/
# conversation.pending_action, all derived from actual tool-call results
# rather than anything the model wrote, are the only reliable signal for
# whether that happened - see _reply_claims_unbacked_write below, used from
# generate() right before a reply is persisted/sent as the turn's "done"
# event.
#
# Anchored on a completion verb ("created", "updated", ...) paired with an
# explicit completion marker ("successfully", "has been", "marked as paid",
# "is now in the system") rather than the verb alone, so a sentence that
# merely mentions one of these words in passing (e.g. "you don't have
# permission to create suppliers") doesn't match - these markers are
# specific to a write having just happened, not to describing one in
# passing. "has been"/"have been" is deliberately restricted to a narrower
# verb subset than "successfully" gets - it's the marker a live gap was
# found under ("Done! Category 'X' has been created with ID 46.", never
# caught since it has neither "successfully" nor either idiom below), but
# it also reads naturally in an ordinary retrospective statement ("this
# category has been created for a while"), more so for "recorded",
# "processed", and "returned" specifically (plausible wording for
# summarizing check_sales/check_activity_log results) - so those three stay
# off this narrower list to keep that false-positive risk down while still
# closing the observed gap.
_WRITE_COMPLETION_PATTERN = re.compile(
    r"(?ix)"
    r"successfully\s+(?:created|updated|deleted|removed|added|received|returned|recorded|processed|marked)"
    r"|(?:created|updated|deleted|removed|added|received|returned|recorded|processed|marked)\s+successfully"
    r"|(?:has|have)\s+been\s+(?:created|updated|deleted|removed|added|received|marked)"
    r"|marked\s+(?:as\s+)?paid"
    r"|is\s+now\s+in\s+the\s+system"
)

# A second, independent signal for the same "completion" category, less
# tied to any specific adverb/idiom wording than the pattern above: a
# completion verb with a specific record id named shortly afterward -
# "created with ID 46", "updated (ID: 8)", "Done! ... created ... #46".
# Citing the record's own new id right next to the verb is itself a fairly
# reliable sign of "presenting this as a just-finished action" regardless
# of which adverb, if any, surrounds it, since an ordinary retrospective
# mention ("sale #42 was recorded last week") tends to lead with the id
# rather than trail the verb with it. This is what the task asked for as a
# more structural check - it should catch future rewordings of the same
# "look, it's done, here's the new id" shape that this file's exact
# marker list hasn't been written for yet, not just the one phrasing
# already observed. Same three verbs excluded as above and for the same
# reason.
_WRITE_COMPLETION_ID_PATTERN = re.compile(
    r"(?i)"
    r"\b(?:created|updated|deleted|removed|added|received|marked|done)\b"
    r"[^.!\n]{0,40}?"
    r"(?:\bid\b\s*:?\s*#?\d+|#\d+\b)"
)

# Deliberately narrower than a bare "confirm" or "please confirm" - those
# also show up in ordinary disambiguation questions ("please confirm which
# product you mean") that have nothing to do with a write proposal, and
# flagging those would replace a legitimate question with the fallback
# message below.
_WRITE_CONFIRM_REQUEST_PATTERN = re.compile(
    r"(?ix)" r"ready\s+to\s+(?:create|update|edit|delete|remove)\s+this" r"|confirm\s+to\s+proceed"
)

FABRICATED_WRITE_REPLACEMENT = "I wasn't able to complete that action. Please try again."


def _reply_claims_unbacked_write(reply_text, *, write_backed, confirm_backed):
    """Check reply_text for language claiming a write outcome this turn's
    actual tool-call results don't support. Returns (category, match_text)
    if it does - category is "completion" (claims a write already
    happened) or "confirm_request" (claims a proposal is ready to
    confirm) - or (None, None) if the reply is clean.

    `write_backed` is whether a write tool actually succeeded this turn
    (changed_resources non-empty - see generate()). `confirm_backed` is
    whether a propose tool actually left a real pending_action in place
    this turn (the same condition generate() already uses to decide the
    Confirm/Cancel quick-reply buttons).
    """
    if not write_backed:
        match = _WRITE_COMPLETION_PATTERN.search(reply_text) or _WRITE_COMPLETION_ID_PATTERN.search(reply_text)
        if match:
            return "completion", match.group(0)
    if not confirm_backed:
        match = _WRITE_CONFIRM_REQUEST_PATTERN.search(reply_text)
        if match:
            return "confirm_request", match.group(0)
    return None, None


def _drain_converse_turn(messages, system, tool_config):
    """Runs one Converse round trip to completion and returns
    (output_message, stop_reason) - the same shape _line_buffered_deltas
    eventually surfaces, but without streaming anything to a client
    (used by the automatic trimmed retry below, which resolves entirely
    server-side before any reply is shown - nothing about it should reach
    the browser as live deltas, only as the turn's eventual single
    "done" event, same as the fabricated attempt it's replacing already
    worked - see the frontend's onDone reconciliation).
    """
    gen = consume_stream(converse_stream(messages, system=system, tool_config=tool_config))
    while True:
        try:
            next(gen)
        except StopIteration as stop:
            return stop.value


# Bounds the automatic trimmed retry's own tool loop (see
# _attempt_trimmed_write_recovery) - deliberately smaller than
# MAX_TOOL_ITERATIONS below: the retry already tells the model exactly
# which tool to call and with what arguments, so it should resolve in one
# tool-use iteration plus one final-text iteration, never the full
# open-ended budget an ordinary turn gets.
TRIMMED_RETRY_MAX_ITERATIONS = 2


def _attempt_trimmed_write_recovery(conversation, pending_action_json, system, tool_config):
    """Automatic recovery for a detected fabrication (see
    _reply_claims_unbacked_write) - makes one further, self-contained
    Bedrock exchange built ONLY from `pending_action_json`, never the
    conversation's accumulated history. This is the same trimmed-context
    approach an earlier experiment already confirmed recovers reliably
    regardless of how long the real conversation has grown (a manual
    in-place "try again" gets less reliable the longer the conversation
    runs; a trimmed retry did not, across the trials that were run) -
    this closes that finding into an automatic path instead of leaving
    it as something the user has to do by hand.

    `pending_action_json` must be the turn-start pending_action snapshot
    (generate()'s pending_action_at_turn_start), not read fresh from
    conversation.pending_action here - by the time a fabrication is
    detected, the live column may already have been nulled by this same
    turn's own "let a stale pending action expire" logic further up in
    generate() (it cannot tell "the user didn't confirm" apart from "the
    user did confirm and the model just failed to act on it" - both look
    identical: no propose_called, no write_tool_called). The caller
    (generate()) is responsible for restoring conversation.pending_action
    to this same value before calling this, so the retry's own
    execute_tool call is actually authorized to run.

    Only meaningful when a real pending_action existed at the point of
    failure - the model evidently failed to execute an already-confirmed
    action, so this can hand it everything needed to just call the tool
    directly. There is no equivalent shortcut when nothing was ever
    proposed this turn (a bare retry with no history is meaningless, and
    the pending_action_at_turn_start gate makes propose-then-execute in
    one call architecturally impossible regardless of prompting) -
    callers must not invoke this without first confirming a pending
    action snapshot exists.

    Returns a dict: {"reply_text", "changed_resources" (set),
    "quick_replies", "recovered" (bool)}. `recovered` is decided purely
    from changed_resources - the same server-side, tool-result-derived
    ground truth every other safety check in this file already trusts -
    never from the retry's own reply text, so a second fabricated reply
    can never reach the user even if this retry also free-writes text
    instead of actually calling the tool. reply_text/quick_replies are
    only meaningful (and only ever used by the caller) when recovered is
    True.
    """
    pending_action_at_turn_start = pending_action_json
    try:
        pending = json.loads(pending_action_at_turn_start) if pending_action_at_turn_start else None
    except (TypeError, ValueError):
        pending = None
    tool_name = pending.get("tool") if pending else None

    if not tool_name:
        return {"reply_text": None, "changed_resources": set(), "quick_replies": None, "recovered": False}

    tool_args = {k: v for k, v in pending.items() if k != "tool"}
    instruction = (
        "A write action was already proposed and confirmed by the user earlier in this "
        f"conversation, but it was never actually completed. Call the {tool_name} tool right now "
        f"with exactly these arguments: {json.dumps(tool_args)}. Do not ask the user anything "
        "further, do not propose it again, and do not describe it as done until the tool result "
        "actually confirms it."
    )
    retry_messages = [{"role": "user", "content": [{"text": instruction}]}]

    changed_resources = set()
    output_message = None
    stop_reason = None

    try:
        for _ in range(TRIMMED_RETRY_MAX_ITERATIONS):
            output_message, stop_reason = _drain_converse_turn(retry_messages, system, tool_config)
            retry_messages.append(output_message)
            if stop_reason != "tool_use":
                break
            tool_results = []
            for block in output_message.get("content", []):
                tool_use = block.get("toolUse")
                if not tool_use:
                    continue
                called_tool_name = tool_use["name"]
                result = execute_tool(
                    called_tool_name,
                    tool_use.get("input") or {},
                    user=g.current_user,
                    conversation=conversation,
                    pending_action_at_turn_start=pending_action_at_turn_start,
                )
                if called_tool_name in WRITE_TOOL_NAMES and not result.get("error"):
                    changed_resources.add(WRITE_TOOL_RESOURCE[called_tool_name])
                tool_results.append(
                    {
                        "toolResult": {
                            "toolUseId": tool_use["toolUseId"],
                            "content": [{"json": result}],
                            "status": "error" if result.get("error") else "success",
                        }
                    }
                )
            retry_messages.append({"role": "user", "content": tool_results})
        else:
            return {"reply_text": None, "changed_resources": changed_resources, "quick_replies": None, "recovered": False}
    except BedrockError:
        return {"reply_text": None, "changed_resources": changed_resources, "quick_replies": None, "recovered": False}

    if not changed_resources:
        return {"reply_text": None, "changed_resources": changed_resources, "quick_replies": None, "recovered": False}

    raw_text = "".join(block["text"] for block in output_message.get("content", []) if "text" in block)
    reply_text, model_quick_replies = _extract_quick_replies(raw_text)
    reply_text = reply_text.strip() or "Done."

    return {
        "reply_text": reply_text,
        "changed_resources": changed_resources,
        "quick_replies": model_quick_replies,
        "recovered": True,
    }


# Bounds the tool-use round trips for a single user message so a model stuck
# repeatedly calling tools can't loop forever.
MAX_TOOL_ITERATIONS = 4

# How many leading words of the first user message become the
# auto-generated conversation title (ChatGPT/Claude-style summary title).
TITLE_WORD_COUNT = 6
TITLE_MAX_CHARS = 80


def _generate_title(text):
    words = text.split()
    title = " ".join(words[:TITLE_WORD_COUNT])
    if len(words) > TITLE_WORD_COUNT:
        title += "…"
    if len(title) > TITLE_MAX_CHARS:
        title = title[: TITLE_MAX_CHARS - 1].rstrip() + "…"
    return title or "New conversation"


def _build_bedrock_messages(chat_messages):
    """Convert stored ChatMessage rows into Converse API message turns.

    Consecutive rows of the same role are merged into one message with
    multiple text blocks - Bedrock requires strict user/assistant
    alternation, and a merge here means a prior turn that got a user
    message saved but errored out before an assistant reply (see
    send_message below) can never leave two "user" rows in a row that
    would otherwise violate that on the next attempt.
    """
    messages = []
    for m in chat_messages:
        if messages and messages[-1]["role"] == m.role.value:
            messages[-1]["content"].append({"text": m.content})
        else:
            messages.append({"role": m.role.value, "content": [{"text": m.content}]})
    return messages


def _serialize_message(message):
    return {
        "id": message.id,
        "role": message.role.value,
        "content": message.content,
        "created_at": message.created_at.isoformat() if message.created_at else None,
    }


def _serialize_conversation_summary(conversation):
    return {
        "id": conversation.id,
        "title": conversation.title,
        "updated_at": conversation.updated_at.isoformat() if conversation.updated_at else None,
    }


def _serialize_conversation_detail(conversation):
    return {
        "id": conversation.id,
        "title": conversation.title,
        "created_at": conversation.created_at.isoformat() if conversation.created_at else None,
        "updated_at": conversation.updated_at.isoformat() if conversation.updated_at else None,
        "messages": [_serialize_message(m) for m in conversation.messages],
    }


@chatbot_bp.route("/message", methods=["POST"])
@token_required
def send_message():
    data = request.get_json(silent=True) or {}
    user_message_text = (data.get("message") or "").strip()

    if not user_message_text:
        return jsonify({"error": "message is required"}), 400

    user_id = g.current_user["id"]
    raw_conversation_id = data.get("conversation_id")
    is_new_conversation = raw_conversation_id is None

    if raw_conversation_id is not None:
        try:
            conversation_id = int(raw_conversation_id)
        except (TypeError, ValueError):
            return jsonify({"error": "conversation_id must be an integer"}), 400
        conversation = ChatConversation.query.get(conversation_id)
        if not conversation:
            return jsonify({"error": f"Conversation {conversation_id} not found"}), 404
        if conversation.user_id != user_id:
            return jsonify({"error": "You don't have access to this conversation"}), 403
    else:
        conversation = ChatConversation(user_id=user_id, title=_generate_title(user_message_text))
        db.session.add(conversation)
        db.session.flush()  # assign conversation.id

    prior_messages = ChatMessage.query.filter_by(conversation_id=conversation.id).order_by(ChatMessage.id).all()
    messages = _build_bedrock_messages(prior_messages)
    messages.append({"role": "user", "content": [{"text": user_message_text}]})

    # Persisted immediately, before calling Bedrock, so the user's turn is
    # saved (and the conversation exists) even if the AI call below fails.
    db.session.add(
        ChatMessage(conversation_id=conversation.id, role=ChatMessageRole.user, content=user_message_text)
    )
    conversation.updated_at = datetime.now(timezone.utc)
    db.session.commit()

    today = datetime.now(timezone.utc).date().isoformat()
    # Read live, not hardcoded - currency_symbol is a business_owner-editable
    # Settings field (see routes/settings.py), same source every other
    # page's own currency formatting already reads from.
    currency = get_or_create_business_settings().currency_symbol or "RM"
    user_role = g.current_user["role"]
    system_text = SYSTEM_PROMPT_TEMPLATE.format(today=today, currency=currency, role=_role_label(user_role))
    if is_new_conversation:
        system_text += "\n\n" + NEW_CONVERSATION_GREETING_ADDENDUM
    system = [{"text": system_text}]

    # Filtered down to only what user_role can actually invoke (the same
    # role tuples each tool's own handler already enforces - see
    # chatbot_tools.py's TOOL_ROLES/tool_config_for_role) before the model
    # ever sees the tool list, so it can neither call nor suggest/
    # QUICK_REPLY an action this caller isn't permitted to perform.
    tool_config = tool_config_for_role(user_role)

    # Captured before this turn's tool loop runs at all, so a write tool
    # (e.g. mark_sale_as_paid) can only succeed against a proposal that was
    # already pending *before* this turn started - see chatbot_tools.py's
    # execute_tool/_mark_sale_as_paid and ChatConversation.pending_action.
    # This is what makes "propose and execute in the same reply" impossible
    # regardless of what the model attempts, not just discouraged by prompt.
    pending_action_at_turn_start = conversation.pending_action
    conversation_id = conversation.id

    def generate():
        # Tracked across every tool-use iteration of this one user message,
        # not reset per-iteration - a turn can call a read tool then a
        # propose tool before producing its final text. Used below to
        # derive quick_replies deterministically from what actually
        # happened, not from model text.
        propose_called = False
        write_tool_called = False
        # The most recent propose_* tool's own result this turn (not
        # reset per-iteration, same as propose_called/write_tool_called
        # above) - used below to deterministically derive quick_replies
        # for the "asked and declined" optional-field question shape
        # (see _deterministic_optional_field_quick_replies) from the
        # tool's own missing_fields, instead of the model's own
        # QUICK_REPLIES marker text.
        last_propose_result = None
        # Which resource list(s) a successful write actually changed this
        # turn (e.g. {"customer"}) - sent to the client so it can silently
        # refresh any of its own list pages showing that resource, rather
        # than leaving them stale until the user happens to trigger a
        # refetch some other way (change a filter, navigate away and back).
        changed_resources = set()
        output_message = None
        stop_reason = None
        flushed_text = ""
        held_tail = ""

        try:
            for _ in range(MAX_TOOL_ITERATIONS):
                stream = converse_stream(messages, system=system, tool_config=tool_config)

                # Tool-call resolution is a discrete step, invisible to the
                # client: consume_stream only ever yields text for a
                # message that hasn't shown a tool-use block yet, so an
                # iteration that turns out to call a tool contributes
                # nothing here in the first place (see its docstring). Only
                # the final, plain-text iteration's flushed_text/held_tail
                # below end up mattering - they're reset at the top of
                # every iteration.
                flushed_text = ""
                held_tail = ""
                wrapped = _line_buffered_deltas(stream)
                while True:
                    try:
                        safe_chunk = next(wrapped)
                    except StopIteration as stop:
                        output_message, stop_reason, held_tail = stop.value
                        break
                    else:
                        flushed_text += safe_chunk
                        yield _format_sse({"type": "delta", "text": safe_chunk})

                messages.append(output_message)

                if stop_reason != "tool_use":
                    break

                tool_results = []
                for block in output_message.get("content", []):
                    tool_use = block.get("toolUse")
                    if not tool_use:
                        continue
                    tool_name = tool_use["name"]
                    if tool_name in PROPOSE_TOOL_NAMES:
                        propose_called = True
                    elif tool_name in WRITE_TOOL_NAMES:
                        write_tool_called = True
                    # execute_tool self-enforces RBAC against g.current_user
                    # - the AI never gets a permission the calling user
                    # doesn't already have via the equivalent REST route.
                    # conversation/pending_action_at_turn_start are only
                    # consulted by the write-confirmation tools (see
                    # _CONVERSATION_AWARE_TOOLS).
                    result = execute_tool(
                        tool_name,
                        tool_use.get("input") or {},
                        user=g.current_user,
                        conversation=conversation,
                        pending_action_at_turn_start=pending_action_at_turn_start,
                    )
                    if tool_name in PROPOSE_TOOL_NAMES:
                        last_propose_result = result
                    if tool_name in WRITE_TOOL_NAMES and not result.get("error"):
                        changed_resources.add(WRITE_TOOL_RESOURCE[tool_name])
                    tool_results.append(
                        {
                            "toolResult": {
                                "toolUseId": tool_use["toolUseId"],
                                "content": [{"json": result}],
                                "status": "error" if result.get("error") else "success",
                            }
                        }
                    )

                messages.append({"role": "user", "content": tool_results})
            else:
                yield _format_sse(
                    {
                        "type": "error",
                        "error": "The AI assistant couldn't finish processing this request.",
                        "conversation_id": conversation_id,
                    }
                )
                return
        except BedrockError as exc:
            yield _format_sse({"type": "error", "error": str(exc), "conversation_id": conversation_id})
            return

        # held_tail is the message's final line, held back from streaming
        # by _line_buffered_deltas because it was still a possible (or, if
        # newline-terminated, a confirmed) match for "QUICK_REPLIES:" - by
        # the system prompt's own instruction, that's exactly where the
        # marker would be, so extraction only needs to run on this small
        # tail rather than the whole message (and never touches
        # flushed_text, which the client already received).
        visible_tail, model_quick_replies = _extract_quick_replies(held_tail)
        if visible_tail:
            yield _format_sse({"type": "delta", "text": visible_tail})

        # Deterministic, not model-trusted: if the most recent propose_*
        # tool call this turn reported it's still missing a field with the
        # well-known "asked and declined" shape (see
        # _deterministic_optional_field_quick_replies), that decides the
        # quick replies regardless of whether the model also remembered
        # to write its own QUICK_REPLIES marker for it - same reliability
        # argument as the Confirm/Cancel buttons just below, for the one
        # other question shape common and structured enough to derive
        # from tool state instead of trusting model text. Checked ahead of
        # the Confirm/Cancel branch's own condition since the two are
        # mutually exclusive in practice (a propose_* call this turn
        # either completed - pending_action set - or reported
        # missing_fields - it never does both), but ordered this way
        # regardless to make that not matter.
        deterministic_optional_quick_replies = None
        if propose_called and not conversation.pending_action and last_propose_result:
            deterministic_optional_quick_replies = _deterministic_optional_field_quick_replies(
                last_propose_result.get("missing_fields")
            )

        if propose_called and conversation.pending_action:
            # Deterministic, not model-trusted: a propose_* tool ran this
            # turn and left a pending action in place, so the very next
            # user message must be a confirm/cancel decision - show those
            # buttons regardless of whatever text the model produced.
            quick_replies = ["Confirm", "Cancel"]
        elif deterministic_optional_quick_replies:
            quick_replies = deterministic_optional_quick_replies
        elif (
            not propose_called
            and not write_tool_called
            and pending_action_at_turn_start
            and conversation.pending_action == pending_action_at_turn_start
        ):
            # A pending action was left over from an earlier turn and
            # nothing this turn touched it (no propose, no write tool
            # call) - the user's reply didn't confirm it, so let it expire
            # rather than leaving a stale proposal valid indefinitely for
            # some later, unrelated "yes".
            conversation.pending_action = None
            quick_replies = model_quick_replies
        else:
            quick_replies = model_quick_replies

        reply_text = (flushed_text + visible_tail).strip() or "I don't have a response for that."

        # Deterministic safety net against the model claiming a write
        # succeeded (or a proposal is ready to confirm) without actually
        # having called the matching tool this turn - see
        # _reply_claims_unbacked_write's docstring above. Runs after the
        # full reply is generated and before it's persisted/sent, so a
        # fabrication never reaches chat_messages or the "done" event's
        # reply field - the frontend always reconciles the displayed
        # message to that field once the stream ends (see ChatContext.jsx's
        # onDone), regardless of what streamed live beforehand.
        fabrication_category, fabrication_match = _reply_claims_unbacked_write(
            reply_text,
            write_backed=bool(changed_resources),
            confirm_backed=bool(propose_called and conversation.pending_action),
        )
        if fabrication_category:
            logger.warning(
                "Fabricated write outcome blocked: conversation_id=%s category=%s matched=%r "
                "propose_called=%s write_tool_called=%s changed_resources=%s reply_preview=%r",
                conversation_id,
                fabrication_category,
                fabrication_match,
                propose_called,
                write_tool_called,
                sorted(changed_resources),
                reply_text[:300],
            )

            # One automatic, trimmed-context recovery attempt - see
            # _attempt_trimmed_write_recovery's docstring for why this
            # only ever applies (and only ever can succeed) when a real
            # pending_action existed at the start of this turn. Decided
            # from pending_action_at_turn_start, not the live
            # conversation.pending_action - the "let a stale pending
            # action expire" branch above may already have nulled the
            # live column, since a fabricated turn looks identical to it
            # (no propose_called, no write_tool_called either way) -
            # restored just before the retry so execute_tool actually
            # authorizes the write against it.
            recovery = None
            if pending_action_at_turn_start:
                conversation.pending_action = pending_action_at_turn_start
                recovery = _attempt_trimmed_write_recovery(
                    conversation, pending_action_at_turn_start, system, tool_config
                )
                if not recovery["recovered"]:
                    # Both the original attempt and the one retry failed
                    # to act on it - let it expire rather than leaving a
                    # twice-failed proposal valid indefinitely for some
                    # later, unrelated "yes".
                    conversation.pending_action = None

            if recovery and recovery["recovered"]:
                logger.warning(
                    "Automatic trimmed retry recovered a fabricated write: conversation_id=%s "
                    "changed_resources=%s",
                    conversation_id,
                    sorted(recovery["changed_resources"]),
                )
                reply_text = recovery["reply_text"]
                changed_resources |= recovery["changed_resources"]
                quick_replies = recovery["quick_replies"]
            else:
                logger.warning(
                    "Automatic trimmed retry did not recover the fabricated write: "
                    "conversation_id=%s attempted=%s",
                    conversation_id,
                    recovery is not None,
                )
                reply_text = FABRICATED_WRITE_REPLACEMENT
                quick_replies = None

        # Only the final reply text is persisted - intermediate tool-use/
        # tool-result blocks are transient plumbing for this one exchange,
        # not part of the durable conversation (chat_messages.role is
        # user/assistant only). quick_replies is likewise not persisted -
        # it's a live-turn UI hint, reconstructed fresh each time, not
        # history.
        db.session.add(
            ChatMessage(conversation_id=conversation.id, role=ChatMessageRole.assistant, content=reply_text)
        )
        conversation.updated_at = datetime.now(timezone.utc)
        db.session.commit()

        yield _format_sse(
            {
                "type": "done",
                "conversation_id": conversation_id,
                "reply": reply_text,
                "quick_replies": quick_replies,
                "changed_resources": sorted(changed_resources),
            }
        )

    return Response(stream_with_context(generate()), mimetype="text/event-stream")


@chatbot_bp.route("/conversations", methods=["GET"])
@token_required
def list_conversations():
    conversations = (
        ChatConversation.query.filter_by(user_id=g.current_user["id"])
        .order_by(ChatConversation.updated_at.desc(), ChatConversation.id.desc())
        .all()
    )
    return jsonify([_serialize_conversation_summary(c) for c in conversations])


@chatbot_bp.route("/conversations/<int:conversation_id>", methods=["GET"])
@token_required
def get_conversation(conversation_id):
    conversation = ChatConversation.query.get(conversation_id)
    if not conversation:
        return jsonify({"error": f"Conversation {conversation_id} not found"}), 404
    if conversation.user_id != g.current_user["id"]:
        return jsonify({"error": "You don't have access to this conversation"}), 403
    return jsonify(_serialize_conversation_detail(conversation))


@chatbot_bp.route("/admin/conversations", methods=["GET"])
@roles_required("business_owner")
def admin_list_conversations():
    conversations = ChatConversation.query.order_by(
        ChatConversation.updated_at.desc(), ChatConversation.id.desc()
    ).all()
    results = []
    for c in conversations:
        entry = _serialize_conversation_summary(c)
        entry["user_id"] = c.user_id
        entry["user_name"] = c.user.name if c.user else None
        results.append(entry)
    return jsonify(results)


@chatbot_bp.route("/admin/conversations/<int:conversation_id>", methods=["GET"])
@roles_required("business_owner")
def admin_get_conversation(conversation_id):
    conversation = ChatConversation.query.get(conversation_id)
    if not conversation:
        return jsonify({"error": f"Conversation {conversation_id} not found"}), 404
    data = _serialize_conversation_detail(conversation)
    data["user_id"] = conversation.user_id
    data["user_name"] = conversation.user.name if conversation.user else None
    return jsonify(data)
