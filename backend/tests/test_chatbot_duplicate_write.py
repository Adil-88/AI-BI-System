import json
import uuid

from app import create_app, db
from app.models.activity_log import ActivityLog
from app.models.chat_conversation import ChatConversation
from app.models.supplier import Supplier
from app.models.user import User
from app.routes import chatbot as chatbot_route
from app.services import chatbot_tools
from app.utils.auth import generate_token


def _unique_supplier_name(label):
    """A fresh, collision-free ZZTEST supplier name for one test. Layer 2
    is deliberately scoped to the same user (not the same conversation -
    see _recent_duplicate_create's docstring), so two different tests
    creating a supplier with the exact same name back to back, as this
    same business_owner test user, within the same pytest run would
    otherwise trip each other's dedup window - a test-isolation problem,
    not a product bug. A unique suffix per test keeps every test's data
    independent of run order and timing, the same way real distinct
    supplier names would never collide in production.
    """
    return f"ZZTEST Dup Repro {label} {uuid.uuid4().hex[:8]}"


def _pending_supplier_blob(name):
    return json.dumps(
        {"tool": "create_supplier", "name": name, "email": f"{name.lower().replace(' ', '.')}@example.com", "phone": "555-0099"},
        sort_keys=True,
    )


def _fake_tool_use_stream(tool_name, tool_use_id="fake-id"):
    """A minimal Converse-stream event sequence requesting one tool call
    with no arguments - see the earlier fabrication-bug test file for the
    same pattern. _create_supplier ignores tool_input entirely (it works
    off pending_action_at_turn_start), so an empty input is fine.
    """
    return [
        {"messageStart": {"role": "assistant"}},
        {
            "contentBlockStart": {
                "contentBlockIndex": 0,
                "start": {"toolUse": {"toolUseId": tool_use_id, "name": tool_name}},
            }
        },
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"toolUse": {"input": "{}"}}}},
        {"contentBlockStop": {"contentBlockIndex": 0}},
        {"messageStop": {"stopReason": "tool_use"}},
    ]


def _fake_text_only_stream(text):
    """A plain-text, non-tool-use final reply - lets a turn end normally
    (stop_reason != "tool_use") after an earlier iteration already made
    its tool call, instead of exhausting MAX_TOOL_ITERATIONS.
    """
    return [
        {"messageStart": {"role": "assistant"}},
        {"contentBlockStart": {"contentBlockIndex": 0, "start": {}}},
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"text": text}}},
        {"contentBlockStop": {"contentBlockIndex": 0}},
        {"messageStop": {"stopReason": "end_turn"}},
    ]


def _fake_single_create_supplier_then_done(tool_use_id):
    """A converse_stream replacement for one whole turn: the first
    iteration requests create_supplier, every iteration after that
    produces a plain "Done." reply so the turn completes normally with a
    "done" SSE event instead of exhausting MAX_TOOL_ITERATIONS. Each call
    to this function returns a fresh closure with its own counter, so a
    new turn (a new client.post()) always starts back at iteration 1.
    """
    call_counter = [0]

    def fake(*_args, **_kwargs):
        call_counter[0] += 1
        if call_counter[0] == 1:
            return _fake_tool_use_stream("create_supplier", tool_use_id)
        return _fake_text_only_stream("Done.")

    return fake


def _fake_repeated_create_supplier_stream(call_counter):
    """Returns a converse_stream replacement that, on every call, requests
    create_supplier again - simulating the model calling the same write
    tool on every iteration of one turn's tool loop (up to
    MAX_TOOL_ITERATIONS), which is exactly the pattern the diagnosis
    reproduced as the same-turn duplicate-write bug.
    """

    def fake(*_args, **_kwargs):
        call_counter[0] += 1
        return _fake_tool_use_stream("create_supplier", tool_use_id=f"fake-id-{call_counter[0]}")

    return fake


def _drain_sse(response):
    body = response.get_data(as_text=True)
    events = []
    for raw_event in body.split("\n\n"):
        line = raw_event.strip()
        if not line.startswith("data:"):
            continue
        events.append(json.loads(line[len("data:") :].strip()))
    return events


def _setup(app):
    with app.app_context():
        owner = User.query.filter_by(role="business_owner").first()
        assert owner is not None, "test requires a business_owner user"
        token = generate_token(owner)
        return owner.id, token


def _make_conversation_with_pending(app, owner_id, name):
    with app.app_context():
        conversation = ChatConversation(
            user_id=owner_id, title="ZZTEST duplicate-write fix verification", pending_action=_pending_supplier_blob(name)
        )
        db.session.add(conversation)
        db.session.commit()
        return conversation.id


def _cleanup(app, conversation_ids, supplier_names):
    with app.app_context():
        for cid in conversation_ids:
            conv = ChatConversation.query.get(cid)
            if conv:
                db.session.delete(conv)
        for name in supplier_names:
            for supplier in Supplier.query.filter(Supplier.name == name).all():
                db.session.delete(supplier)
        db.session.commit()


def test_same_turn_duplicate_is_blocked_layer1():
    """Reproduces the exact diagnosis scenario: one turn where the model
    calls create_supplier repeatedly across the tool-iteration loop.
    Before the fix this created one row per call (4 in the original
    diagnosis repro); after the fix, only the first call should succeed -
    every later call this same turn must be rejected by
    _pending_action_still_live without creating another row.
    """
    app = create_app()
    owner_id, token = _setup(app)
    supplier_name = _unique_supplier_name("Layer1")
    conversation_id = _make_conversation_with_pending(app, owner_id, supplier_name)

    call_counter = [0]
    original_converse_stream = chatbot_route.converse_stream
    chatbot_route.converse_stream = _fake_repeated_create_supplier_stream(call_counter)

    try:
        client = app.test_client()
        headers = {"Authorization": f"Bearer {token}"}
        response = client.post(
            "/api/chatbot/message",
            json={"message": "Confirm", "conversation_id": conversation_id},
            headers=headers,
        )
        assert response.status_code == 200
        events = _drain_sse(response)

        # The loop still exhausts MAX_TOOL_ITERATIONS (every iteration
        # requests a tool) and still reports the same "couldn't finish"
        # error as before the fix - that behavior is unrelated to this fix
        # and intentionally untouched. What matters here is how many real
        # rows got created along the way.
        error_events = [e for e in events if e.get("type") == "error"]
        assert len(error_events) == 1
        assert "couldn't finish processing" in error_events[0]["error"]

        with app.app_context():
            rows = Supplier.query.filter(Supplier.name == supplier_name).all()
            assert len(rows) == 1, f"expected exactly 1 supplier row, found {len(rows)}: {[r.id for r in rows]}"
            assert call_counter[0] == 4, f"expected all 4 iterations to be exhausted, got {call_counter[0]}"
    finally:
        chatbot_route.converse_stream = original_converse_stream
        _cleanup(app, [conversation_id], [supplier_name])


def test_cross_turn_retry_is_blocked_layer2():
    """Simulates the reported "try again" scenario: a first propose+confirm
    round trip genuinely creates the supplier (as if the turn had looked
    like it failed to the user, or the model simply has no memory of its
    own prior success - see routes/chatbot.py, a failed/exhausted turn
    never persists a chat_messages row). A second, completely independent
    propose+confirm round trip for the exact same supplier then follows,
    exactly as the model would legitimately do on "try again" with no
    memory of turn 1. Layer 2 (_recent_duplicate_create) must catch the
    second create and leave only one row behind.
    """
    app = create_app()
    owner_id, token = _setup(app)
    supplier_name = _unique_supplier_name("Layer2Retry")

    original_converse_stream = chatbot_route.converse_stream
    client = app.test_client()
    headers = {"Authorization": f"Bearer {token}"}
    conversation_ids = []

    try:
        # --- "Turn 1": genuine propose + confirm - a real create. ---
        conv1 = _make_conversation_with_pending(app, owner_id, supplier_name)
        conversation_ids.append(conv1)
        chatbot_route.converse_stream = _fake_single_create_supplier_then_done("call-1")
        response = client.post(
            "/api/chatbot/message", json={"message": "Confirm", "conversation_id": conv1}, headers=headers
        )
        assert response.status_code == 200
        done = next(e for e in _drain_sse(response) if e.get("type") == "done")
        assert "supplier" in done["changed_resources"]

        with app.app_context():
            assert Supplier.query.filter(Supplier.name == supplier_name).count() == 1

        # --- "Try again": a brand new propose+confirm for the exact same
        # supplier, in a brand new conversation turn, with no knowledge
        # turn 1 already succeeded - exactly what the diagnosis found the
        # model does when a turn fails outright. ---
        conv2 = _make_conversation_with_pending(app, owner_id, supplier_name)
        conversation_ids.append(conv2)
        chatbot_route.converse_stream = _fake_single_create_supplier_then_done("call-2")
        response = client.post(
            "/api/chatbot/message", json={"message": "Confirm", "conversation_id": conv2}, headers=headers
        )
        assert response.status_code == 200
        done = next(e for e in _drain_sse(response) if e.get("type") == "done")

        # The retry must not be reported as a fresh success, and must not
        # have created a second row.
        assert done["changed_resources"] == []
        with app.app_context():
            rows = Supplier.query.filter(Supplier.name == supplier_name).all()
            assert len(rows) == 1, f"expected the retry to be blocked, found {len(rows)} rows: {[r.id for r in rows]}"
    finally:
        chatbot_route.converse_stream = original_converse_stream
        _cleanup(app, conversation_ids, [supplier_name])


def test_two_different_suppliers_same_conversation_both_succeed():
    """Layer 2 must only catch a near-duplicate of the SAME supplier, not
    block a second, genuinely different supplier created moments later in
    the same conversation. Two different names -> two different
    activity_log details strings -> two rows.
    """
    app = create_app()
    owner_id, token = _setup(app)
    supplier_a = _unique_supplier_name("DiffA")
    supplier_b = _unique_supplier_name("DiffB")

    original_converse_stream = chatbot_route.converse_stream
    client = app.test_client()
    headers = {"Authorization": f"Bearer {token}"}
    conversation_ids = []

    try:
        conv1 = _make_conversation_with_pending(app, owner_id, supplier_a)
        conversation_ids.append(conv1)
        chatbot_route.converse_stream = _fake_single_create_supplier_then_done("call-a")
        response = client.post(
            "/api/chatbot/message", json={"message": "Confirm", "conversation_id": conv1}, headers=headers
        )
        done = next(e for e in _drain_sse(response) if e.get("type") == "done")
        assert "supplier" in done["changed_resources"]

        conv2 = _make_conversation_with_pending(app, owner_id, supplier_b)
        conversation_ids.append(conv2)
        chatbot_route.converse_stream = _fake_single_create_supplier_then_done("call-b")
        response = client.post(
            "/api/chatbot/message", json={"message": "Confirm", "conversation_id": conv2}, headers=headers
        )
        done = next(e for e in _drain_sse(response) if e.get("type") == "done")
        assert "supplier" in done["changed_resources"], "a genuinely different supplier must not be blocked"

        with app.app_context():
            assert Supplier.query.filter(Supplier.name == supplier_a).count() == 1
            assert Supplier.query.filter(Supplier.name == supplier_b).count() == 1
    finally:
        chatbot_route.converse_stream = original_converse_stream
        _cleanup(app, conversation_ids, [supplier_a, supplier_b])


def test_same_supplier_name_outside_window_is_not_blocked():
    """A second create of the exact same supplier name, well outside the
    60-second window, must succeed rather than being treated as a
    duplicate retry - this is the "two clearly separate turns minutes
    apart" case the backstop must not falsely catch. Simulated by
    back-dating the first attempt's activity_log entry rather than
    actually sleeping 60+ seconds in the test.
    """
    from datetime import datetime, timedelta

    app = create_app()
    owner_id, token = _setup(app)
    supplier_name = _unique_supplier_name("OutsideWindow")

    original_converse_stream = chatbot_route.converse_stream
    client = app.test_client()
    headers = {"Authorization": f"Bearer {token}"}
    conversation_ids = []

    try:
        conv1 = _make_conversation_with_pending(app, owner_id, supplier_name)
        conversation_ids.append(conv1)
        chatbot_route.converse_stream = _fake_single_create_supplier_then_done("call-old")
        response = client.post(
            "/api/chatbot/message", json={"message": "Confirm", "conversation_id": conv1}, headers=headers
        )
        done = next(e for e in _drain_sse(response) if e.get("type") == "done")
        assert "supplier" in done["changed_resources"]

        # Back-date the activity_log entry Layer 2 would otherwise match,
        # so it falls outside DUPLICATE_CREATE_WINDOW_SECONDS.
        with app.app_context():
            entry = (
                ActivityLog.query.filter_by(user_id=owner_id, action="supplier.created")
                .filter(ActivityLog.details == f"Created supplier '{supplier_name}'")
                .order_by(ActivityLog.id.desc())
                .first()
            )
            assert entry is not None
            entry.timestamp = datetime.utcnow() - timedelta(
                seconds=chatbot_tools.DUPLICATE_CREATE_WINDOW_SECONDS + 30
            )
            db.session.commit()

        conv2 = _make_conversation_with_pending(app, owner_id, supplier_name)
        conversation_ids.append(conv2)
        chatbot_route.converse_stream = _fake_single_create_supplier_then_done("call-new")
        response = client.post(
            "/api/chatbot/message", json={"message": "Confirm", "conversation_id": conv2}, headers=headers
        )
        done = next(e for e in _drain_sse(response) if e.get("type") == "done")
        assert "supplier" in done["changed_resources"], (
            "a same-named supplier created well outside the dedup window must not be blocked"
        )

        with app.app_context():
            rows = Supplier.query.filter(Supplier.name == supplier_name).all()
            assert len(rows) == 2, f"expected 2 legitimate separate rows, found {len(rows)}"
    finally:
        chatbot_route.converse_stream = original_converse_stream
        _cleanup(app, conversation_ids, [supplier_name])
