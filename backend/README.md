# Agent Core integration

The Streamlit entry point keeps one `PracticeSession` per session. It adapts the v0.3 JSON exercise bank and Agent Core to the three practice tabs. Each sample learner has a separate temporary data directory. Python selects and grades questions, tracks history, computes progress and generates the next day's plan. Bookmarks persist within a sample learner's session.

The component receives a version 2 model with `schemaVersion`, `practice`, `theme` and `icons`. `practice` holds the current question and progress for each module, the active learner, settings and the last request ID. Reference answers and explanations are sent after the backend records a submission.

The JavaScript component sends events through the Streamlit trigger. For example:

```json
{
  "schemaVersion": 2,
  "requestId": 1,
  "name": "check_answer",
  "payload": {
    "userId": "alex",
    "day": 1,
    "questionId": "voc_2caadda288041fed",
    "module": "vocabulary",
    "answer": "die Tuer"
  }
}
```

The callback checks the envelope, then validates the active learner, day and question before applying the event. The returned model acknowledges that request ID. Tab navigation, answer drafts and hint visibility are handled in the component. The web demo uses one submission per item. The Agent Core's existing command flow still supports retrying a wrong answer before advancing.

See [the integration notes](../V0.3_INTEGRATION_DEFAULTS.md) for settings, practice rules and pending product decisions.
