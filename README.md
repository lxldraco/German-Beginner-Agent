# German Beginner Agent

Full app v0.3 connects the existing Streamlit interface to Agent Core for Vocabulary, Dialog and Grammar. Submit an answer, see feedback, and use **Next Day** in the Dev Handler to try a new plan based on the session's practice history.

[Open the full app v0.3 demo](https://german-beginner-agent-v03.streamlit.app/)

The hosted demo runs from `full-app-v0.3`.

| Path | Purpose |
| --- | --- |
| `ui/streamlit/app.py` | Streamlit entry point |
| `ui/streamlit/frontend/` | Practice screen, Framework7 styles and exported SVGs |
| `ui/streamlit/theme.json` | UI color palette |
| `ui/streamlit/demo.json` | Sample learner names and levels |
| `ui/streamlit/interface.py` | Versioned UI event boundary |
| `backend/` | Agent Core, rules, offline question bank and practice session |
| [V0.3_INTEGRATION_DEFAULTS.md](V0.3_INTEGRATION_DEFAULTS.md) | Demo defaults and open product decisions |

Run the integrated demo from the `full-app-v0.3` checkout with Python 3.10 or later.

```bash
python -m pip install -r ui/streamlit/requirements.txt
python -m streamlit run ui/streamlit/app.py
```

The local demo needs no API key. Alex and Sam each have their own progress and settings for the current Streamlit session. **Confirm** saves settings for the next demo day and **Reset** restores the last confirmed settings. Notebook, Dashboard and Profile are placeholders.

Run the integration tests with `python -m unittest backend.test_practice_session`.

The UI uses selected MIT-licensed Framework7 9.4.0 styles for buttons, segmented controls, cards and progress bars. The license is in `ui/streamlit/frontend/vendor/LICENSE`. The SVGs come from the original Figma artwork.

## Planned v0.4 architecture

The diagram shows the target design for the v0.4 demo. The hosted link above opens the v0.3 implementation.

![German Beginner Agent v0.4 demo architecture](docs/german-beginner-agent-v0.4-architecture.svg)
