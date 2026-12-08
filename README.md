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

Alex resumes on Day 4 and Sam on Day 7. Each browser tab starts from the supplied data and keeps the two learners' progress in its own Streamlit session. Vocabulary, Grammar and listed Dialog answers use case-sensitive local grading.

**Next Day** uses confirmed settings, ranks review exercises by the learner's history and current weaknesses, and fills any remaining new slots with unseen Curated exercises at the learner's level. The default is 20 exercises per module with 50% new practice. If a module cannot fill its plan, the learner stays on the current day.

Use **Confirm** to save slider changes for each learner's next day. **Reset** previews the defaults. Choose **Restore Defaults** to apply them on the next day, or **Cancel** to return to the slider values you were editing.

Set `OPENAI_API_KEY` in the environment to enable live new exercises, grading for alternate Dialog answers, and **Analyze User Now**. The default model is `gpt-4.1-mini`. `OPENAI_MODEL` and `OPENAI_BASE_URL` allow an optional OpenAI-compatible configuration. Local grading and Curated practice work without a key. Model responses and generated exercises stay within the browser's practice session and an API request contains the exercise or learning evidence needed for that operation.

Run the integration, scheduling and model tests with `python -m unittest backend.test_practice_session backend.test_day_planner backend.test_model_workflows`.

The UI uses selected MIT-licensed Framework7 9.4.0 styles for buttons, segmented controls, cards and progress bars. The license is in `ui/streamlit/frontend/vendor/LICENSE`. The SVGs come from the original Figma artwork.

## Planned v0.4 architecture

The diagram shows the target design for the v0.4 demo. The hosted link above opens the v0.3 implementation.

![German Beginner Agent v0.4 demo architecture](docs/german-beginner-agent-v0.4-architecture.svg)
