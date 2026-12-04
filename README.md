# German Beginner Agent

A German practice app for beginners. The demo implements vocabulary practice and adapts the layout for narrower screens.

[Open the Streamlit demo](https://german-beginner-agent.streamlit.app/)

| Path | Purpose |
| --- | --- |
| `ui/streamlit/app.py` | Streamlit entry point |
| `ui/streamlit/frontend/` | Practice screen, Framework7 styles and exported SVGs |
| `ui/streamlit/theme.json` | UI color palette |
| `ui/streamlit/demo.json` | Sample questions, profiles and progress |
| `ui/streamlit/interface.py` | Versioned UI event boundary |
| `backend/` | Reserved for Agent Core integration |

Run locally from the repository root with Python 3.10 or later.

```bash
python -m pip install -r ui/streamlit/requirements.txt
python -m streamlit run ui/streamlit/app.py
```

The demo uses sample data. Answers, bookmarks and Developer Handler settings work in the current browser session. Dialog, Grammar, Notebook, Dashboard and Profile are placeholders. Confirm saves the draft settings for the next demo day. Reset restores the last confirmed settings.

The UI uses selected MIT-licensed Framework7 9.4.0 styles for buttons, segmented controls, cards and progress bars. The license is in `ui/streamlit/frontend/vendor/LICENSE`. The SVGs come from the original Figma artwork.
