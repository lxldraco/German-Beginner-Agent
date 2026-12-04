"""Streamlit entry point for the vocabulary UI demo."""

import base64
import json
from pathlib import Path

import streamlit as st

from interface import parse_event

ROOT = Path(__file__).parent
FRONTEND = ROOT / "frontend"
KEY = "german_practice"

st.set_page_config(page_title="German Beginner Agent", layout="wide")

theme = json.loads((ROOT / "theme.json").read_text(encoding="utf-8"))
demo = json.loads((ROOT / "demo.json").read_text(encoding="utf-8"))
icons = {
    file.stem: "data:image/svg+xml;base64," + base64.b64encode(file.read_bytes()).decode()
    for file in sorted((FRONTEND / "assets").glob("*.svg"))
}

st.html("""
<style>
[data-testid="stHeader"], [data-testid="stToolbar"] { display: none; }
[data-testid="stMainBlockContainer"] { max-width: none; padding: 0; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] { gap: 0; }
</style>
""")

practice = st.components.v2.component(
    KEY,
    html=(FRONTEND / "index.html").read_text(encoding="utf-8"),
    css="\n".join(
        path.read_text(encoding="utf-8")
        for path in (FRONTEND / "vendor" / "framework7.css", FRONTEND / "app.css")
    ),
    js=(FRONTEND / "app.js").read_text(encoding="utf-8"),
)


def receive_event() -> None:
    event = parse_event(st.session_state[KEY].get("event"))
    if event is not None:
        st.session_state["practice_last_event"] = event


practice(
    key=KEY,
    data={"schemaVersion": 1, "theme": theme, "practice": demo, "icons": icons},
    on_event_change=receive_event,
)
