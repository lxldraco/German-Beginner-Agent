"""Load the v0.4 fixtures and expose the Agent Core's session-local data stores."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import unicodedata

from .agent_core import Exercise, MODES, RESOLVED_STATUSES, empty_day
from .storage import new_profile


DATA_ROOT = Path(__file__).resolve().parents[1] / "v0.4_data"
LEARNERS = ("Alex", "Sam")
MODULES = dict(zip(MODES, ("vcb", "dlg", "grm"), strict=True))
DATA_MODES = {"vocabulary": "vocabulary", "dialog": "dialogue", "grammar": "grammar"}


def load_json(path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


@dataclass(frozen=True)
class DemoDefaults:
    questions_per_module: int
    new_practice_ratio: int
    default_learner_id: str

    @classmethod
    def load(cls, root):
        defaults = cls(**load_json(root / "Dev_Setting" / "Default_Setting.json"))
        if (type(defaults.questions_per_module) is not int
                or not 1 <= defaults.questions_per_module <= 50
                or type(defaults.new_practice_ratio) is not int
                or not 0 <= defaults.new_practice_ratio <= 100
                or defaults.default_learner_id not in LEARNERS):
            raise ValueError("Invalid default demo settings")
        return defaults


class ExerciseIdRules:
    def __init__(self, path):
        rules = load_json(path)
        self.prefixes = rules["mode_prefixes"]
        self.prefix_length = rules["hash"]["prefix_length"]
        self.whitespace = {}
        for span in rules["normalized_prompt"]["steps"][1]["code_point_ranges"]:
            start, _, end = span.partition("-")
            for point in range(int(start, 16), int(end or start, 16) + 1):
                self.whitespace[point] = " "

    def exercise_id(self, mode, prompt):
        text = unicodedata.normalize("NFC", prompt).translate(self.whitespace)
        normalized = " ".join(part for part in text.split(" ") if part)
        if not normalized:
            raise ValueError("Exercise prompt is empty")
        digest = sha256(normalized.encode("utf-8")).hexdigest()
        return f"{self.prefixes[mode]}_{digest[:self.prefix_length]}"


def load_curated(root):
    rules = ExerciseIdRules(root / "Agent_Core_Rules" / "Exercise_ID_Rules.json")
    index = {}
    for data_mode, mode in DATA_MODES.items():
        for level in ("A1", "A2"):
            path = root / "Exercise" / "Curated" / f"{data_mode}_{level}.json"
            for row in load_json(path):
                exercise_id = rules.exercise_id(data_mode, row["prompt"])
                if (row["mode"] != data_mode or row["level"] != level
                        or row["source"] != "curated" or row["id"] != exercise_id
                        or exercise_id in index):
                    raise ValueError(f"{path.name}: invalid or duplicated ID {row['id']}")
                index[exercise_id] = Exercise(
                    id=exercise_id, mode=mode, level=level, prompt=row["prompt"],
                    answers=tuple(row["answers"]), hint=row["hint"],
                    explanation=row["explanation"], curr_tag=tuple(row["curr_tag"]),
                )
    return index


def load_weakness_map(root, curated):
    mapping = load_json(root / "LLM_Rules" / "Curriculum_Weakness_Map.json")
    unknown = {tag for exercise in curated.values() for tag in exercise.curr_tag} - mapping["curriculum"].keys()
    if unknown:
        raise ValueError(f"Unknown curriculum IDs: {', '.join(sorted(unknown))}")
    unknown_exercises = mapping["exercises"].keys() - curated.keys()
    if unknown_exercises:
        raise ValueError(f"Unknown exercise IDs in weakness map: {', '.join(sorted(unknown_exercises))}")
    return mapping


class SessionExerciseBank:
    """One learner's exercise index. The curated exercises are immutable."""

    def __init__(self, curated):
        self.items = curated.copy()

    def in_mode(self, mode):
        return [exercise for exercise in self.items.values() if exercise.mode == mode]

    def generate(self, mode, count, use_llm=True):
        # Live question generation is connected separately from the offline planner.
        return []


class SessionUserStore:
    """UserStore-compatible access to the profile held by one browser session."""

    def __init__(self, profile):
        self.profile = profile

    def get(self, user_id):
        return self.profile if user_id == self.profile["id"] else None

    def save(self, profile):
        self.profile = profile


def load_learner(root, name, curated, settings):
    directory = root / "Users" / name / "Initial"
    user_id = name.lower()
    initial = load_json(directory / f"user_info_{user_id}.json")
    day = initial["days"]
    if initial["id"] != name or initial["level"] not in ("A1", "A2") or type(day) is not int or day < 1:
        raise ValueError(f"{name}: invalid demo profile")

    days = {
        number: empty_day(number, {mode: [] for mode in MODES}, {}, settings.snapshot())
        for number in range(1, day + 1)
    }
    current = days[day]
    for mode, suffix in MODULES.items():
        history = load_json(directory / initial["practice_history"][suffix])
        plan = load_json(directory / initial["current_day_plan"][suffix])
        for row in history:
            exercise_id, number, status = row["id"], row["day"], row["correctness"]
            exercise = curated.get(exercise_id)
            if (exercise is None or exercise.mode != mode or type(number) is not int
                    or number not in days or status not in RESOLVED_STATUSES | {"unseen"}
                    or exercise_id in days[number]["records"] or type(row["hint_check"]) is not bool
                    or not isinstance(row["answer"], str)):
                raise ValueError(f"{name}: invalid {mode} history record {exercise_id} on Day {number}")
            record = {
                "status": status, "attempts": [], "hint_check": row["hint_check"],
            }
            if status in ("correct", "incorrect"):
                record["attempts"].append({"correct": status == "correct", "answer": row["answer"]})
            days[number]["records"][exercise_id] = record
            days[number]["tasks"][mode].append(exercise_id)
        ids = [row["id"] for row in plan]
        if (not ids or len(ids) != len(set(ids)) or set(ids) != set(current["tasks"][mode])
                or any(type(row["new"]) is not bool for row in plan)):
            raise ValueError(f"{name}: invalid {mode} plan on Day {day}")
        current["tasks"][mode] = ids
        new_ids = [row["id"] for row in plan if row["new"]]
        current["plan"][mode] = {"new_ids": new_ids, "new": len(new_ids), "old": len(ids) - len(new_ids)}

    profile = new_profile(user_id, name)
    profile["initial"] = initial
    profile["learning"]["today"] = current
    profile["learning"]["history"] = [days[number] for number in range(1, day)]
    return profile
