"""Streamlit entry point for the three-module practice demo."""

import base64
import json
import os
from pathlib import Path
import sys

import streamlit as st

from interface import SCHEMA_VERSION, parse_event

ROOT = Path(__file__).parent
REPO_ROOT = ROOT.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.practice_session import PracticeSession

FRONTEND = ROOT / "frontend"
KEY = "german_practice"
SESSION = "practice_session"

st.set_page_config(page_title="German Beginner Agent", layout="wide")

theme = json.loads((ROOT / "theme.json").read_text(encoding="utf-8"))
if SESSION not in st.session_state:
    demo = json.loads((ROOT / "demo.json").read_text(encoding="utf-8"))
    st.session_state[SESSION] = PracticeSession(demo, os.getenv("GBA_TEST_SETTINGS"))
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
        st.session_state[SESSION].receive(event)


practice(
    key=KEY,
    data={"schemaVersion": SCHEMA_VERSION, "theme": theme,
          "practice": st.session_state[SESSION].view(), "icons": icons},
    on_event_change=receive_event,
)
