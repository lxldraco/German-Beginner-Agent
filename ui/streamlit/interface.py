"""Versioned boundary between the Streamlit component and a future backend."""

from typing import Any

EVENTS = {
    "check_answer",
    "skip_question",
    "next_question",
    "toggle_bookmark",
    "toggle_hint",
    "change_user",
    "confirm_settings",
    "reset_settings",
    "next_day",
}


def parse_event(value: Any) -> dict[str, Any] | None:
    """Accept an event envelope and keep its JSON payload intact."""
    if not isinstance(value, dict) or value.get("schemaVersion") != 1:
        return None
    name = value.get("name")
    payload = value.get("payload")
    if not isinstance(name, str) or name not in EVENTS or not isinstance(payload, dict):
        return None
    return {"schemaVersion": 1, "name": name, "payload": payload}
