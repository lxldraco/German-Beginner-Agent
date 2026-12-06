"""Adapt the v0.3 Agent Core to the Streamlit practice screen."""

from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from .agent_core import MODES, GermanBeginnerAgent, checkpoint_ranges, day_settings, score_for
from .llm_adapter import LLMAdapter
from .settings import TestSettings

BANK_PATH = Path(__file__).with_name("exercise_bank.json")
QUANTITIES = range(4, 25, 2)
RATIOS = range(0, 101, 5)
QUESTION_EVENTS = {"check_answer", "skip_question", "next_question", "toggle_bookmark"}


def first_attempts(day, mode):
    return [day["records"][qid]["attempts"][0] for qid in day["tasks"][mode]
            if day["records"].get(qid, {}).get("attempts")]


def accuracy(attempts):
    return round(100 * sum(a["correct"] for a in attempts) / len(attempts)) if attempts else None


@dataclass
class DemoLearner:
    agent: GermanBeginnerAgent
    confirmed: dict[str, int]
    fixed_ratio: bool = False
    bookmarks: set[str] = field(default_factory=set)
    feedback: dict[str, str] = field(default_factory=dict)


class PracticeSession:
    def __init__(self, demo, settings_path=None):
        self.users = {user["id"]: user for user in demo["users"]}
        self.user_id = demo["activeUser"]
        self.settings = TestSettings.load(settings_path)
        self.quantity_locked = bool(settings_path) or self.settings.questions_per_module not in QUANTITIES
        ratio = self.settings.old_new_ratio
        self.defaults = {
            "quantity": self.settings.questions_per_module,
            "newRatio": round(100 * ratio["new"] / (ratio["old"] + ratio["new"])) if ratio else 50,
        }
        self.data = TemporaryDirectory(prefix="gba-practice-")
        self.learners = {}
        self.request_id = 0
        self.status = ""

    @property
    def learner(self):
        if self.user_id not in self.learners:
            data_dir = Path(self.data.name) / self.user_id
            data_dir.mkdir()
            copyfile(BANK_PATH, data_dir / BANK_PATH.name)
            agent = GermanBeginnerAgent(data_dir=data_dir, llm=LLMAdapter(api_key=""),
                                        initialize_with_llm=False, settings=self.settings)
            agent.load_today()
            self.learners[self.user_id] = DemoLearner(agent, self.defaults.copy())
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
            self._confirm_settings(payload, learner)
        elif name == "reset_settings":
            self.status = "Restored saved settings."
        elif name == "next_day":
            ratio = self.settings.old_new_ratio
            if ratio is None and learner.fixed_ratio:
                new = learner.confirmed["newRatio"]
                ratio = {"old": 100 - new, "new": new}
            agent.settings = replace(self.settings, questions_per_module=learner.confirmed["quantity"],
                                     old_new_ratio=ratio)
            agent.plan_tomorrow()
            agent.load_today()
            learner.feedback.clear()
            self.status = f"Day {agent.day['number']} started."

    def _confirm_settings(self, payload, learner):
        quantity, ratio = payload.get("quantity"), payload.get("newRatio")
        if (not self.quantity_locked and (type(quantity) is not int or quantity not in QUANTITIES)
                or self.settings.old_new_ratio is None and (type(ratio) is not int or ratio not in RATIOS)):
            self.status = "Choose values within the available settings."
            return
        learner.confirmed = {
            "quantity": self.defaults["quantity"] if self.quantity_locked else quantity,
            "newRatio": self.defaults["newRatio"] if self.settings.old_new_ratio is not None else ratio,
        }
        learner.fixed_ratio = True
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
        if mode in learner.feedback:
            if name == "next_question":
                del learner.feedback[mode]
            return
        agent = learner.agent
        if name == "skip_question":
            agent.handle(mode)
            agent.handle("next")
        elif name == "check_answer":
            answer = payload.get("answer")
            if isinstance(answer, str) and answer.strip() and len(answer) <= 300:
                agent.handle(mode)
                agent.submit_answer(answer, single_attempt=True)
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
                                           if day["records"][qid]["attempts"]])
        item, feedback = None, None
        if question:
            item = {"id": question.id, "level": question.level, "prompt": question.prompt,
                    "topic": question.topic, "hint": question.hint, "isNew": ids.index(question.id) >= review,
                    "bookmarked": question.id in learner.bookmarks}
            if mode in learner.feedback:
                attempt = day["records"][question.id]["attempts"][0]
                feedback = {**attempt, "reference": question.answers[0], "explanation": question.explanation}
        return {"question": item, "feedback": feedback, "completed": completed, "quantity": len(ids),
                "accuracy": accuracy(first_attempts(day, mode)), "checkpoint": latest,
                "review": 100 * review / len(ids)}

    def view(self):
        learner = self.learner
        agent = learner.agent
        day = agent.day
        history = [*agent.learning["history"], day]
        weakness = Counter(agent.bank.items[qid].topic for past in history for qid, record in past["records"].items()
                           if record["attempts"] and not record["attempts"][0]["correct"])
        user = {**self.users[self.user_id], "days": day["number"],
                "accuracy": {mode: accuracy([a for past in history for a in first_attempts(past, mode)])
                             for mode in MODES},
                "weaknesses": ", ".join(topic for topic, _ in weakness.most_common(3)) or "—"}
        return {"requestId": self.request_id, "activeUser": self.user_id, "day": day["number"],
                "users": list(self.users.values()), "user": user, "status": self.status,
                "settings": {"confirmed": learner.confirmed, "quantityLocked": self.quantity_locked,
                             "ratioLocked": self.settings.old_new_ratio is not None,
                             "automaticRatio": not learner.fixed_ratio and self.settings.old_new_ratio is None},
                "modules": {mode: self._module_view(mode) for mode in MODES},
                "totalAccuracy": accuracy([a for mode in MODES for a in first_attempts(day, mode)])}
