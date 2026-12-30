"""Streamlit entry point for the three-module practice demo."""

import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from interface import SCHEMA_VERSION, parse_event

ROOT = Path(__file__).parent
REPO_ROOT = ROOT.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

FRONTEND = ROOT / "frontend"
KEY = "german_practice"
SESSION = "practice_session"

st.set_page_config(page_title="German Beginner Agent v0.4.1", layout="wide")

theme = json.loads((ROOT / "theme.json").read_text(encoding="utf-8"))
if SESSION not in st.session_state:
    from backend.live_model import LiveModel
    from backend.practice_session import PracticeSession

    # The demo key in Streamlit Secrets is available through January 31 (Berlin).
    # Environment-only keys for local development have their own lifecycle.
    try:
        demo_key = st.secrets.get("OPENAI_API_KEY")
    except StreamlitSecretNotFoundError:
        demo_key = None
    cutoff = datetime(2027, 1, 31, 23, tzinfo=timezone.utc).timestamp()
    model = LiveModel(api_key=demo_key, expires_at=cutoff if demo_key is not None else None)
    st.session_state[SESSION] = PracticeSession(os.getenv("GBA_TEST_SETTINGS"), model=model)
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
