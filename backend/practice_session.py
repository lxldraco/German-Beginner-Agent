"""Connect the Streamlit practice screen to the demo's per-session Agent Core."""

from dataclasses import dataclass, field, replace

from .agent_core import (
    MODES, GermanBeginnerAgent, checkpoint_ranges, day_settings,
    matches_practice_answer, score_for,
)
from .day_planner import InsufficientExercises, plan_next_day
from .demo_data import (
    DATA_ROOT, LEARNERS, DemoDefaults, SessionExerciseBank, SessionUserStore,
    load_curated, load_learner, load_weakness_map,
)
from .llm_adapter import LLMAdapter
from .settings import TestSettings

QUANTITIES = range(4, 25, 2)
RATIOS = range(0, 101, 5)
QUESTION_EVENTS = {"check_answer", "skip_question", "next_question", "toggle_bookmark", "show_hint"}


def first_attempts(day, mode):
    return [day["records"][qid]["attempts"][0] for qid in day["tasks"][mode]
            if day["records"].get(qid, {}).get("attempts")]


def accuracy(attempts, precision=None):
    return round(100 * sum(a["correct"] for a in attempts) / len(attempts), precision) if attempts else None


@dataclass
class DemoLearner:
    agent: GermanBeginnerAgent
    bookmarks: set[str] = field(default_factory=set)
    feedback: dict[str, str] = field(default_factory=dict)
    pending_dialog: dict[str, str] = field(default_factory=dict)


class PracticeSession:
    def __init__(self, settings_path=None, *, data_root=DATA_ROOT):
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
        curated = load_curated(data_root)
        self.weakness_map = load_weakness_map(data_root, curated)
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
        if name in QUESTION_EVENTS:
            self._question_event(name, payload, learner)
        elif name == "change_user":
            target = payload.get("targetUserId")
            if isinstance(target, str) and target in self.users:
                self.user_id = target
                self.status = ""
        elif name == "confirm_settings":
            self._confirm_settings(payload)
        elif name == "reset_settings":
            self.status = "Restored saved settings."
        elif name == "next_day":
            self._advance_day(learner)

    def _advance_day(self, learner):
        agent = learner.agent
        initial = agent.profile["initial"]
        new = self.confirmed["newRatio"]
        ratio = self.settings.old_new_ratio or {"old": 100 - new, "new": new}
        settings = replace(self.settings, questions_per_module=self.confirmed["quantity"], old_new_ratio=ratio)
        snapshot = agent.practice_day_snapshot(learner.pending_dialog)
        try:
            next_day = plan_next_day(
                agent.learning["history"], snapshot, agent.bank.items,
                initial["level"], initial["weak_tag"], self.weakness_map, settings,
            )
        except InsufficientExercises as error:
            self.status = str(error)
            return
        agent.commit_practice_day(snapshot, next_day, settings)
        learner.feedback.clear()
        learner.pending_dialog.clear()
        self.status = f"Day {next_day['number']} started."

    def _confirm_settings(self, payload):
        quantity, ratio = payload.get("quantity"), payload.get("newRatio")
        if (not self.quantity_locked and (type(quantity) is not int or quantity not in QUANTITIES)
                or not self.ratio_locked and (type(ratio) is not int or ratio not in RATIOS)):
            self.status = "Choose values within the available settings."
            return
        self.confirmed = {
            "quantity": self.defaults["quantity"] if self.quantity_locked else quantity,
            "newRatio": self.defaults["newRatio"] if self.ratio_locked else ratio,
        }
        self.status = "Settings saved for the next day."

    def _question_event(self, name, payload, learner):
        mode = payload.get("module")
        if mode not in MODES:
            return
        question = self.question(mode)
        if question is None or payload.get("questionId") != question.id:
            return
        if name == "toggle_bookmark":
            if payload.get("marked") is True:
                learner.bookmarks.add(question.id)
            elif payload.get("marked") is False:
                learner.bookmarks.discard(question.id)
            return
        agent = learner.agent
        if name == "show_hint":
            agent.view_hint(question)
            return
        if mode in learner.feedback:
            if name == "next_question":
                del learner.feedback[mode]
            return
        if name == "skip_question":
            agent.finish_practice(question, "skipped")
            learner.pending_dialog.pop(question.id, None)
        elif name == "check_answer" and question.id not in learner.pending_dialog:
            answer = payload.get("answer")
            if isinstance(answer, str) and answer.strip() and len(answer) <= 300:
                correct = matches_practice_answer(question, answer)
                if mode == "dialogue" and not correct:
                    learner.pending_dialog[question.id] = answer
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
                    "topic": question.topic, "hint": question.hint, "isNew": is_new,
                    "bookmarked": question.id in learner.bookmarks}
            if mode in learner.feedback:
                attempt = day["records"][question.id]["attempts"][0]
                feedback = {**attempt, "reference": question.answers[0], "explanation": question.explanation}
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
        user = {**self.users[self.user_id], "days": day["number"],
                "accuracy": {mode: accuracy([a for past in history for a in first_attempts(past, mode)], 1)
                             for mode in MODES},
                "weaknesses": ", ".join(agent.profile["initial"]["weak_tag"]) or "—"}
        return {"requestId": self.request_id, "activeUser": self.user_id, "day": day["number"],
                "users": list(self.users.values()), "user": user, "status": self.status,
                "settings": {"confirmed": self.confirmed, "quantityLocked": self.quantity_locked,
                             "ratioLocked": self.ratio_locked, "automaticRatio": False},
                "modules": {mode: self._module_view(mode) for mode in MODES},
                "totalAccuracy": accuracy([a for mode in MODES for a in first_attempts(day, mode)])}
