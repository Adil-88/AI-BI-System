import json
import uuid

from app import create_app, db
from app.models.chat_conversation import ChatConversation
from app.models.customer import Customer
from app.models.product import Product
from app.models.supplier import Supplier
from app.models.user import User
from app.routes import chatbot as chatbot_route
from app.utils.auth import generate_token


# --- Fix 1: deterministic quick replies for optional-field questions -------


def test_deterministic_optional_field_quick_replies_unit():
    """Direct unit coverage of _deterministic_optional_field_quick_replies -
    covers a plain field name, a decorated one (parenthetical hint), the
    deliberately-excluded fields (reorder_level, password), a field with
    no decline option at all (name), and the empty/None cases.
    """
    fn = chatbot_route._deterministic_optional_field_quick_replies

    assert fn(["contact_person"]) == ["Skip it", "I'll provide one"]
    assert fn(["address"]) == ["Skip it", "I'll provide one"]
    assert fn(["description"]) == ["Skip it", "I'll provide one"]
    assert fn(["supplier"]) == ["Skip it", "I'll provide one"]
    # Decorated form (see propose_create_purchase_order's own missing.append
    # call in chatbot_tools.py) - matched by the field name prefix, not an
    # exact string match.
    assert fn(["notes (any notes for this order, or say none)"]) == ["Skip it", "I'll provide one"]

    # Deliberately excluded: different question shape (numeric options /
    # generate-vs-set), not a plain skip/provide choice.
    assert fn(["reorder_level"]) is None
    assert fn(["password (ask whether they want to set a specific temporary password themselves)"]) is None

    # A required field with no decline option, and edge cases.
    assert fn(["name"]) is None
    assert fn([]) is None
    assert fn(None) is None

    # Only the first (next-to-ask) entry matters, per the system prompt's
    # "ask one at a time" instruction - a later, unrelated entry must not
    # cause a false match.
    assert fn(["category", "description"]) is None


def _drain_sse(response):
    body = response.get_data(as_text=True)
    events = []
    for raw_event in body.split("\n\n"):
        line = raw_event.strip()
        if not line.startswith("data:"):
            continue
        events.append(json.loads(line[len("data:") :].strip()))
    return events


def _fake_tool_use_stream(tool_name, tool_input, tool_use_id="fake-id"):
    return [
        {"messageStart": {"role": "assistant"}},
        {
            "contentBlockStart": {
                "contentBlockIndex": 0,
                "start": {"toolUse": {"toolUseId": tool_use_id, "name": tool_name}},
            }
        },
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"toolUse": {"input": json.dumps(tool_input)}}}},
        {"contentBlockStop": {"contentBlockIndex": 0}},
        {"messageStop": {"stopReason": "tool_use"}},
    ]


def _fake_text_only_stream(text, stop_reason="end_turn"):
    return [
        {"messageStart": {"role": "assistant"}},
        {"contentBlockStart": {"contentBlockIndex": 0, "start": {}}},
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"text": text}}},
        {"contentBlockStop": {"contentBlockIndex": 0}},
        {"messageStop": {"stopReason": stop_reason}},
    ]


def test_deterministic_quick_replies_used_even_when_model_omits_marker(monkeypatch):
    """End-to-end: propose_create_supplier is called with only a name (no
    contact_person/address/email), so it comes back "incomplete" with
    missing_fields=["contact_person", ...]. The mocked model's own text
    deliberately has NO QUICK_REPLIES marker at all (simulating exactly
    the observed failure mode - the model just not writing it). The fix
    must still produce the "Skip it" / "I'll provide one" pair, since it
    no longer depends on the model's own text for this question shape.
    """
    app = create_app()
    with app.app_context():
        owner = User.query.filter_by(role="business_owner").first()
        assert owner is not None
        token = generate_token(owner)

    call_count = [0]

    def fake_converse_stream(*_args, **_kwargs):
        call_count[0] += 1
        if call_count[0] == 1:
            return _fake_tool_use_stream(
                "propose_create_supplier",
                {"name": "ZZTEST Deterministic QR Co", "email": "zztest.qr@example.com", "phone": "555-0111"},
            )
        # Final text with NO QUICK_REPLIES marker - the omission this fix
        # is meant to no longer depend on.
        return _fake_text_only_stream("Is there a contact person for this supplier?")

    monkeypatch.setattr(chatbot_route, "converse_stream", fake_converse_stream)

    client = app.test_client()
    headers = {"Authorization": f"Bearer {token}"}
    conversation_id = None
    try:
        response = client.post(
            "/api/chatbot/message",
            json={
                "message": "Create a supplier called ZZTEST Deterministic QR Co, email zztest.qr@example.com, phone 555-0111",
                "conversation_id": None,
            },
            headers=headers,
        )
        assert response.status_code == 200
        events = _drain_sse(response)
        done = next(e for e in events if e.get("type") == "done")
        conversation_id = done["conversation_id"]

        assert done["quick_replies"] == ["Skip it", "I'll provide one"]
        assert "QUICK_REPLIES" not in done["reply"]
    finally:
        if conversation_id is not None:
            with app.app_context():
                conversation = ChatConversation.query.get(conversation_id)
                if conversation:
                    db.session.delete(conversation)
                    db.session.commit()


def test_deterministic_quick_replies_do_not_override_confirm_cancel(monkeypatch):
    """A propose call that completes (all fields given, pending_action set)
    must still get the existing deterministic ["Confirm", "Cancel"] pair,
    not the optional-field one - the two are mutually exclusive by
    construction (see chatbot_tools.py: a propose_* tool either sets
    pending_action, or returns status "incomplete" with missing_fields,
    never both), and this confirms the new branch does not interfere.
    """
    app = create_app()
    with app.app_context():
        owner = User.query.filter_by(role="business_owner").first()
        assert owner is not None
        token = generate_token(owner)

    def fake_converse_stream(*_args, **_kwargs):
        return _fake_tool_use_stream(
            "propose_create_supplier",
            {
                "name": "ZZTEST Confirm Cancel Co",
                "email": "zztest.cc@example.com",
                "phone": "555-0112",
                "contact_person_not_specified": True,
                "address_not_specified": True,
            },
        )

    call_state = {"n": 0}
    original = fake_converse_stream

    def sequenced(*args, **kwargs):
        call_state["n"] += 1
        if call_state["n"] == 1:
            return original(*args, **kwargs)
        return _fake_text_only_stream("Ready to create this supplier, please confirm.")

    monkeypatch.setattr(chatbot_route, "converse_stream", sequenced)

    client = app.test_client()
    headers = {"Authorization": f"Bearer {token}"}
    conversation_id = None
    try:
        response = client.post(
            "/api/chatbot/message",
            json={
                "message": (
                    "Create a supplier called ZZTEST Confirm Cancel Co, email zztest.cc@example.com, "
                    "phone 555-0112, no contact person, no address"
                ),
                "conversation_id": None,
            },
            headers=headers,
        )
        assert response.status_code == 200
        done = next(e for e in _drain_sse(response) if e.get("type") == "done")
        conversation_id = done["conversation_id"]
        assert done["quick_replies"] == ["Confirm", "Cancel"]
    finally:
        if conversation_id is not None:
            with app.app_context():
                conversation = ChatConversation.query.get(conversation_id)
                if conversation:
                    db.session.delete(conversation)
                    db.session.commit()


def test_unrelated_question_still_falls_back_to_model_marker(monkeypatch):
    """A turn with no propose_* call at all (an ordinary informational
    question, not one of the covered optional-field flows) must be
    completely unaffected - quick_replies still comes from the model's
    own QUICK_REPLIES marker, exactly as before this fix.
    """
    app = create_app()
    with app.app_context():
        owner = User.query.filter_by(role="business_owner").first()
        assert owner is not None
        token = generate_token(owner)

    def fake_converse_stream(*_args, **_kwargs):
        return _fake_text_only_stream(
            "Would you like a summary of this week or this month?\nQUICK_REPLIES: This week | This month"
        )

    monkeypatch.setattr(chatbot_route, "converse_stream", fake_converse_stream)

    client = app.test_client()
    headers = {"Authorization": f"Bearer {token}"}
    conversation_id = None
    try:
        response = client.post(
            "/api/chatbot/message",
            json={"message": "How's my business doing?", "conversation_id": None},
            headers=headers,
        )
        assert response.status_code == 200
        done = next(e for e in _drain_sse(response) if e.get("type") == "done")
        conversation_id = done["conversation_id"]
        assert done["quick_replies"] == ["This week", "This month"]
        assert "QUICK_REPLIES" not in done["reply"]
    finally:
        if conversation_id is not None:
            with app.app_context():
                conversation = ChatConversation.query.get(conversation_id)
                if conversation:
                    db.session.delete(conversation)
                    db.session.commit()


# --- Fix 2: trailing newline after the QUICK_REPLIES marker ----------------


def _drain_line_buffered(stream):
    gen = chatbot_route._line_buffered_deltas(stream)
    deltas = []
    while True:
        try:
            deltas.append(next(gen))
        except StopIteration as stop:
            output_message, stop_reason, held_tail = stop.value
            return deltas, output_message, stop_reason, held_tail


def test_trailing_newline_after_marker_is_still_held_back_not_leaked():
    """Regression test for the confirmed (if unproven-to-have-fired) gap:
    a QUICK_REPLIES line followed by a trailing newline, then the stream
    ending - before the fix, the newline would have caused the marker
    line to be flushed as a raw visible delta and held_tail would have
    ended up empty, dropping the quick replies and leaking the raw
    marker text. After the fix, the marker line must never appear in the
    yielded deltas, and held_tail must still contain it so
    _extract_quick_replies can parse it normally.
    """
    text = "Would you like to add a description, or skip it?\nQUICK_REPLIES: Skip it | I'll provide one\n"
    stream = _fake_text_only_stream(text)

    deltas, output_message, stop_reason, held_tail = _drain_line_buffered(stream)

    joined_deltas = "".join(deltas)
    assert "QUICK_REPLIES" not in joined_deltas
    assert joined_deltas == "Would you like to add a description, or skip it?\n"

    assert "QUICK_REPLIES" in held_tail
    cleaned, quick_replies = chatbot_route._extract_quick_replies(held_tail)
    assert cleaned == ""
    assert quick_replies == ["Skip it", "I'll provide one"]


def test_marker_without_trailing_newline_still_works_as_before():
    """The original, documented case (no trailing newline after the
    marker, stream ends right after) must keep working exactly as
    before - this fix must not regress the common case.
    """
    text = "Would you like to add a description, or skip it?\nQUICK_REPLIES: Skip it | I'll provide one"
    stream = _fake_text_only_stream(text)

    deltas, output_message, stop_reason, held_tail = _drain_line_buffered(stream)

    joined_deltas = "".join(deltas)
    assert "QUICK_REPLIES" not in joined_deltas
    assert joined_deltas == "Would you like to add a description, or skip it?\n"

    cleaned, quick_replies = chatbot_route._extract_quick_replies(held_tail)
    assert cleaned == ""
    assert quick_replies == ["Skip it", "I'll provide one"]


def test_ordinary_reply_with_no_marker_streams_normally():
    """A reply with internal line breaks and no marker at all must stream
    live as normal - the final line diverges from "QUICK_REPLIES:" on its
    very first character, so it flushes immediately like the rest, same
    as before this fix. held_tail ends up empty since nothing was left
    unresolved.
    """
    text = "Line one.\nLine two.\nLine three, no marker here."
    stream = _fake_text_only_stream(text)

    deltas, output_message, stop_reason, held_tail = _drain_line_buffered(stream)

    joined_deltas = "".join(deltas)
    assert joined_deltas == text
    assert held_tail == ""


# --- Fix 1, live: real Bedrock calls across 3 real create flows ------------
#
# No mocking here - these drive the real model through the real
# propose_create_supplier/customer/product flows, deliberately omitting an
# optional field, to confirm quick reply chips now appear deterministically
# rather than depending on the model remembering its own QUICK_REPLIES
# marker. Local dev DB only; each test cleans up its own conversation and
# any row it manages to create.


def _owner_token():
    owner = User.query.filter_by(role="business_owner").first()
    assert owner is not None, "test requires a business_owner user"
    return owner.id, generate_token(owner)


def _live_send(client, token, message, conversation_id=None):
    response = client.post(
        "/api/chatbot/message",
        json={"message": message, "conversation_id": conversation_id},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    return next(e for e in _drain_sse(response) if e.get("type") == "done")


def test_live_supplier_create_shows_deterministic_quick_replies_for_contact_person():
    app = create_app()
    with app.app_context():
        _, token = _owner_token()

    name = f"ZZTEST Live QR Supplier {uuid.uuid4().hex[:8]}"
    client = app.test_client()
    conversation_id = None
    try:
        done = _live_send(
            client,
            token,
            f"Create a new supplier called {name}, email zztest.liveqr@example.com, phone 555-0121",
        )
        conversation_id = done["conversation_id"]
        # Contact person and address are both optional and not given -
        # the model should be asking about one of them now.
        assert done["quick_replies"] == ["Skip it", "I'll provide one"], (
            f"expected deterministic quick replies, got {done['quick_replies']!r} for reply {done['reply']!r}"
        )
    finally:
        if conversation_id is not None:
            with app.app_context():
                conversation = ChatConversation.query.get(conversation_id)
                if conversation:
                    db.session.delete(conversation)
                db.session.commit()
                supplier = Supplier.query.filter(Supplier.name == name).first()
                if supplier:
                    db.session.delete(supplier)
                    db.session.commit()


def test_live_customer_create_shows_deterministic_quick_replies_for_contact_person():
    app = create_app()
    with app.app_context():
        _, token = _owner_token()

    name = f"ZZTEST Live QR Customer {uuid.uuid4().hex[:8]}"
    client = app.test_client()
    conversation_id = None
    try:
        done = _live_send(
            client,
            token,
            f"Add a new customer called {name}, email zztest.liveqrcust@example.com, phone 555-0122",
        )
        conversation_id = done["conversation_id"]
        assert done["quick_replies"] == ["Skip it", "I'll provide one"], (
            f"expected deterministic quick replies, got {done['quick_replies']!r} for reply {done['reply']!r}"
        )
    finally:
        if conversation_id is not None:
            with app.app_context():
                conversation = ChatConversation.query.get(conversation_id)
                if conversation:
                    db.session.delete(conversation)
                db.session.commit()
                customer = Customer.query.filter(Customer.name == name).first()
                if customer:
                    db.session.delete(customer)
                    db.session.commit()


def test_live_product_create_shows_deterministic_quick_replies_for_description():
    app = create_app()
    with app.app_context():
        _, token = _owner_token()

    name = f"ZZTEST Live QR Product {uuid.uuid4().hex[:8]}"
    client = app.test_client()
    conversation_id = None
    try:
        done = _live_send(
            client,
            token,
            f"Add a new product called {name}, category Office Supplies, selling price 9.99",
        )
        conversation_id = done["conversation_id"]
        # description is the first optional field asked about for a
        # product, per propose_create_product's own missing_fields order.
        assert done["quick_replies"] == ["Skip it", "I'll provide one"], (
            f"expected deterministic quick replies, got {done['quick_replies']!r} for reply {done['reply']!r}"
        )
    finally:
        if conversation_id is not None:
            with app.app_context():
                conversation = ChatConversation.query.get(conversation_id)
                if conversation:
                    db.session.delete(conversation)
                db.session.commit()
                product = Product.query.filter(Product.name == name).first()
                if product:
                    db.session.delete(product)
                    db.session.commit()
