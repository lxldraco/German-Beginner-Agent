# German Beginner Agent

Full app v0.3 connects the existing Streamlit interface to Agent Core for Vocabulary, Dialog and Grammar. Submit an answer, see feedback, and use **Next Day** in the Dev Handler to try a new plan based on the session's practice history.

[Open the full app v0.3 demo](https://german-beginner-agent-v03.streamlit.app/)

The hosted demo runs from `full-app-v0.3`.

| Path | Purpose |
| --- | --- |
| `ui/streamlit/app.py` | Streamlit entry point |
| `ui/streamlit/frontend/` | Practice screen, Framework7 styles and exported SVGs |
| `ui/streamlit/theme.json` | UI color palette |
| `ui/streamlit/interface.py` | Versioned UI event boundary |
| `backend/` | Agent Core, rules, offline question bank and practice session |
| `v0.4_data/` | Read-only learner profiles, current plans, histories, Curated bank and demo defaults |
| [V0.3_INTEGRATION_DEFAULTS.md](V0.3_INTEGRATION_DEFAULTS.md) | Demo defaults and open product decisions |

Run the local v0.4 development build from the `full-app-v0.4` checkout with Python 3.10 or later.

```bash
python -m pip install -r ui/streamlit/requirements.txt
python -m streamlit run ui/streamlit/app.py
```

The local build starts offline. Alex resumes on Day 4 and Sam on Day 7. Each browser tab starts from the supplied data and keeps the two learners' progress in its own Streamlit session. Vocabulary, Grammar and listed Dialog answers use case-sensitive local grading. Other Dialog answers remain ungraded until skipped or the day advances in this build.

**Next Day** uses the confirmed practice settings, ranks review exercises by each learner's history and preset weaknesses, and fills new slots with unseen Curated exercises at that learner's level. The default is 20 exercises per module with 50% new practice. If a module cannot fill its plan, the learner stays on the current day.

Run the integration and scheduling tests with `python -m unittest backend.test_practice_session backend.test_day_planner`.

The UI uses selected MIT-licensed Framework7 9.4.0 styles for buttons, segmented controls, cards and progress bars. The license is in `ui/streamlit/frontend/vendor/LICENSE`. The SVGs come from the original Figma artwork.

## Planned v0.4 architecture

The diagram shows the target design for the v0.4 demo. The hosted link above opens the v0.3 implementation.

![German Beginner Agent v0.4 demo architecture](docs/german-beginner-agent-v0.4-architecture.svg)
