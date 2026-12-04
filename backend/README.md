# Agent Core integration

Streamlit mounts the practice component with a versioned JSON object. Version 1 has `schemaVersion`, `practice`, `theme` and `icons` fields. The current source for the `practice` shape is `ui/streamlit/demo.json`.

Each practice interaction emits an event through the Streamlit component trigger. The Python entry point validates the version, event name and payload shape, then places the most recent event in `st.session_state["practice_last_event"]` for the current session.

```json
{
  "schemaVersion": 1,
  "name": "check_answer",
  "payload": {
    "userId": "alex",
    "day": 2,
    "questionId": "door",
    "module": "vocabulary",
    "answer": "die Tuer"
  }
}
```

`ui/streamlit/interface.py` lists the supported event names. The demo currently evaluates and advances questions in the browser. When connecting Agent Core, call the backend from the Streamlit callback and use its responses to update the practice state. Treat browser events as untrusted input and keep answer keys server-side when switching to real learner data.
