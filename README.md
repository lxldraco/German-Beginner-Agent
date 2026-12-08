# German Beginner Agent v0.4

An adaptive German practice agent for A1–A2 vocabulary, dialog, and grammar. It turns a learner's answers into a personalized next-day plan and can compare a model-generated assessment with the learner's starting profile.

[Try the Streamlit demo](https://german-beginner-agent.streamlit.app/) · [Direct v0.4 deployment](https://german-beginner-agent-v04.streamlit.app/)

The app may take a moment to wake up. Thanks for your patience.

## Architecture

![German Beginner Agent v0.4 architecture](docs/german-beginner-agent-v0.4-architecture.svg)

## What I designed and delivered

I designed the agent workflow, learner data model, and Streamlit experience. I translated language-learning requirements into grading rules and prompt contracts, defined acceptance criteria, and took the demo through integration testing and cloud deployment.

| Engineering area | What the demo shows |
| --- | --- |
| Agent orchestration | Python controls grading, review ranking, quotas, and day transitions. It publishes the next day only when all three modules have a complete plan. |
| Cost- and latency-aware LLM integration | Vocabulary, grammar, and known dialog answers are graded locally. Optional model calls handle targeted question generation, alternate Dialog answers, and requested learner analysis. Generation is bounded in batches, and the curated bank fills gaps when the model is unavailable or returns too few usable exercises. |
| Prompt design and validation | The [generation guide](v0.4_data/LLM_Rules/Live_Exercise_Generation_Guide.md) and [Dialog grading guide](v0.4_data/LLM_Rules/Dialog_Answer_Check_Guide.md) specify expectations for the runtime prompts. Python validates response format, curriculum tags, and exercise IDs before accepting model output. Analysis validates weakness claims against references to recorded errors. |
| Data modeling and state isolation | Read-only curriculum, authored exercises, and starter profiles are separate from practice history and model results. Stable exercise IDs join the data. Alex and Sam keep independent progress within each browser session. |
| Reliability and evaluation | Dialog grading can be retried or canceled, and late responses cannot overwrite a skipped answer. Automated tests cover accepted and rejected outputs, partial generation, timeouts, state isolation, and the demo's main flow. |

## Try a learning session

1. Start with **Alex** on Day 4. Finish the two remaining Vocabulary exercises, then choose **Next Day**.
2. Open **Analyze User Now** to see Alex's starting profile. When model access is configured, the dialog also shows the live assessment and its comparison with the preset.
3. Switch to **Sam** in the Dev Handler to see a separate Day 7. Use **Confirm** to apply exercise count and new-question ratio on the next day.

## Run locally

Use Python 3.10 or later from the `main` checkout.

```bash
python -m pip install -r ui/streamlit/requirements.txt
python -m streamlit run ui/streamlit/app.py
```

Set `OPENAI_API_KEY` to enable the optional model features. The default is `gpt-4.1-mini`. Use `OPENAI_MODEL` and `OPENAI_BASE_URL` for another OpenAI-compatible configuration. The public demo supports local grading and curated practice without a key.

```bash
python -m unittest backend.test_practice_session backend.test_day_planner backend.test_model_workflows
```

## Repository guide

| Path | Purpose |
| --- | --- |
| [`backend/`](backend/) | Agent Core, scheduler, model adapter, output validation, and automated tests |
| [`v0.4_data/`](v0.4_data/) | English instructions, German practice content, curriculum, starter profiles, and rules |
| [`ui/streamlit/`](ui/streamlit/) | Streamlit entry point and practice interface |

`main` is the active v0.4 branch. Historical snapshots are available under `archive/`. The `full-app-v0.3` and `full-app-v0.4` branch names also serve as sources for existing Streamlit deployments.

The UI uses selected MIT-licensed Framework7 9.4.0 styles. See the [license](ui/streamlit/frontend/vendor/LICENSE).
