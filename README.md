# German Beginner Agent v0.4.1

[![CI on main](https://github.com/lxldraco/German-Beginner-Agent/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/lxldraco/German-Beginner-Agent/actions/workflows/ci.yml?query=branch%3Amain)

An A1–A2 German tutor that turns today's answers into tomorrow's practice plan. Python ranks review items and checks each plan. An optional language model handles open-ended answers, targeted exercises, and learner analysis.

[Live Demo](https://german-beginner-agent.streamlit.app/) · [CI workflow](#continuous-integration) · [Run locally](#run-locally) · [Test coverage](#test-and-review-coverage)

**Try it in a minute.** Switch from Alex to Sam in the Dev Handler to see how their progress differs. Select **Analyze User Now** to compare a starting profile with evidence from past mistakes when model access is available. The demo may take a moment to wake up.

## Runtime architecture

![German Beginner Agent v0.4 architecture](docs/german-beginner-agent-v0.4-architecture.svg)

## Continuous integration

![GitHub Actions workflow from push or pull request through Ruff and offline tests to a coverage artifact, with a retry loop for failures](docs/ci-workflow.svg)

The [workflow](.github/workflows/ci.yml) runs without model credentials. The v0.4.1 release suite has **37 offline tests** covering planning, model responses, session isolation, and the API cutoff. [See the failure and recovery runs](#ci-results).

Streamlit Community Cloud separately tracks `main` and runs [app.py](ui/streamlit/app.py). Each release keeps the same [public demo URL](https://german-beginner-agent.streamlit.app/).

## Technology stack

| Layer | Tools and responsibilities |
| --- | --- |
| Agent Core | Python 3.10+, JSON curricula and learner histories, Markdown guides, rule-based grading and scheduling |
| Model integration | OpenAI Chat Completions (default `gpt-4.1-mini`), JSON mode, strict JSON Schema for learner analysis, HTTPX, asyncio and cancellable futures |
| Interface | Streamlit Components v2, JavaScript, HTML, CSS, selected Framework7 styles and SVG icons |
| Testing and delivery | unittest, pytest, HTTPX MockTransport, pytest-cov, coverage.py, Ruff, GitHub Actions and Streamlit Community Cloud |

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

The app targets Python 3.10+. To match CI, use Python 3.12. From the repository root on macOS or Linux, create a virtual environment and install the development dependencies, which include the app dependencies.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip check
```

For a demo-only installation, use `python -m pip install -r ui/streamlit/requirements.txt` in the virtual environment. Start the app with the following command and press Ctrl+C to stop it.

```bash
python -m streamlit run ui/streamlit/app.py
```

Local grading and curated practice work without a key. To enable optional model features, set `OPENAI_API_KEY` in your environment before starting the app. The default model is `gpt-4.1-mini`. Use `OPENAI_MODEL` and `OPENAI_BASE_URL` for another OpenAI-compatible configuration.

The hosted demo reads its key from Streamlit Secrets and stops starting model requests at 00:00 on February 1, 2027 (Europe/Berlin). Curated practice remains available. Local environment-only keys are independent of this demo window.

## Test and review coverage

With the development environment active, run the same checks as [GitHub Actions](.github/workflows/ci.yml). Tests use a stub model and HTTPX mock transports. They need no API key or external model service.

```bash
python -m ruff check backend ui/streamlit
python -m pytest backend --cov=backend --cov-branch --cov-report=term-missing --cov-report=xml:coverage.xml
```

Ruff checks Python files in both directories. The test command prints missed lines and branches and writes `coverage.xml` at the repository root. Coverage includes all 10 backend modules, even those the tests do not import. It excludes test files and the UI. CI enforces lint and test results, with no minimum coverage percentage. Browser interactions and live model quality require separate checks.

**A regression worth trying.** What happens if a learner clicks **Next Day** twice and the model returns unusable exercises? The [recovery test](backend/test_model_workflows.py) asks for 24 new items when Sam has only 10 eligible vocabulary items left. It checks that both clicks share one job, the failed request preserves Day 7 progress, and a review-only retry advances to Day 8 exactly once.

```bash
python -m pytest -q backend/test_model_workflows.py -k failed_generation_preserves_progress
```

Pytest collects the existing `unittest.TestCase` methods using the [importlib configuration](pyproject.toml). To inspect the test list or run the same suite with the standard library, use these commands.

```bash
python -m pytest --collect-only -q backend
python -m unittest backend.test_practice_session backend.test_day_planner backend.test_model_workflows
```

## CI results

On branch pushes and pull requests, [CI](https://github.com/lxldraco/German-Beginner-Agent/actions/workflows/ci.yml) sets up Python 3.12, installs dependencies, runs Ruff and pytest, then uploads `coverage.xml`. Open a run and select **Artifacts → backend-coverage** to download the report. If the artifact has expired, rerun the coverage command above at the same commit. Deployment is separate.

The release suite covers **976 of 1,414 backend statements (69.02%)** and **240 of 462 branches (51.95%)**. The earlier runs below predate the API cutoff regression test.

In [draft PR #1](https://github.com/lxldraco/German-Beginner-Agent/pull/1), I added one deliberate assertion failure on a temporary branch to verify that CI reports a failed check and still saves coverage. I then removed that test and confirmed the files matched the original development branch. The PR was closed without merging.

| Validation step | Push | Pull request | Test result |
| --- | --- | --- | --- |
| Add the temporary assertion | [Run #2](https://github.com/lxldraco/German-Beginner-Agent/actions/runs/52769294789) | [Run #3](https://github.com/lxldraco/German-Beginner-Agent/actions/runs/52769307284) | 1 intentional failure, 36 passed |
| Restore the original suite | [Run #4](https://github.com/lxldraco/German-Beginner-Agent/actions/runs/52785694228) | [Run #5](https://github.com/lxldraco/German-Beginner-Agent/actions/runs/52785700254) | 36 passed |

## Repository guide

| Path | Purpose |
| --- | --- |
| [`backend/`](backend/) | Agent Core, scheduler, model adapter, output validation, and automated tests |
| [`v0.4_data/`](v0.4_data/) | English instructions, German practice content, curriculum, starter profiles, and rules |
| [`ui/streamlit/`](ui/streamlit/) | Streamlit entry point and practice interface |

The runtime diagram shows the v0.4 learning architecture retained in v0.4.1. The CI diagram shows the checks added in this release.

The UI uses selected MIT-licensed Framework7 9.4.0 styles. See the [license](ui/streamlit/frontend/vendor/LICENSE).
