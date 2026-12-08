"""Prepare learner evidence and validate the model's analysis before publication."""

from collections import Counter
import re

from .agent_core import MODES, normalize_practice_answer
from .live_model import INVALID_RESPONSE, ModelError
from .model_tasks import clean_text

WEAK_TAGS = (
    "Word Recall", "Noun Gender", "Plural Forms", "Spelling", "Word Choice",
    "Question Formation", "Context Comprehension", "Response Appropriateness",
    "Everyday Expressions", "Formal vs. Informal", "Articles", "Accusative Case",
    "Dative Case", "Genitive Case", "Verb Conjugation", "Word Order",
    "Prepositions", "Negation", "Verb Tenses",
)
STATUSES = ("supported", "partly_supported", "divergent", "insufficient_evidence")
ANALYSIS_PROMPT = """
Analyze German practice from the supplied records. Only recent_errors can support weakness
labels. For Vocabulary compare the actual answer to accepted answers and the exact task first.
A missing noun capital in an otherwise correct answer supports Spelling. A wrong gender-marking
article can support Noun Gender. Curriculum candidates are supporting context, not evidence.
For Dialog and Grammar verify any suggested label using the actual response. Report a label only
for a recurring mistake supported by at least two distinct error encounter references.
Count a repeated encounter on a different day separately. Omit unsupported labels.
Write an English Markdown persona with an overview paragraph and three clearly labeled bullets
in this order: Vocabulary, Dialog, Grammar. Aim for 350–450 words when evidence permits.
Use the full-history counts, recent examples and recovery records. Distinguish original answers
from reference answers. A skip does not demonstrate an error and may be involuntary. Opening
a hint does not prove reliance, feedback use or speed. Limit claims when evidence is sparse.
Compare evidence with the supplied preset Weakness and Persona. Write concise findings in English,
quoting German examples where useful.
Available comparison statuses: supported, partly_supported, divergent, insufficient_evidence.
Return only {"weakness_evidence":[{"tag":"Spelling","references":["day:exercise_id", "..."]}],
"persona":"Markdown", "overall_status":"...", "comparison":[
{"category":"Weakness","claim":"...","status":"...","evidence":"..."},
{"category":"Persona","claim":"...","status":"...","evidence":"..."}]}.
"""


def prepare_analysis(agent, weakness_map):
    days = {day["number"]: day for day in [*agent.learning["history"], agent.day]}
    initial = agent.profile["initial"]
    errors, modules, exercise_ids = [], {}, set()

    for mode in MODES:
        counts = Counter()
        by_day = {}
        examples, recovery, previous = [], [], {}
        for position, row in enumerate(agent.practice_history(mode)):
            status = row["correctness"]
            if status == "unseen":
                continue
            day, exercise_id = row["day"], row["id"]
            exercise = agent.bank.items[exercise_id]
            counts[status] += 1
            by_day.setdefault(day, Counter())[status] += 1
            if row["hint_check"]:
                counts["hints_opened"] += 1
                by_day[day]["hints_opened"] += 1
            record = days[day]["records"][exercise_id]
            event = {**row, "reference": f"{day}:{exercise_id}"}
            if status == "incorrect":
                if mode == "vocabulary":
                    answer = normalize_practice_answer(row["answer"])
                    if any(answer.casefold() == (normalized := normalize_practice_answer(ref)).casefold()
                           and answer != normalized for ref in exercise.answers):
                        event["observed_difference"] = "Capitalization differs from an accepted answer."
                errors.append((mode, record.get("submission_order"), position, event))
            else:
                examples.append(event)
            if status == "correct" and previous.get(exercise_id, {}).get("correctness") == "incorrect":
                recovery.append({"earlier": previous[exercise_id], "later": event})
            if status in ("correct", "incorrect"):
                previous[exercise_id] = event

        examples.sort(key=lambda row: row["day"], reverse=True)
        recovery.sort(key=lambda pair: pair["later"]["day"], reverse=True)
        recent_examples, recent_recovery = examples[:16], recovery[:8]
        exercise_ids.update(row["id"] for row in recent_examples)
        exercise_ids.update(pair["later"]["id"] for pair in recent_recovery)
        live_hints = [qid for qid in agent.day.get("viewed_hints", ())
                      if agent.bank.items[qid].mode == mode]
        exercise_ids.update(live_hints)
        modules[mode] = {
            "counts": dict(counts), "by_day": by_day, "recent_correct_or_skipped": recent_examples,
            "repeat_recoveries": recent_recovery, "hint_only_open_day": live_hints,
        }

    errors.sort(key=lambda item: (-item[3]["day"], -(item[1] or -1), MODES.index(item[0]), item[2]))
    recent_errors = [item[3] for item in errors[:50]]
    recency_note = ""
    if len(errors) > 50 and errors[49][3]["day"] == errors[50][3]["day"] and errors[50][1] is None:
        recency_note = ("Some same-day records have no timestamp. At the 50-error cutoff, "
                        "ties use Vocabulary, Dialog, then Grammar order.")
    exercise_ids.update(row["id"] for row in recent_errors)
    items = {}
    for exercise_id in sorted(exercise_ids):
        item = agent.bank.items[exercise_id]
        labels = set(weakness_map["exercises"].get(exercise_id, ()))
        for tag in item.curr_tag:
            labels.update(weakness_map["curriculum"].get(tag, ()))
        items[exercise_id] = {
            "mode": item.mode, "level": item.level, "curr_tag": item.curr_tag, "prompt": item.prompt,
            "accepted_answers": item.answers, "explanation": item.explanation,
            "curriculum_candidates": sorted(labels),
        }
    return {
        "learner": initial["id"], "level": initial["level"], "day": agent.day["number"],
        "allowed_weak_tags": WEAK_TAGS, "recent_errors": recent_errors, "recency_note": recency_note,
        "modules": modules, "exercises": items,
        "preset": {"weak_tag": initial["weak_tag"], "persona": initial["persona"]},
    }


def validate_analysis(result, payload):
    evidence = result.get("weakness_evidence")
    comparison = result.get("comparison")
    overall = result.get("overall_status")
    if (not isinstance(evidence, list) or len(evidence) > len(WEAK_TAGS)
            or not isinstance(comparison, list) or not 1 <= len(comparison) <= 12
            or overall not in STATUSES):
        raise ValueError("Invalid analysis structure")
    persona = clean_text(result.get("persona"), 4200)
    headings = [re.search(rf"(?m)^\s*[-*]\s+\**{label}\b", persona)
                for label in ("Vocabulary", "Dialog", "Grammar")]
    if not all(headings) or [match.start() for match in headings] != sorted(match.start() for match in headings):
        raise ValueError("Missing or out-of-order persona sections")

    recency = {row["reference"]: position for position, row in enumerate(payload["recent_errors"])}
    counts = {}
    for item in evidence:
        if not isinstance(item, dict):
            raise ValueError("Invalid weakness finding")
        tag, references = item.get("tag"), item.get("references")
        if (tag not in WEAK_TAGS or tag in counts or not isinstance(references, list)
                or any(not isinstance(ref, str) or ref not in recency for ref in references)
                or len(references) != len(set(references)) or len(references) < 2):
            raise ValueError("Invalid or unsupported weakness finding")
        counts[tag] = (-len(references), min(recency[ref] for ref in references), WEAK_TAGS.index(tag))

    findings = []
    for finding in comparison:
        if (not isinstance(finding, dict) or finding.get("category") not in ("Weakness", "Persona")
                or finding.get("status") not in STATUSES):
            raise ValueError("Invalid comparison finding")
        findings.append({
            "category": finding["category"], "status": finding["status"],
            "claim": clean_text(finding.get("claim"), 450),
            "evidence": clean_text(finding.get("evidence"), 650),
        })
    if {finding["category"] for finding in findings} != {"Weakness", "Persona"}:
        raise ValueError("Comparison must cover Weakness and Persona")

    return {"weak_tag": sorted(counts, key=counts.__getitem__)[:5], "persona": persona,
            "overall_status": overall, "comparison": findings, "recency_note": payload["recency_note"]}


async def analyze_learner(model, payload):
    result = await model.request(ANALYSIS_PROMPT, payload, tokens=2600)
    try:
        return validate_analysis(result, payload)
    except ValueError:
        raise ModelError(INVALID_RESPONSE) from None
