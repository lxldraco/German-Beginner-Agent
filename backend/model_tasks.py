"""Model prompts and validators for new exercises and Dialog grading."""

import asyncio
from dataclasses import dataclass
import unicodedata

from .agent_core import COMMANDS, MODES, Exercise, normalize_practice_answer
from .day_planner import InsufficientExercises, plan_next_day, practice_evidence, review_quota, unseen_live
from .demo_data import load_json
from .live_model import INVALID_RESPONSE, ModelError

CURRICULUM_FILES = {
    "vocabulary": ("Vocabulary", "topics"),
    "dialogue": ("Dialog", "scenarios"),
    "grammar": ("Grammar", "grammar_points"),
}
GENERATION_BATCH = 12

GENERATION_PROMPT = """
Create new German exercises for the requested module, level and count. Start with uncovered
curriculum targets, choosing distinct primary targets where possible, then use covered targets in
curriculum order. Use the supplied objectives and examples as guidance and give fresh, distinct
prompts. A1 uses familiar situations, explicit cues and short answers. A2 can add a predictable
detail, follow-up, or linked response. Use a concise prompt, a helpful hint without the answer,
and a short explanation. Write directions, scenarios, meaning cues, hints, and explanations in
English. Use standard German for practice sentences, words being studied, and accepted answers.
Keep German examples in hints and explanations embedded in English prose. Give 1–8 distinct
answers, most natural first, at most 180 characters each. For Vocabulary return exactly one
curr_tag. For Dialog and Grammar return one to three. Every tag must come from targets.
Return {"exercises":[{"mode":"<requested mode>","level":"<requested level>","source":"live",
"curr_tag":["..."],"prompt":"...","answers":["..."],"hint":"...","explanation":"..."}]}.
Leave exercise IDs to the caller.
"""

DIALOG_PROMPT = """
Grade one Dialog submission against the task. Accept natural alternatives that fulfill the speech
act, content, register and explicit requirements. For a blank, insert the answer into the prompt
and check the resulting sentence. For a transformation, check the required construction and
supplied words. Check standard German sentence openings, noun capitalization and formal Sie,
Ihnen and Ihr. Allow equivalent whitespace, terminal . ! ?, umlaut keyboard spellings and ß/ss
while preserving case. Reject clear grammar, capitalization and task errors. Return uncertain
if the prompt or provided evidence prevents a decision. Write the reason in English and quote
German where useful. Return only
{"verdict":"accepted|rejected|uncertain","reason":"a short specific reason"}.
"""


def load_curricula(root):
    path = root / "LLM_Rules" / "Curriculum"
    curricula = {mode: load_json(path / f"{name}_Curriculum.json")[key]
                 for mode, (name, key) in CURRICULUM_FILES.items()}
    by_id = {row["id"]: row for rows in curricula.values() for row in rows}

    def supporting_topics(ids):
        return [{"id": tag, "title": by_id[tag]["title_en"], "level": by_id[tag]["level"]}
                for tag in ids]

    for row in curricula["dialogue"]:
        row["supporting_topics"] = supporting_topics(row["vocabulary_topic_ids"] + row["grammar_point_ids"])
    for row in curricula["grammar"]:
        row["prerequisite_topics"] = supporting_topics(row["prerequisite_ids"])
    return curricula


def clean_text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError("Invalid text field")
    if any(unicodedata.name(character, "").startswith(
            ("CJK UNIFIED IDEOGRAPH-", "CJK COMPATIBILITY IDEOGRAPH-"))
            for character in value):
        raise ValueError("Text must use English or German")
    return value.strip()


def validate_exercise(row, mode, level, allowed_tags, id_rules, excluded):
    data_mode = "dialog" if mode == "dialogue" else mode
    if (not isinstance(row, dict) or row.get("mode") != data_mode
            or row.get("level") != level or row.get("source") != "live"):
        raise ValueError("Wrong exercise module, level or source")
    tags, answers = row.get("curr_tag"), row.get("answers")
    max_tags = 1 if mode == "vocabulary" else 3
    if (not isinstance(tags, list) or not 1 <= len(tags) <= max_tags
            or any(not isinstance(tag, str) or tag not in allowed_tags for tag in tags)
            or len(set(tags)) != len(tags)):
        raise ValueError("Invalid curriculum tags")
    if not isinstance(answers, list) or not 1 <= len(answers) <= 8:
        raise ValueError("Invalid answer count")
    answers = tuple(clean_text(answer, 180) for answer in answers)
    normalized = [normalize_practice_answer(answer) for answer in answers]
    if (len(set(normalized)) != len(answers) or any(
            not answer or answer.casefold() in COMMANDS | {"dialog"} for answer in normalized)):
        raise ValueError("Invalid or duplicated answer")
    prompt = clean_text(row.get("prompt"), 350)
    exercise_id = id_rules.exercise_id(data_mode, prompt)
    if exercise_id in excluded:
        raise ValueError("Duplicate exercise")
    return Exercise(prompt=prompt, answers=answers, hint=clean_text(row.get("hint"), 300),
                    explanation=clean_text(row.get("explanation"), 600), id=exercise_id,
                    mode=mode, level=level, source="live", curr_tag=tuple(tags))


async def generate_for_mode(model, mode, level, count, covered, catalogue, curriculum, id_rules):
    data_mode = "dialog" if mode == "dialogue" else mode
    targets = [row for row in curriculum if row["level"] == level]
    allowed_tags = {row["id"] for row in targets}
    remaining_targets = {row["id"] for row in targets if row["id"] not in covered}
    excluded = set(catalogue)
    prompts = [q.prompt for q in catalogue.values() if q.mode == mode and q.level == level]
    accepted, notice = [], ""
    for offset in range(0, count, GENERATION_BATCH):
        amount = min(GENERATION_BATCH, count - offset)
        ordered_targets = sorted(targets, key=lambda row: row["id"] not in remaining_targets)
        try:
            result = await model.request(GENERATION_PROMPT, {
                "mode": data_mode, "level": level, "count": amount, "targets": ordered_targets,
                "uncovered": [row["id"] for row in ordered_targets if row["id"] in remaining_targets],
                "excluded_prompts": prompts[-100:],
            }, tokens=6500)
            rows = result.get("exercises")
            if not isinstance(rows, list):
                raise ModelError(INVALID_RESPONSE)
        except ModelError as error:
            notice = str(error)
            break
        accepted_batch = 0
        for row in rows[:GENERATION_BATCH * 2]:
            if accepted_batch == amount:
                break
            try:
                exercise = validate_exercise(row, mode, level, allowed_tags, id_rules, excluded)
            except ValueError:
                continue
            accepted.append(exercise)
            accepted_batch += 1
            excluded.add(exercise.id)
            prompts.append(exercise.prompt)
            remaining_targets.difference_update(exercise.curr_tag)
    if len(accepted) < count and not notice:
        notice = "The model returned fewer usable exercises than requested."
    return accepted, notice


@dataclass(frozen=True)
class PlannedDay:
    day: dict
    generated: tuple
    notices: tuple


async def generate_next_day(model, history, snapshot, catalogue, level, weak_tags,
                            weakness_map, settings, curricula, id_rules):
    target_review = review_quota(settings)
    jobs = []
    for mode in MODES:
        latest, covered = practice_evidence([*history, snapshot], mode, catalogue)
        count = settings.questions_per_module - min(target_review, len(latest))
        count = max(0, count - len(unseen_live(catalogue, mode, level, latest)))
        jobs.append(generate_for_mode(model, mode, level, count, covered, catalogue, curricula[mode], id_rules))
    results = await asyncio.gather(*jobs)
    generated = tuple(item for exercises, _ in results for item in exercises)
    notices = tuple(dict.fromkeys(notice for _, notice in results if notice))
    try:
        draft = plan_next_day(history, snapshot, catalogue, level, weak_tags, weakness_map, settings,
                              generated=generated)
    except InsufficientExercises as error:
        if notices:
            raise ModelError(" ".join((*notices, str(error)))) from None
        raise
    return PlannedDay(draft, generated, notices)


async def grade_dialog(model, exercise, answer, curriculum):
    result = await model.request(DIALOG_PROMPT, {
        "prompt": exercise.prompt, "level": exercise.level, "answers": exercise.answers,
        "explanation": exercise.explanation, "curr_tag": exercise.curr_tag,
        "curriculum": [row for row in curriculum if row["id"] in exercise.curr_tag],
        "learner_answer": answer,
    }, tokens=350)
    try:
        reason = clean_text(result.get("reason"), 600)
    except ValueError:
        raise ModelError(INVALID_RESPONSE) from None
    verdict = result.get("verdict")
    if verdict == "uncertain":
        raise ModelError("The model could not decide whether the answer fits the task.")
    if verdict not in ("accepted", "rejected"):
        raise ModelError(INVALID_RESPONSE)
    return verdict == "accepted", reason
