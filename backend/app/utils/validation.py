def validate_field_lengths(data, limits):
    """Return an error message for the first present string field in `data`
    that exceeds its column's max length, or None if all are within bounds.

    `limits` is {field_name: max_length}. Only checks fields that are
    actually present and are strings - missing/None/non-string values are
    left to whatever other validation already handles them. This exists so
    an over-length value gets a clean 400 here instead of reaching the
    database and blowing up as an unhandled 500 (MySQL `Data too long for
    column` under FLASK_DEBUG=1 returns the raw Werkzeug debugger page).
    """
    for field, max_length in limits.items():
        if field not in data:
            continue
        value = data[field]
        if not isinstance(value, str):
            continue
        if len(value) > max_length:
            return f"{field} must be {max_length} characters or fewer (got {len(value)})"
    return None


def validate_required_not_blanked(data, required_fields, partial):
    """Required fields must never be set to an empty value, whether this is
    a full create (where they're also required to be *present*) or a
    partial update (where presence is optional but a present-and-blank
    value would otherwise sail through unnoticed - the bug this closes:
    partial-update validators only ever checked *presence* for required
    fields, so `PUT` with `{"name": ""}` silently blanked a required
    column). Returns an error message, or None.
    """
    if not partial:
        missing = [f for f in required_fields if data.get(f) in (None, "")]
        if missing:
            return f"Missing required field(s): {', '.join(missing)}"
        return None

    blanked = [f for f in required_fields if f in data and data[f] in (None, "")]
    if blanked:
        return f"These field(s) cannot be blank: {', '.join(blanked)}"
    return None
