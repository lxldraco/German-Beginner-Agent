"""v0.3: keep the v0.2 exercise/learner/tool loop; add persistent adaptive days."""
from dataclasses import dataclass, field, asdict
from pathlib import Path
from collections import Counter
from copy import deepcopy
import hashlib
import os
import re
import unicodedata
import math
from .llm_adapter import LLMAdapter
from .settings import TestSettings
from .storage import UserStore, read_json, write_json

MODES = ("vocabulary", "dialogue", "grammar")
PER_MODE = 20
BLOCK_SIZE = 10
INITIAL_SIZE = 50
TOTAL = PER_MODE * len(MODES)
COMMANDS = {*MODES, "help", "next", "hint", "progress", "exit", "today", "tomorrow"}
RESOLVED_STATUSES = {"correct", "incorrect", "skipped"}


# Reuse v0.2 normalization and deterministic accepted-answer matching.
def normalize(text):
    return re.sub(r"[.!?]+$", "", " ".join(text.casefold().split())).strip()


@dataclass(frozen=True)
class Exercise:
    prompt: str
    answers: tuple[str, ...]
    hint: str
    explanation: str
    id: str
    mode: str
    level: str = "A1"
    topic: str = ""
    source: str = "curated"
    curr_tag: tuple[str, ...] = ()


def normalize_answer(text):
    # German keyboard alternatives are equivalent in answers, not in exercise IDs.
    # Transliterate the umlaut side rather than replacing every literal "ae"/"oe"/"ue".
    text = normalize(unicodedata.normalize("NFC", text))
    return text.translate(str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"}))


def check_answer(exercise, answer):
    return normalize_answer(answer) in {normalize_answer(x) for x in exercise.answers}


GERMAN_TRANSLITERATION = str.maketrans({
    "ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss", "ẞ": "SS",
})
UPPERCASE_UMLAUTS = str.maketrans({"Ä": "AE", "Ö": "OE", "Ü": "UE"})


def normalize_practice_answer(text):
    """Apply the v0.4 keyboard equivalences without folding letter case."""
    normalized = " ".join(unicodedata.normalize("NFC", text).split()).rstrip(".!? ")
    normalized = re.sub(r"\w+", lambda match: match[0].translate(UPPERCASE_UMLAUTS)
                        if len(match[0]) > 1 and match[0].isupper() else match[0], normalized)
    return normalized.translate(GERMAN_TRANSLITERATION)


def matches_practice_answer(exercise, answer):
    normalized = normalize_practice_answer(answer)
    return bool(normalized) and any(normalize_practice_answer(item) == normalized for item in exercise.answers)


def make_exercise(mode, row, source="curated"):
    """Validate content before it can be saved. The LLM cannot assign IDs or alter state."""
    if mode not in MODES or not isinstance(row, dict):
        raise ValueError("Invalid exercise")
    values = {}
    for name, limit in (("prompt", 350), ("hint", 300), ("explanation", 600), ("topic", 80)):
        value = row.get(name)
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError("Invalid " + name)
        values[name] = value.strip()
    answers = row.get("answers")
    if (not isinstance(answers, (list, tuple)) or not 1 <= len(answers) <= 8 or
            any(not isinstance(a, str) or not normalize(a) or len(a) > 180
                or normalize(a) in COMMANDS for a in answers)):
        raise ValueError("Invalid accepted answers")
    if row.get("level") not in ("A1", "A2"):
        raise ValueError("Invalid CEFR level")
    if source not in ("curated", "llm"):
        raise ValueError("Invalid source")
    stable_id = mode[:3] + "_" + hashlib.sha256(normalize(values["prompt"]).encode()).hexdigest()[:16]
    return Exercise(answers=tuple(dict.fromkeys(a.strip() for a in answers)),
                    id=stable_id, mode=mode, level=row["level"], source=source, **values)


def curated_pool(mode):
    """Agent Core constructs valid exercise objects from a local, offline fallback curriculum."""
    seed = read_json(Path(__file__).with_name("curated_seed.json"), {})
    if mode == "vocabulary":
        for english, german in seed[mode]:
            article, noun = german.split(" ", 1)
            if english == "apple":
                prompt = "What is the German word for 'apple', including its article?"
                hint = "It starts with 'der'."
                explanation = "'Apfel' is masculine: der Apfel."
            elif english == "train":
                prompt, hint, explanation = "Translate 'the train' into German.", "The noun begins with Z.", "The German noun for train is der Zug."
            else:
                prompt = f"Translate 'the {english}' into German (include the definite article)."
                hint = f"Article: {article}; the noun begins with {noun[0]}."
                explanation = f"The German noun with its article is {german}."
            yield make_exercise(mode, {"prompt": prompt, "answers": [german], "hint": hint,
                                      "explanation": explanation, "level": "A1", "topic": "articles and nouns"})
    else:
        rows = seed[mode]
        for i, (prompt, answers, hint, explanation) in enumerate(rows):
            level = "A2" if (mode == "grammar" and i >= 32) else "A1"
            topic = ("everyday expressions" if mode == "dialogue" else
                     "verb forms and articles" if i < 25 else "sentence patterns")
            yield make_exercise(mode, {"prompt": prompt, "answers": answers.split("|"), "hint": hint,
                                      "explanation": explanation, "level": level, "topic": topic})


class ExerciseBank:
    """External JSON bank shared by the learner, identified by stable exercise IDs."""
    def __init__(self, data_dir, llm, initialize_with_llm=True):
        self.path = Path(data_dir) / "exercise_bank.json"
        self.llm = llm
        self.items = {}
        if self.path.exists():
            data = read_json(self.path, {})
            if data.get("schema_version") != 1:
                raise ValueError("Unsupported exercise bank schema")
            for row in data["exercises"]:
                item = make_exercise(row["mode"], row, row["source"])
                if item.id != row["id"] or item.id in self.items:
                    raise ValueError("Invalid or duplicated stored exercise ID")
                self.items[item.id] = item
        # Preserve the six v0.2 sample questions in a fresh bank, even with LLM enabled.
        if not self.items:
            for mode in MODES:
                for item in list(curated_pool(mode))[:2]:
                    self.items[item.id] = item
            self.save()
        # Top up, do not overwrite an existing valid bank or re-generate it on reruns.
        # Exactly 50/module on a fresh store (unless future content is added).
        for mode in MODES:
            missing = INITIAL_SIZE - len(self.in_mode(mode))
            if missing > 0:
                self.generate(mode, missing, use_llm=initialize_with_llm)
        if any(len(self.in_mode(m)) < INITIAL_SIZE for m in MODES):
            raise RuntimeError("Could not initialize the question bank")

    def in_mode(self, mode):
        return [q for q in self.items.values() if q.mode == mode]

    def save(self):
        write_json(self.path, {"schema_version": 1, "exercises": [asdict(q) for q in self.items.values()]})

    def generate(self, mode, count, use_llm=True):
        """Generate up to count novel items, validate/deduplicate, fill from local reserve."""
        if mode not in MODES or count < 0:
            raise ValueError("Invalid generation request")
        added = []
        # Keep LLM requests small and cap attempts. A failed endpoint falls back immediately.
        if use_llm:
            for _ in range((count + 24) // 25):
                needed = min(25, count - len(added))
                if needed <= 0 or not self.llm.enabled:
                    break
                result = self.llm.request("generate_exercises",
                    "Action must be generate_exercises with an exercises array. Create the requested number "
                    "of distinct short closed-answer exercises for the specified module and CEFR A1–A2. "
                    "Use English prompts/hints/explanations and German accepted answers. Every exercise has "
                    "prompt, answers (array of complete acceptable answer strings), hint, explanation, "
                    "level (A1/A2), topic. Avoid ambiguous questions and excluded prompts. "
                    "For vocabulary request an article + noun, dialogue use constrained expressions with "
                    "reasonable alternatives, grammar use clear single blanks or explicit options. "
                    "Do not use answer strings that are app commands.",
                    {"action": "generate_exercises", "module": mode, "count": needed,
                     "excluded_prompts": [q.prompt for q in self.in_mode(mode)][-150:]})
                rows = result.get("exercises", []) if result else []
                if not isinstance(rows, list):
                    rows = []
                for row in rows[:needed]:
                    try:
                        q = make_exercise(mode, row, "llm")
                    except (ValueError, TypeError):
                        continue
                    if q.id not in self.items:
                        self.items[q.id] = q
                        added.append(q)
        for q in curated_pool(mode):
            if len(added) >= count:
                break
            if q.id not in self.items:
                self.items[q.id] = q
                added.append(q)
        if added:
            self.save()
        return added


@dataclass
class LearnerState:
    # Keep the original v0.2 fields accessible to the UI; rebuild from persistent day records.
    mode: str | None = None
    current: Exercise | None = None
    attempts: int = 0
    correct: int = 0
    completed: int = 0
    mistakes: list[str] = field(default_factory=list)
    next_index: dict[str, int] = field(default_factory=dict)
    resolved: int = 0
    skipped: int = 0


def progress_summary(state):
    return (f"Completed: {state.completed} | Correct answers: "
            f"{state.correct}/{state.attempts} | Mistakes: {len(state.mistakes)}")


def empty_day(number, tasks, plan, settings=None):
    return {"number": number, "tasks": tasks, "plan": plan, "records": {}, "activity": [], "revision": 0,
            "settings": settings or TestSettings().snapshot()}


def day_settings(day):
    # Legacy v0.3 days have no settings snapshot; preserve the original 20/10 behavior.
    return day.get("settings", TestSettings().snapshot())


def checkpoint_ranges(count, interval):
    return [{"start": i + 1, "end": min(count, i + interval), "size": min(count - i, interval)}
            for i in range(0, count, interval)]


def score_for(day, ids):
    """First-attempt accuracy among resolved questions; skip = unsuccessful."""
    records = day["records"]
    done = [records[qid] for qid in ids if records.get(qid, {}).get("status") in RESOLVED_STATUSES]
    first_correct = sum(bool(r["attempts"] and r["attempts"][0]["correct"]) for r in done)
    return {"resolved": len(done), "first_correct": first_correct,
            "accuracy": round(100 * first_correct / len(done)) if done else None}


def block_scores(day, mode):
    ids = day["tasks"][mode]
    ranges = checkpoint_ranges(len(ids), day_settings(day)["accuracy_interval"])
    return [{**block, **score_for(day, ids[block["start"]-1:block["end"]])}
            for block in ranges]


def select_exercise(mode, state, day, bank):
    """Select the first unresolved item in the daily queue, without cycling into extra questions."""
    ids = day["tasks"][mode]
    for i, qid in enumerate(ids):
        if day["records"].get(qid, {}).get("status") not in RESOLVED_STATUSES:
            state.next_index[mode] = i
            return bank.items[qid]
    state.next_index[mode] = len(ids)
    return None


class GermanBeginnerAgent:
    """Agent = bounded LLM decisions + deterministic tools + persistent learner history."""
    def __init__(self, data_dir=None, llm=None, initialize_with_llm=True, user_id="demo",
                 settings_path=None, async_persistence=None, cache_dir=None, *, settings=None,
                 bank=None, users=None):
        self.data_dir = Path(data_dir or os.getenv("GBA_DATA_DIR", Path(__file__).parent / "data"))
        self.settings = settings if settings is not None else TestSettings.load(settings_path)
        self.llm = llm if llm is not None else LLMAdapter()
        self.bank = bank if bank is not None else ExerciseBank(self.data_dir, self.llm, initialize_with_llm)
        if async_persistence is None:
            async_persistence = data_dir is None and os.getenv("GBA_ASYNC_SAVE", "0") == "1"
        self.users = users if users is not None else UserStore(
            self.data_dir, async_persistence=async_persistence, cache_dir=cache_dir
        )
        self.profile = self.users.ensure_demo() if user_id == "demo" else self.users.get(user_id)
        if self.profile is None:
            raise ValueError("Unknown user")
        self.learning = self.profile["learning"]
        self.tools = {"select_exercise": select_exercise, "check_answer": check_answer,
                      "progress": progress_summary, "generate_exercises": self.bank.generate,
                      "plan_day": self.plan_tomorrow}
        self.state = LearnerState()
        self._sync()

    @property
    def day(self):
        return self.learning["today"]

    @property
    def pending(self):
        draft = self.learning["tomorrow"]
        # A changed test setting supersedes a draft generated using old settings.
        # The current day and archived learning records, however, are never resized.
        if draft and day_settings(draft) != self.settings.snapshot():
            return None
        return draft

    @property
    def daily_total(self):
        return sum(map(len, self.day["tasks"].values())) if self.day else self.settings.questions_per_module * len(MODES)

    def _sync(self):
        """Rebuild the familiar state from saved records, rather than double-counting on rerun."""
        day = self.day
        active = self.learning["active_id"]
        state = LearnerState(mode=self.learning["mode"], current=self.bank.items.get(active))
        if day:
            for qid, record in day["records"].items():
                state.attempts += len(record["attempts"])
                for attempt in record["attempts"]:
                    if attempt["correct"]:
                        state.correct += 1
                    else:
                        state.mistakes.append(self.bank.items[qid].prompt)
                state.completed += record["status"] == "correct"
                state.skipped += record["status"] == "skipped"
            state.resolved = sum(record["status"] in RESOLVED_STATUSES for record in day["records"].values())
            state.next_index = {m: score_for(day, day["tasks"][m])["resolved"] for m in MODES}
        self.state = state

    def _save(self):
        self.users.save(self.profile)
        self._sync()

    def _changed(self):
        """The pending plan remains a snapshot; further practice invalidates it."""
        self.day["revision"] += 1
        self.learning["tomorrow"] = None

    def _history_records(self):
        # Old = previously attempted or skipped, not merely present in the question bank.
        records = {}
        for day in [*self.learning["history"], self.day]:
            if day:
                for qid, record in day["records"].items():
                    if record["attempts"] or record["status"] == "skipped":
                        records[qid] = record
        return records

    def _initial_day(self):
        count = self.settings.questions_per_module
        tasks = {m: [q.id for q in self.bank.in_mode(m)[:count]] for m in MODES}
        plan = {m: {"old": 0, "new": count, "target_old": 0, "method": "initial",
                    "reason": "First day: all exercises are new to this learner."} for m in MODES}
        return empty_day(1, tasks, plan, self.settings.snapshot())

    def load_today(self):
        """First click creates Day 1; subsequent clicks resume or activate a prepared next day."""
        if self.day is None:
            self.learning["today"] = self._initial_day()
        elif self.pending is not None:
            self.learning["history"].append(deepcopy(self.day))
            self.learning["today"] = self.pending
            self.learning["tomorrow"] = None
        else:
            return f"Day {self.day['number']} already loaded. Your progress is preserved."
        self.learning["mode"] = None
        self.learning["active_id"] = None
        self._save()
        count = len(self.day["tasks"][MODES[0]])
        return f"Day {self.day['number']} loaded · {self.daily_total} exercises ({count} per module)."

    def plan_tomorrow(self):
        """Model proposes bounded review counts; Python alone picks IDs and writes the plan."""
        day = self.day
        if day is None:
            return "Load today's task first."
        if self.pending is not None:
            return f"Day {self.pending['number']} is already prepared. Load today's task to advance."
        previous = self._history_records()
        count = self.settings.questions_per_module
        fixed_target = self.settings.old_target()
        stats, targets = {}, {}
        for mode in MODES:
            ids = day["tasks"][mode]
            score = score_for(day, ids)
            # For partially complete days, unresolved wrong attempts also convey difficulty.
            touched = [day["records"][qid] for qid in ids if qid in day["records"]
                       and (day["records"][qid]["attempts"] or day["records"][qid]["status"] == "skipped")]
            correct = sum(bool(r["attempts"] and r["attempts"][0]["correct"]) for r in touched)
            accuracy = round(correct * 100 / len(touched)) if touched else None
            ratio = 0.5 if accuracy is None else 0.7 if accuracy < 60 else 0.5 if accuracy < 80 else 0.3
            target = fixed_target if fixed_target is not None else math.floor(count * ratio + 0.5)
            stats[mode] = {"first_attempt_accuracy": accuracy, "touched": len(touched),
                           "resolved": score["resolved"], "blocks": block_scores(day, mode),
                           "available_old": sum(q.id in previous for q in self.bank.in_mode(mode)),
                           "available_new": sum(q.id not in previous for q in self.bank.in_mode(mode)),
                           "old_count_min": max(0, target - 1), "old_count_max": min(count, target + 1)}
            targets[mode] = target
        # Explicit test settings take precedence over BOTH rules and model; no planner call is needed.
        result = None if fixed_target is not None else self.llm.request("plan_day",
            "Action must be plan_day with a modules object containing exactly vocabulary, dialogue, grammar. "
            "Each module has old_count (integer within its supplied inclusive min/max) and reason "
            "(one short English sentence). Lower first-attempt accuracy requires more review. "
            f"A day has exactly {count} items per module; old means previously attempted or skipped. "
            "Use only aggregated statistics; never invent exercise IDs.",
            {"action": "plan_day", "questions_per_module": count, "modules": stats})
        proposals = result.get("modules", {}) if result else {}
        if not isinstance(proposals, dict):
            proposals = {}
        tasks, plan = {}, {}
        for mode in MODES:
            proposal = proposals.get(mode, {})
            target = targets[mode]
            accuracy = stats[mode]["first_attempt_accuracy"]
            reason = ("No prior answers: use available review and new practice." if accuracy is None else
                      f"First-attempt accuracy {accuracy}% → {'more' if accuracy < 60 else 'balanced' if accuracy < 80 else 'less'} review.")
            method = "rule fallback"
            if fixed_target is not None:
                weights = self.settings.old_new_ratio
                method = "Test_Setting.json"
                reason = f"Fixed test ratio {weights['old']}:{weights['new']} → target {target} review + {count-target} new."
            elif isinstance(proposal, dict):
                n, why = proposal.get("old_count"), proposal.get("reason")
                if type(n) is int and stats[mode]["old_count_min"] <= n <= stats[mode]["old_count_max"] and isinstance(why, str) and 0 < len(why.strip()) <= 240:
                    target, reason, method = n, why.strip(), "LLM"
            old = [q for q in self.bank.in_mode(mode) if q.id in previous]
            # First prioritize missed/skipped questions, then successful previously seen questions.
            old.sort(key=lambda q: (bool(previous[q.id]["attempts"] and
                        previous[q.id]["attempts"][0]["correct"]), q.id))
            chosen_old = old[:target]
            need_new = count - len(chosen_old)
            new = [q for q in self.bank.in_mode(mode) if q.id not in previous]
            if len(new) < need_new:
                self.bank.generate(mode, need_new - len(new))
                new = [q for q in self.bank.in_mode(mode) if q.id not in previous]
            chosen_new = new[:need_new]
            # If both API and local reserve are exhausted, fill with additional old items;
            # preserve the configured number of distinct IDs and make the actual ratio explicit.
            if len(chosen_old) + len(chosen_new) < count:
                chosen_old = old[:count - len(chosen_new)]
            ids = [q.id for q in [*chosen_old, *chosen_new]]
            assert len(ids) == count and len(set(ids)) == count
            tasks[mode] = ids
            plan[mode] = {"old": len(chosen_old), "new": len(chosen_new),
                          "target_old": target, "method": method, "reason": reason,
                          "observed_accuracy": accuracy}
        self.learning["tomorrow"] = empty_day(self.day["number"] + 1, tasks, plan, self.settings.snapshot())
        self._save()
        return f"Day {self.pending['number']} prepared from Day {self.day['number']} learning data."

    def reset_session(self):
        """Reset only the current day's answers. Preserve question bank and earlier day history."""
        if self.day:
            self.learning["today"] = empty_day(self.day["number"], deepcopy(self.day["tasks"]), deepcopy(self.day["plan"]), deepcopy(day_settings(self.day)))
        self.learning["tomorrow"] = None
        self.learning["mode"] = None
        self.learning["active_id"] = None
        self._save()

    def start_exercise(self):
        if self.day is None:
            return "Load today's task first."
        if self.state.mode is None:
            return "Choose vocabulary, dialogue, or grammar first."
        q = self.tools["select_exercise"](self.state.mode, self.state, self.day, self.bank)
        self.learning["active_id"] = q.id if q else None
        self._save()
        return q.prompt if q else "Module completed! Choose another module or prepare tomorrow."

    def _record(self, exercise):
        return self.day["records"].setdefault(exercise.id, {"attempts": [], "status": "in_progress"})

    def view_hint(self, exercise):
        record = self.day["records"].get(exercise.id)
        if record and record["status"] in RESOLVED_STATUSES:
            if record.get("hint_check", False):
                return
            record["hint_check"] = True
        else:
            viewed = self.day.setdefault("viewed_hints", [])
            if exercise.id in viewed:
                return
            viewed.append(exercise.id)
        self._changed()
        self._save()

    def finish_practice(self, exercise, status, answer=""):
        """Record one resolved result for the current occurrence."""
        record = self.day["records"].get(exercise.id, {})
        if record.get("status") in RESOLVED_STATUSES:
            return
        viewed = self.day.get("viewed_hints", [])
        hint_check = exercise.id in viewed or record.get("hint_check", False)
        if exercise.id in viewed:
            viewed.remove(exercise.id)
        attempts = [] if status == "skipped" else [{"correct": status == "correct", "answer": answer}]
        self.day["records"][exercise.id] = {
            "status": status, "attempts": attempts, "hint_check": hint_check,
            "submission_order": self.day["revision"] + 1,
        }
        self._changed()
        self._save()

    def practice_day_snapshot(self, pending=()):
        """Materialize history records without mutating the open day."""
        snapshot = deepcopy(self.day)
        seen_hints = set(snapshot.pop("viewed_hints", ()))
        skipped = seen_hints.union(pending)
        for ids in snapshot["tasks"].values():
            for exercise_id in ids:
                record = snapshot["records"].get(exercise_id, {})
                if record.get("status") not in RESOLVED_STATUSES:
                    snapshot["records"][exercise_id] = {
                        "status": "skipped" if exercise_id in skipped else "unseen",
                        "attempts": [],
                        "hint_check": exercise_id in seen_hints,
                    }
        return snapshot

    def commit_practice_day(self, archived, next_day, settings, generated=()):
        """Publish the complete next day and its preceding history together."""
        self.settings = settings
        self.bank.items.update({exercise.id: exercise for exercise in generated})
        self.learning.update(
            history=[*self.learning["history"], archived], today=next_day,
            tomorrow=None, mode=None, active_id=None,
        )
        self._save()

    def practice_history(self, mode):
        """Return the v0.4 history fields, ordered by day and plan position."""
        for day in [*self.learning["history"], self.day]:
            if day is None:
                continue
            for exercise_id in day["tasks"][mode]:
                record = day["records"].get(exercise_id, {})
                status = record.get("status", "unseen")
                if status not in RESOLVED_STATUSES:
                    status = "unseen"
                attempts = record.get("attempts")
                yield {
                    "id": exercise_id, "day": day["number"], "correctness": status,
                    "answer": attempts[0]["answer"] if status in ("correct", "incorrect") else "",
                    "hint_check": status != "unseen" and record.get("hint_check", False),
                }

    def submit_answer(self, message, *, single_attempt=False):
        """UI may call directly, so a natural-language answer cannot be interpreted as a command."""
        message = message.strip()
        state = self.state
        if not message:
            return "Please enter an answer."
        if state.current is None:
            return "Choose a practice mode or type next. Type help for commands."
        exercise = state.current
        correct = self.tools["check_answer"](exercise, message)
        record = self._record(exercise)
        record["attempts"].append({"correct": correct, "answer": message[:300]})
        self.day["activity"].append(["✓" if correct else "↻", message[:300]])
        if correct or single_attempt:
            record["status"] = "correct" if correct else "incorrect"
            self.learning["active_id"] = None
        self._changed()
        self._save()
        if correct:
            return f"Richtig! {exercise.explanation} Type next for another exercise."
        if single_attempt:
            return f"Correct answer: {exercise.answers[0]}. {exercise.explanation}"
        return f"Noch einmal! Hint: {exercise.hint} Try again or type next."

    def handle(self, message):
        """Keep v0.2 command routing; new day tools are exposed through the same entry point."""
        message = message.strip()
        command = message.casefold()
        if not message:
            return "Please enter a command or an answer."
        if command == "today":
            return self.load_today()
        if command == "tomorrow":
            return self.tools["plan_day"]()
        if command in MODES:
            if self.day is None:
                return "Load today's task first."
            self.learning["mode"] = command
            self.learning["active_id"] = None
            self._sync()
            return self.start_exercise()
        if command == "help":
            return "Commands: today | tomorrow | vocabulary | dialogue | grammar | hint | next | progress | help | exit"
        if command == "progress":
            return self.tools["progress"](self.state)
        if command == "next":
            if self.state.current and self.day:
                record = self._record(self.state.current)
                record["status"] = "skipped"
                self.day["activity"].append(["–", "Skipped: " + self.state.current.prompt])
                self.learning["active_id"] = None
                self._changed()
                self._sync()
            return self.start_exercise()
        if command == "hint":
            return self.state.current.hint if self.state.current else "Choose a practice mode or type next."
        if command == "exit":
            return "Tschüss! Bis zum nächsten Mal!"
        return self.submit_answer(message)
