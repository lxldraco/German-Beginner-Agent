"""Build a complete v0.4 practice day from recorded results and Curated items."""

from fractions import Fraction
from random import shuffle

from .agent_core import MODES, empty_day

REVIEW_ORDER = {"incorrect": 0, "skipped": 1, "correct": 2}
CONTRIBUTION = {"incorrect": (7, 6, 4, 3), "correct": (4, 3, 2, 1)}


class InsufficientExercises(ValueError):
    def __init__(self, mode, available, required):
        label = "Dialog" if mode == "dialogue" else mode.title()
        super().__init__(f"{label} has {available} eligible exercises for {required} slots. "
                         "You can adjust the settings and try Next Day again.")


def practice_evidence(days, mode, exercises):
    """Track the latest resolved result and all curriculum covered by grading."""
    latest, covered = {}, set()
    for day in days:
        for exercise_id in day["tasks"][mode]:
            status = day["records"].get(exercise_id, {}).get("status")
            if status in REVIEW_ORDER:
                latest[exercise_id] = (status, day["number"])
                if status in CONTRIBUTION:
                    covered.update(exercises[exercise_id].curr_tag)
    return latest, covered


def review_priority(exercise, result, day_number, weak_tags, weakness_map):
    status, last_day = result
    annotations = weakness_map["exercises"].get(exercise.id, ())
    matches_weakness = not weak_tags.isdisjoint(annotations) or any(
        not weak_tags.isdisjoint(weakness_map["curriculum"][tag]) for tag in exercise.curr_tag
    )
    age = min(day_number - last_day, 3)
    priority = last_day if status == "skipped" else CONTRIBUTION[status][age]
    return REVIEW_ORDER[status], not matches_weakness, -priority, exercise.id


def review_quota(settings):
    old, new = (Fraction(str(settings.old_new_ratio[key])) for key in ("old", "new"))
    count = settings.questions_per_module
    return count - count * new // (old + new)


def unseen_live(exercises, mode, level, seen):
    return [exercise for exercise in exercises.values()
            if exercise.mode == mode and exercise.level == level
            and exercise.source == "live" and exercise.id not in seen]


def plan_next_day(history, current, exercises, level, weak_tags, weakness_map, settings, *,
                  generated=(), shuffle_slots=shuffle):
    """Return all three validated queues. Inputs are left intact if any queue is short."""
    count = settings.questions_per_module
    target_review = review_quota(settings)
    weak_tags = set(weak_tags)
    day_number = current["number"]
    days = [*history, current]
    tasks, plan = {}, {}

    for mode in MODES:
        latest, covered = practice_evidence(days, mode, exercises)
        reviews = sorted(
            (exercises[exercise_id] for exercise_id in latest),
            key=lambda exercise: review_priority(
                exercise, latest[exercise.id], day_number, weak_tags, weakness_map
            ),
        )[:target_review]
        candidates = sorted(
            (exercise for exercise in exercises.values()
             if exercise.mode == mode and exercise.level == level
             and exercise.source == "curated" and exercise.id not in latest),
            key=lambda exercise: (covered.issuperset(exercise.curr_tag), exercise.id),
        )
        live = unseen_live(exercises, mode, level, latest)
        live.extend(exercise for exercise in generated if exercise.mode == mode)
        additions = [*live, *candidates][:count - len(reviews)]
        ids = [exercise.id for exercise in (*reviews, *additions)]
        if len(set(ids)) != count:
            raise InsufficientExercises(mode, len(set(ids)), count)
        if reviews and additions:
            slots = [False] * len(reviews) + [True] * len(additions)
            shuffle_slots(slots)
            review_ids = iter(exercise.id for exercise in reviews)
            new_ids = iter(exercise.id for exercise in additions)
            ids = [next(new_ids if is_new else review_ids) for is_new in slots]
        tasks[mode] = ids
        plan[mode] = {
            "old": len(reviews), "new": len(additions), "target_old": target_review,
            "new_ids": [exercise.id for exercise in additions],
        }

    return empty_day(day_number + 1, tasks, plan, settings.snapshot())
