"""Connect the Streamlit practice screen to the demo's per-session Agent Core."""

from concurrent.futures import Future
from dataclasses import dataclass, field, replace

from .agent_core import (
    MODES, GermanBeginnerAgent, checkpoint_ranges, day_settings,
    matches_practice_answer, score_for,
)
from .day_planner import InsufficientExercises, plan_next_day
from .demo_data import (
    DATA_ROOT, LEARNERS, DemoDefaults, ExerciseIdRules, SessionExerciseBank, SessionUserStore,
    load_curated, load_learner, load_weakness_map,
)
from .learner_analysis import analyze_learner, prepare_analysis
from .live_model import LiveModel, ModelError, NOT_CONFIGURED
from .llm_adapter import LLMAdapter
from .model_tasks import generate_next_day, grade_dialog, load_curricula
from .settings import TestSettings

QUANTITIES = range(4, 25, 2)
RATIOS = range(0, 101, 5)
QUESTION_EVENTS = {"check_answer", "skip_question", "next_question", "show_hint",
                   "retry_dialog"}


def first_attempts(day, mode):
    return [day["records"][qid]["attempts"][0] for qid in day["tasks"][mode]
            if day["records"].get(qid, {}).get("attempts")]


def accuracy(attempts, precision=None):
    return round(100 * sum(a["correct"] for a in attempts) / len(attempts), precision) if attempts else None


@dataclass
class DayRequest:
    future: Future
    snapshot: dict
    settings: TestSettings


@dataclass
class DialogRequest:
    future: Future
    exercise_id: str


@dataclass
class DemoLearner:
    agent: GermanBeginnerAgent
    feedback: dict[str, str] = field(default_factory=dict)
    pending_dialog: dict[str, str] = field(default_factory=dict)
    dialog_job: DialogRequest | None = None
    dialog_error: str = ""
    dialog_reason: str = ""
    day_job: DayRequest | None = None
    day_notice: str = ""
    analysis_job: Future | None = None
    analysis: dict | None = None
    analysis_error: str = ""


class PracticeSession:
    def __init__(self, settings_path=None, *, data_root=DATA_ROOT, model=None):
        preset = DemoDefaults.load(data_root)
        self.user_id = preset.default_learner_id.lower()
        self.settings = (TestSettings.load(settings_path) if settings_path
                         else TestSettings(questions_per_module=preset.questions_per_module))
        ratio = self.settings.old_new_ratio
        self.defaults = {
            "quantity": self.settings.questions_per_module,
            "newRatio": round(100 * ratio["new"] / (ratio["old"] + ratio["new"]))
            if ratio else preset.new_practice_ratio,
        }
        self.quantity_locked = bool(settings_path) or self.defaults["quantity"] not in QUANTITIES
        self.ratio_locked = ratio is not None or self.defaults["newRatio"] not in RATIOS
        self.confirmed = self.defaults.copy()
        self.draft = self.defaults.copy()
        self.before_reset = None
        curated = load_curated(data_root)
        self.weakness_map = load_weakness_map(data_root, curated)
        self.curricula = load_curricula(data_root)
        self.id_rules = ExerciseIdRules(data_root / "Agent_Core_Rules" / "Exercise_ID_Rules.json")
        self.model = model if model is not None else LiveModel()
        self.learners = {}
        self.users = {}
        for name in LEARNERS:
            profile = load_learner(data_root, name, curated, self.settings)
            user_id = profile["id"]
            agent = GermanBeginnerAgent(
                user_id=user_id, llm=LLMAdapter(api_key=""), settings=self.settings,
                bank=SessionExerciseBank(curated), users=SessionUserStore(profile),
            )
            self.learners[user_id] = DemoLearner(agent)
            self.users[user_id] = {"id": user_id, "name": name, "level": profile["initial"]["level"]}
        self.request_id = 0
        self.status = ""

    @property
    def learner(self):
        return self.learners[self.user_id]

    def question(self, mode):
        learner = self.learner
        agent = learner.agent
        if mode in learner.feedback:
            return agent.bank.items[learner.feedback[mode]]
        return agent.tools["select_exercise"](mode, agent.state, agent.day, agent.bank)

    def receive(self, event):
        if event["requestId"] <= self.request_id:
            return
        self.request_id = event["requestId"]
        name, payload = event["name"], event["payload"]
        learner = self.learner
        agent = learner.agent
        if (payload.get("userId") != self.user_id or type(payload.get("day")) is not int
                or payload["day"] != agent.day["number"]):
            return
        if name == "poll_model":
            self._poll_models(learner)
        if self.before_reset is not None:
            if name in ("confirm_reset_settings", "cancel_reset_settings"):
                self._resolve_reset(name == "confirm_reset_settings")
            return
        draft = self._validated_settings(payload.get("settingsDraft"))
        if draft is not None:
            self.draft = draft
            if name == "draft_settings":
                self.status = ""
        if name == "analyze_user":
            self._start_analysis(learner)
        elif name in QUESTION_EVENTS and learner.day_job is None:
            self._question_event(name, payload, learner)
        elif name == "change_user":
            target = payload.get("targetUserId")
            if isinstance(target, str) and target in self.users:
                self.user_id = target
                self.status = ""
        elif name == "confirm_settings":
            self._confirm_settings(payload)
        elif name == "reset_settings":
            self.before_reset = self.draft.copy()
            self.draft = self.defaults.copy()
            self.status = ""
        elif name == "next_day":
            self._advance_day(learner)

    def _advance_day(self, learner):
        if learner.day_job is not None:
            return
        self._cancel_dialog(learner)
        learner.day_notice = ""
        agent = learner.agent
        initial = agent.profile["initial"]
        new = self.confirmed["newRatio"]
        ratio = self.settings.old_new_ratio or {"old": 100 - new, "new": new}
        settings = replace(self.settings, questions_per_module=self.confirmed["quantity"], old_new_ratio=ratio)
        snapshot = agent.practice_day_snapshot(learner.pending_dialog)
        weak_tags = learner.analysis["weak_tag"] if learner.analysis is not None else initial["weak_tag"]
        if self.model.enabled:
            future = self.model.submit(generate_next_day(
                self.model, tuple(agent.learning["history"]), snapshot, dict(agent.bank.items),
                initial["level"], weak_tags, self.weakness_map, settings, self.curricula, self.id_rules,
            ))
            learner.day_job = DayRequest(future, snapshot, settings)
            self.status = "Preparing the next day."
            return
        try:
            next_day = plan_next_day(
                agent.learning["history"], snapshot, agent.bank.items,
                initial["level"], weak_tags, self.weakness_map, settings,
            )
        except InsufficientExercises as error:
            self.status = str(error)
            return
        self._publish_day(learner, snapshot, next_day, settings)

    def _publish_day(self, learner, snapshot, next_day, settings, generated=()):
        learner.agent.commit_practice_day(snapshot, next_day, settings, generated)
        learner.feedback.clear()
        learner.pending_dialog.clear()
        learner.dialog_reason = ""
        self.status = f"Day {next_day['number']} started."

    def _start_dialog(self, learner, question):
        learner.dialog_error = ""
        if not self.model.enabled:
            learner.dialog_error = NOT_CONFIGURED
            return
        answer = learner.pending_dialog[question.id]
        learner.dialog_job = DialogRequest(self.model.submit(
            grade_dialog(self.model, question, answer, self.curricula["dialogue"])
        ), question.id)

    @staticmethod
    def _cancel_dialog(learner):
        job = learner.dialog_job
        learner.dialog_job = None
        learner.dialog_error = ""
        if job is not None:
            job.future.cancel()

    def _start_analysis(self, learner):
        if learner.analysis_job is not None:
            return
        learner.analysis_error = ""
        if not self.model.enabled:
            learner.analysis_error = NOT_CONFIGURED
            return
        payload = prepare_analysis(learner.agent, self.weakness_map)
        learner.analysis_job = self.model.submit(analyze_learner(self.model, payload))

    def _poll_models(self, learner):
        day_job = learner.day_job
        if day_job is not None and day_job.future.done():
            learner.day_job = None
            try:
                result = day_job.future.result()
            except (InsufficientExercises, ModelError) as error:
                self.status = str(error)
                learner.day_notice = str(error)
            else:
                self._publish_day(learner, day_job.snapshot, result.day, day_job.settings, result.generated)
                if result.notices:
                    learner.day_notice = " ".join((*result.notices, "Curated exercises filled the remaining slots."))
        dialog_job = learner.dialog_job
        if dialog_job is not None and dialog_job.future.done():
            learner.dialog_job = None
            try:
                correct, reason = dialog_job.future.result()
            except ModelError as error:
                learner.dialog_error = str(error)
            else:
                answer = learner.pending_dialog.pop(dialog_job.exercise_id)
                question = learner.agent.bank.items[dialog_job.exercise_id]
                learner.agent.finish_practice(question, "correct" if correct else "incorrect", answer)
                learner.feedback["dialogue"] = question.id
                learner.dialog_reason = reason
        analysis_job = learner.analysis_job
        if analysis_job is not None and analysis_job.done():
            learner.analysis_job = None
            try:
                learner.analysis = analysis_job.result()
            except ModelError as error:
                learner.analysis_error = str(error)

    def _validated_settings(self, payload):
        if not isinstance(payload, dict):
            return None
        quantity, ratio = payload.get("quantity"), payload.get("newRatio")
        if (not self.quantity_locked and (type(quantity) is not int or quantity not in QUANTITIES)
                or not self.ratio_locked and (type(ratio) is not int or ratio not in RATIOS)):
            return None
        return {
            "quantity": self.defaults["quantity"] if self.quantity_locked else quantity,
            "newRatio": self.defaults["newRatio"] if self.ratio_locked else ratio,
        }
    def _confirm_settings(self, payload):
        settings = self._validated_settings(payload)
        if settings is None:
            self.status = "Choose values within the available settings."
            return
        self.confirmed = settings
        self.draft = settings.copy()
        self.status = "Settings saved for the next day."

    def _resolve_reset(self, accept):
        if accept:
            self.confirmed = self.defaults.copy()
            self.status = "Default settings will apply on the next day."
        else:
            self.draft = self.before_reset
            self.status = ("Reset canceled. The sliders are back where they were. "
                           "Your last confirmed settings still apply on the next day.")
            if self.draft != self.confirmed:
                self.status += " Click Confirm to apply these slider values."
        self.before_reset = None

    def _question_event(self, name, payload, learner):
        mode = payload.get("module")
        if mode not in MODES:
            return
        question = self.question(mode)
        if question is None or payload.get("questionId") != question.id:
            return
        agent = learner.agent
        if name == "show_hint":
            agent.view_hint(question)
            return
        if mode in learner.feedback:
            if name == "next_question":
                del learner.feedback[mode]
                if mode == "dialogue":
                    learner.dialog_reason = ""
            return
        if name == "skip_question":
            if mode == "dialogue":
                self._cancel_dialog(learner)
            agent.finish_practice(question, "skipped")
            learner.pending_dialog.pop(question.id, None)
        elif name == "retry_dialog" and question.id in learner.pending_dialog and learner.dialog_job is None:
            self._start_dialog(learner, question)
        elif name == "check_answer" and question.id not in learner.pending_dialog:
            answer = payload.get("answer")
            if isinstance(answer, str) and answer.strip() and len(answer) <= 300:
                correct = matches_practice_answer(question, answer)
                if mode == "dialogue" and not correct:
                    learner.pending_dialog[question.id] = answer
                    self._start_dialog(learner, question)
                else:
                    agent.finish_practice(question, "correct" if correct else "incorrect", answer)
                    learner.feedback[mode] = question.id

    def _module_view(self, mode):
        learner = self.learner
        agent = learner.agent
        day = agent.day
        ids = day["tasks"][mode]
        question = self.question(mode)
        completed = score_for(day, ids)["resolved"]
        review = day["plan"][mode]["old"]
        latest = next((block for block in reversed(checkpoint_ranges(len(ids), day_settings(day)["accuracy_interval"]))
                       if block["end"] <= completed), None)
        if latest:
            block = ids[latest["start"] - 1:latest["end"]]
            latest["accuracy"] = accuracy([day["records"][qid]["attempts"][0] for qid in block
                                           if day["records"].get(qid, {}).get("attempts")])
        item, feedback = None, None
        pending_answer = None
        if question:
            is_new = question.id in day["plan"][mode]["new_ids"]
            item = {"id": question.id, "level": question.level, "prompt": question.prompt,
                    "topic": question.topic, "hint": question.hint, "isNew": is_new}
            if mode in learner.feedback:
                attempt = day["records"][question.id]["attempts"][0]
                feedback = {**attempt, "reference": question.answers[0], "explanation": question.explanation}
                if mode == "dialogue" and learner.dialog_reason:
                    feedback["reason"] = learner.dialog_reason
            pending_answer = learner.pending_dialog.get(question.id)
        return {"question": item, "feedback": feedback, "completed": completed, "quantity": len(ids),
                "pendingAnswer": pending_answer,
                "accuracy": accuracy(first_attempts(day, mode)), "checkpoint": latest,
                "review": 100 * review / len(ids)}

    def view(self):
        learner = self.learner
        agent = learner.agent
        day = agent.day
        history = [*agent.learning["history"], day]
        initial = agent.profile["initial"]
        user = {**self.users[self.user_id], "days": day["number"],
                "accuracy": {mode: accuracy([a for past in history for a in first_attempts(past, mode)], 1)
                             for mode in MODES}}
        return {"requestId": self.request_id, "activeUser": self.user_id, "day": day["number"],
                "users": list(self.users.values()), "user": user, "status": self.status,
                "model": {
                    "dayRunning": learner.day_job is not None, "dayNotice": learner.day_notice,
                    "dialogRunning": learner.dialog_job is not None, "dialogError": learner.dialog_error,
                    "analysisRunning": learner.analysis_job is not None, "analysisError": learner.analysis_error,
                    "analysis": learner.analysis,
                    "preset": {"weak_tag": initial["weak_tag"], "persona": initial["persona"]},
                },
                "settings": {"confirmed": self.confirmed, "draft": self.draft,
                             "resetOpen": self.before_reset is not None,
                             "quantityLocked": self.quantity_locked, "ratioLocked": self.ratio_locked},
                "modules": {mode: self._module_view(mode) for mode in MODES},
                "totalAccuracy": accuracy([a for mode in MODES for a in first_attempts(day, mode)])}
