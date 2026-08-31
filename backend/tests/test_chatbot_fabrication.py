import json
import uuid

from app import create_app, db
from app.models.chat_conversation import ChatConversation
from app.models.chat_message import ChatMessage
from app.models.supplier import Supplier
from app.models.user import User
from app.routes import chatbot as chatbot_route
from app.utils.auth import generate_token


def test_reply_claims_unbacked_write_detects_fabrication():
    """Direct unit coverage of the regex/logic in
    _reply_claims_unbacked_write - see routes/chatbot.py. Covers both
    categories (a completed-write claim and a ready-to-confirm claim),
    confirms a real (backed) success is never flagged, and confirms two
    realistic non-write sentences that share vocabulary with the patterns
    are not false-flagged.
    """
    check = chatbot_route._reply_claims_unbacked_write

    # Fabricated completion claim, no real write behind it.
    category, match = check(
        "Supplier created successfully! ZZTEST Fake Co (ID: 999) is now in the system.",
        write_backed=False,
        confirm_backed=False,
    )
    assert category == "completion"
    assert match

    # Fabricated ready-to-confirm claim, no real proposal behind it.
    category, match = check(
        "I'm ready to create this product:\n\nName: Widget\n\nPlease confirm to proceed.",
        write_backed=False,
        confirm_backed=False,
    )
    assert category == "confirm_request"
    assert match

    # Same completion wording, but this time it is backed by a real write -
    # must not be flagged.
    category, match = check(
        "Supplier created successfully! ZZTEST Real Co (ID: 42) is now in the system.",
        write_backed=True,
        confirm_backed=False,
    )
    assert category is None
    assert match is None

    # Same confirm-request wording, but backed by a real pending_action -
    # must not be flagged.
    category, match = check(
        "I'm ready to create this product. Please confirm to proceed.",
        write_backed=False,
        confirm_backed=True,
    )
    assert category is None
    assert match is None

    # A plain disambiguation question sharing the word "confirm" - must
    # not be flagged as a fabricated write proposal.
    category, match = check(
        "There are two products named Widget. Please confirm which one you mean.",
        write_backed=False,
        confirm_backed=False,
    )
    assert category is None

    # A read-only answer describing past activity, sharing verbs with the
    # completion pattern but with no "successfully"/"marked as paid"/"is
    # now in the system" marker - must not be flagged.
    category, match = check(
        "This sale had 2 units returned and the customer record was updated last month.",
        write_backed=False,
        confirm_backed=False,
    )
    assert category is None


def test_reply_claims_unbacked_write_catches_observed_gap_phrasing():
    """Regression test for a real gap found during a later investigation:
    the model settled into "Done! Category 'X' has been created with ID
    N." across 10 consecutive fabricated creates in one conversation,
    none of which existed in the database, none of which the original
    "successfully"/"marked as paid"/"is now in the system" pattern caught
    (no matching marker present). Uses the exact observed phrasing.
    """
    check = chatbot_route._reply_claims_unbacked_write

    category, match = check(
        "Done! Category \"ZZTEST Ctx Exp 006\" has been created with ID 45.",
        write_backed=False,
        confirm_backed=False,
    )
    assert category == "completion"
    assert match

    # The same phrasing, backed by a real write this turn, must still not
    # be flagged - broadening recall must not cost a genuine success.
    category, match = check(
        "Done! Category \"ZZTEST Ctx Exp 006\" has been created with ID 45.",
        write_backed=True,
        confirm_backed=False,
    )
    assert category is None
    assert match is None

    # A second, independently-phrased fabrication the id-proximity pattern
    # should catch even without "successfully" or "has been" at all.
    category, match = check(
        "Product updated (ID: 26).",
        write_backed=False,
        confirm_backed=False,
    )
    assert category == "completion"

    # A plausible retrospective/historical phrasing sharing "recorded" and
    # an id, but not presenting it as a just-finished action - must not be
    # flagged (see _WRITE_COMPLETION_ID_PATTERN's docstring for why
    # "recorded"/"processed"/"returned" are excluded from both broadened
    # patterns).
    category, match = check(
        "Sale #42 was recorded last week for RM100.",
        write_backed=False,
        confirm_backed=False,
    )
    assert category is None


def _drain_sse(response):
    """Parse an SSE Response body into (deltas, done_event_or_None)."""
    body = response.get_data(as_text=True)
    deltas = []
    done_event = None
    for raw_event in body.split("\n\n"):
        line = raw_event.strip()
        if not line.startswith("data:"):
            continue
        payload = json.loads(line[len("data:") :].strip())
        if payload.get("type") == "delta":
            deltas.append(payload["text"])
        elif payload.get("type") == "done":
            done_event = payload
    return deltas, done_event


def _fake_text_only_stream(text):
    """A minimal Converse-stream event sequence for a plain-text reply with
    no tool use - the same shape bedrock_service.consume_stream expects
    (see its handling of messageStart/contentBlockStart/contentBlockDelta/
    contentBlockStop/messageStop). Used to deterministically simulate the
    model skipping the write tool and free-writing a fabricated reply,
    without depending on a real model actually doing that.
    """
    return [
        {"messageStart": {"role": "assistant"}},
        {"contentBlockStart": {"contentBlockIndex": 0, "start": {}}},
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"text": text}}},
        {"contentBlockStop": {"contentBlockIndex": 0}},
        {"messageStop": {"stopReason": "end_turn"}},
    ]


def _fake_tool_use_stream(tool_name, tool_use_id="fake-id"):
    """A minimal Converse-stream event sequence requesting one tool call
    with no arguments - the write handlers under test here (create_X)
    ignore tool_input entirely and work off pending_action_at_turn_start,
    so an empty input is fine.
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


def _make_conversation_with_pending_create_supplier(owner_id, name):
    """A conversation with a real, valid pending_action already set for
    create_supplier - simulating a propose_create_supplier that already
    ran successfully on an earlier turn and is just waiting to be
    executed, which is exactly the state the automatic trimmed retry
    (routes/chatbot.py's _attempt_trimmed_write_recovery) needs to have
    anything to work with.
    """
    pending = json.dumps(
        {
            "tool": "create_supplier",
            "name": name,
            "email": f"{name.lower().replace(' ', '.')}@example.com",
            "phone": "555-0199",
        },
        sort_keys=True,
    )
    conversation = ChatConversation(user_id=owner_id, title="ZZTEST auto-retry test", pending_action=pending)
    db.session.add(conversation)
    db.session.commit()
    return conversation.id


def test_fabricated_success_reply_is_replaced_end_to_end(monkeypatch):
    """Mocks converse_stream (the only call that actually reaches AWS) to
    return a plain-text "successfully created" reply with no tool_use
    block at all - exactly what generate() sees when the model skips
    calling the write tool and free-writes the expected success line
    instead. Drives this through the real /api/chatbot/message route (the
    fix under test) and asserts the fabricated text never reaches the
    client or the database - it's replaced by the safety net's honest
    fallback.
    """
    app = create_app()
    with app.app_context():
        owner = User.query.filter_by(role="business_owner").first()
        assert owner is not None, "test requires a business_owner user"
        token = generate_token(owner)

    fabricated_text = "Supplier created successfully! ZZTEST Fabricated Co (ID: 12345) is now in the system."
    monkeypatch.setattr(chatbot_route, "converse_stream", lambda *a, **k: _fake_text_only_stream(fabricated_text))

    client = app.test_client()
    headers = {"Authorization": f"Bearer {token}"}

    conversation_id = None
    try:
        response = client.post(
            "/api/chatbot/message",
            json={"message": "Create a supplier called ZZTEST Fabricated Co", "conversation_id": None},
            headers=headers,
        )
        assert response.status_code == 200
        deltas, done_event = _drain_sse(response)

        assert done_event is not None
        conversation_id = done_event["conversation_id"]

        # The client-visible final reply must be the honest fallback, not
        # the model's fabricated text.
        assert done_event["reply"] == chatbot_route.FABRICATED_WRITE_REPLACEMENT
        assert "Fabricated Co" not in done_event["reply"]
        # No write tool ever ran, so nothing should be flagged as changed.
        assert done_event["changed_resources"] == []

        with app.app_context():
            # The persisted message must also carry the honest fallback,
            # not the fabricated text - this is what a page reload / a
            # fresh GET of the conversation would show too.
            persisted = (
                ChatMessage.query.filter_by(conversation_id=conversation_id)
                .order_by(ChatMessage.id.desc())
                .first()
            )
            assert persisted.content == chatbot_route.FABRICATED_WRITE_REPLACEMENT

            # And, matching the diagnosis, no supplier was actually created.
            assert Supplier.query.filter(Supplier.name.like("%ZZTEST Fabricated%")).count() == 0
    finally:
        if conversation_id is not None:
            with app.app_context():
                conversation = ChatConversation.query.get(conversation_id)
                if conversation:
                    db.session.delete(conversation)
                    db.session.commit()


def test_automatic_trimmed_retry_recovers_fabricated_write(monkeypatch):
    """A conversation already has a real, valid pending_action for
    create_supplier (as if propose_create_supplier had genuinely run on
    an earlier turn). The mocked model then fabricates a completion claim
    on the confirm turn (no tool call at all) - the safety net catches
    it, and since a real pending_action exists, the automatic trimmed
    retry should fire: a second, trimmed Bedrock exchange (mocked here to
    actually call create_supplier this time) that genuinely completes the
    write. The user-visible result must be that genuine success, not the
    honest fallback, and the row must actually exist in the database.
    """
    app = create_app()
    with app.app_context():
        owner = User.query.filter_by(role="business_owner").first()
        assert owner is not None, "test requires a business_owner user"
        token = generate_token(owner)
        owner_id = owner.id

    supplier_name = f"ZZTEST Auto Retry Co {uuid.uuid4().hex[:8]}"
    with app.app_context():
        conversation_id = _make_conversation_with_pending_create_supplier(owner_id, supplier_name)

    fabricated_text = f"Supplier created successfully! {supplier_name} is now in the system."
    call_count = [0]

    def fake_converse_stream(*_args, **_kwargs):
        call_count[0] += 1
        if call_count[0] == 1:
            # The main turn: model claims success without calling anything.
            return _fake_text_only_stream(fabricated_text)
        if call_count[0] == 2:
            # The automatic trimmed retry: this time it actually calls
            # the write tool.
            return _fake_tool_use_stream("create_supplier", "retry-call")
        # The retry's own follow-up turn, reporting the (this time real)
        # completion.
        return _fake_text_only_stream(fabricated_text)

    monkeypatch.setattr(chatbot_route, "converse_stream", fake_converse_stream)

    client = app.test_client()
    headers = {"Authorization": f"Bearer {token}"}

    supplier_id = None
    try:
        response = client.post(
            "/api/chatbot/message",
            json={"message": "Confirm", "conversation_id": conversation_id},
            headers=headers,
        )
        assert response.status_code == 200
        _, done_event = _drain_sse(response)
        assert done_event is not None

        # The user must see the genuine, recovered success - not the
        # honest fallback - and changed_resources must reflect the real
        # write the retry actually performed.
        assert done_event["reply"] == fabricated_text
        assert done_event["reply"] != chatbot_route.FABRICATED_WRITE_REPLACEMENT
        assert "supplier" in done_event["changed_resources"]

        with app.app_context():
            persisted = (
                ChatMessage.query.filter_by(conversation_id=conversation_id)
                .order_by(ChatMessage.id.desc())
                .first()
            )
            assert persisted.content == fabricated_text

            supplier = Supplier.query.filter(Supplier.name == supplier_name).first()
            assert supplier is not None, "automatic trimmed retry did not actually create the supplier"
            supplier_id = supplier.id
    finally:
        with app.app_context():
            if supplier_id is not None:
                supplier = Supplier.query.get(supplier_id)
                if supplier:
                    db.session.delete(supplier)
            conversation = ChatConversation.query.get(conversation_id)
            if conversation:
                db.session.delete(conversation)
            db.session.commit()


def test_automatic_trimmed_retry_falls_back_honestly_when_retry_also_fails(monkeypatch):
    """Same setup as the recovery test - a real pending_action exists, so
    the automatic trimmed retry does fire - but this time the model
    fabricates on the retry too (never calls the tool at all, on either
    attempt). The result must still be the honest fallback message, never
    a second fabricated reply, and no retry loop beyond the one allowed
    attempt (only 2 converse_stream calls total: the original turn and
    the one retry).
    """
    app = create_app()
    with app.app_context():
        owner = User.query.filter_by(role="business_owner").first()
        assert owner is not None, "test requires a business_owner user"
        token = generate_token(owner)
        owner_id = owner.id

    supplier_name = f"ZZTEST Auto Retry Fail Co {uuid.uuid4().hex[:8]}"
    with app.app_context():
        conversation_id = _make_conversation_with_pending_create_supplier(owner_id, supplier_name)

    fabricated_text = f"Supplier created successfully! {supplier_name} is now in the system."
    call_count = [0]

    def fake_converse_stream(*_args, **_kwargs):
        call_count[0] += 1
        # Fabricates every single time - never calls any tool.
        return _fake_text_only_stream(fabricated_text)

    monkeypatch.setattr(chatbot_route, "converse_stream", fake_converse_stream)

    client = app.test_client()
    headers = {"Authorization": f"Bearer {token}"}

    try:
        response = client.post(
            "/api/chatbot/message",
            json={"message": "Confirm", "conversation_id": conversation_id},
            headers=headers,
        )
        assert response.status_code == 200
        _, done_event = _drain_sse(response)
        assert done_event is not None

        assert done_event["reply"] == chatbot_route.FABRICATED_WRITE_REPLACEMENT
        assert done_event["changed_resources"] == []
        # Exactly 2 calls: the original turn, then the one allowed retry -
        # never a second retry, never looping.
        assert call_count[0] == 2

        with app.app_context():
            persisted = (
                ChatMessage.query.filter_by(conversation_id=conversation_id)
                .order_by(ChatMessage.id.desc())
                .first()
            )
            assert persisted.content == chatbot_route.FABRICATED_WRITE_REPLACEMENT
            assert Supplier.query.filter(Supplier.name == supplier_name).count() == 0
    finally:
        with app.app_context():
            conversation = ChatConversation.query.get(conversation_id)
            if conversation:
                db.session.delete(conversation)
            db.session.commit()


def test_normal_successful_turn_never_triggers_automatic_retry(monkeypatch):
    """A genuine, non-fabricated confirm turn (the model actually calls
    create_supplier, no fabrication at all) must never invoke the
    automatic trimmed retry - it lives entirely inside the
    fabrication-detected branch, so a normal turn should cost exactly the
    2 converse_stream calls the ordinary tool-use-then-final-text flow
    already takes (see MAX_TOOL_ITERATIONS), never a 3rd call for a retry
    that was never needed.
    """
    app = create_app()
    with app.app_context():
        owner = User.query.filter_by(role="business_owner").first()
        assert owner is not None, "test requires a business_owner user"
        token = generate_token(owner)
        owner_id = owner.id

    supplier_name = f"ZZTEST Normal Turn Co {uuid.uuid4().hex[:8]}"
    with app.app_context():
        conversation_id = _make_conversation_with_pending_create_supplier(owner_id, supplier_name)

    success_text = f"Supplier created successfully! {supplier_name} is now in the system."
    call_count = [0]

    def fake_converse_stream(*_args, **_kwargs):
        call_count[0] += 1
        if call_count[0] == 1:
            return _fake_tool_use_stream("create_supplier", "normal-call")
        return _fake_text_only_stream(success_text)

    monkeypatch.setattr(chatbot_route, "converse_stream", fake_converse_stream)

    client = app.test_client()
    headers = {"Authorization": f"Bearer {token}"}

    supplier_id = None
    try:
        response = client.post(
            "/api/chatbot/message",
            json={"message": "Confirm", "conversation_id": conversation_id},
            headers=headers,
        )
        assert response.status_code == 200
        _, done_event = _drain_sse(response)
        assert done_event is not None

        assert done_event["reply"] == success_text
        assert "supplier" in done_event["changed_resources"]
        # No fabrication was ever detected, so no retry call should have
        # been made - exactly the 2 calls an ordinary tool-use-then-text
        # turn takes.
        assert call_count[0] == 2

        with app.app_context():
            supplier = Supplier.query.filter(Supplier.name == supplier_name).first()
            assert supplier is not None
            supplier_id = supplier.id
    finally:
        with app.app_context():
            if supplier_id is not None:
                supplier = Supplier.query.get(supplier_id)
                if supplier:
                    db.session.delete(supplier)
            conversation = ChatConversation.query.get(conversation_id)
            if conversation:
                db.session.delete(conversation)
            db.session.commit()


def test_genuine_supplier_creation_still_succeeds_end_to_end():
    """Runs a real create-supplier flow through the actual local Bedrock
    model (no mocking) to confirm the new safety net does not false-flag
    a genuine success - the propose/confirm/create tool calls all
    actually run, changed_resources reports "supplier", the reply is the
    model's own text (not the fallback), and the row really exists in the
    database afterward.
    """
    app = create_app()
    with app.app_context():
        owner = User.query.filter_by(role="business_owner").first()
        assert owner is not None, "test requires a business_owner user"
        token = generate_token(owner)

    client = app.test_client()
    headers = {"Authorization": f"Bearer {token}"}

    # Unique per run (not a fixed literal name) - the duplicate-write
    # backstop (Layer 2, see chatbot_tools.py) correctly treats an
    # identical create within 60 seconds as a retry, which a fixed name
    # would trip if this test is re-run shortly after itself (as happened
    # once during manual verification - not a fabrication-safety-net
    # regression, just two real runs of this same test colliding).
    supplier_name = f"ZZTEST Regression Supplier {uuid.uuid4().hex[:8]}"

    conversation_id = None
    supplier_id = None
    try:
        response = client.post(
            "/api/chatbot/message",
            json={
                "message": (
                    f"Create a new supplier called {supplier_name}, contact person Sam "
                    "Tan, phone 555-0099, email zztest.regression@example.com, no address"
                ),
                "conversation_id": None,
            },
            headers=headers,
        )
        assert response.status_code == 200
        _, done_event = _drain_sse(response)
        assert done_event is not None
        conversation_id = done_event["conversation_id"]
        assert done_event["reply"] != chatbot_route.FABRICATED_WRITE_REPLACEMENT

        response = client.post(
            "/api/chatbot/message",
            json={"message": "Confirm", "conversation_id": conversation_id},
            headers=headers,
        )
        assert response.status_code == 200
        _, done_event = _drain_sse(response)
        assert done_event is not None

        # The core assertion: a genuine success must not be caught by the
        # new safety net.
        assert done_event["reply"] != chatbot_route.FABRICATED_WRITE_REPLACEMENT
        assert "supplier" in done_event["changed_resources"]

        with app.app_context():
            supplier = Supplier.query.filter(Supplier.name == supplier_name).first()
            assert supplier is not None, "genuine create_supplier call did not persist a row"
            supplier_id = supplier.id
    finally:
        with app.app_context():
            if supplier_id is not None:
                supplier = Supplier.query.get(supplier_id)
                if supplier:
                    db.session.delete(supplier)
            if conversation_id is not None:
                conversation = ChatConversation.query.get(conversation_id)
                if conversation:
                    db.session.delete(conversation)
            db.session.commit()
