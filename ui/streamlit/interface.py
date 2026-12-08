"""Versioned boundary between the Streamlit component and Agent Core."""

from typing import Any

SCHEMA_VERSION = 2
EVENTS = {
    "check_answer",
    "skip_question",
    "next_question",
    "show_hint",
    "retry_dialog",
    "poll_model",
    "analyze_user",
    "change_user",
    "confirm_settings",
    "draft_settings",
    "reset_settings",
    "confirm_reset_settings",
    "cancel_reset_settings",
    "next_day",
}


def parse_event(value: Any) -> dict[str, Any] | None:
    """Accept a versioned event envelope with a positive request ID."""
    if not isinstance(value, dict) or value.get("schemaVersion") != SCHEMA_VERSION:
        return None
    request_id, name, payload = value.get("requestId"), value.get("name"), value.get("payload")
    if (type(request_id) is not int or not 1 <= request_id <= 2**53 - 1
            or not isinstance(name, str) or name not in EVENTS or not isinstance(payload, dict)):
        return None
    return {"requestId": request_id, "name": name, "payload": payload}
