"""Prepare learner evidence and validate the model's analysis before publication."""

from collections import Counter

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
Write the English persona in four plain text fields, without headings or bullet markers.
Aim for 350–450 words in total when evidence permits.
Use the full-history counts, recent examples and recovery records. Distinguish original answers
from reference answers. A skip does not demonstrate an error and may be involuntary. Opening
a hint does not prove reliance, feedback use or speed. Limit claims when evidence is sparse.
Compare evidence with the supplied preset Weakness and Persona. Write concise findings in English,
quoting German examples where useful.
Use each weakness tag at most once. Select up to five. Give 2–5 distinct reference values
from recent_errors per tag, for example E1 and E3. Never use an exercise ID as a reference.
Use an empty weakness_evidence list if no label qualifies. Keep each claim and its evidence
to one or two short sentences. Do not include internal reference codes in the prose.
"""


def analysis_schema(payload):
    """Constrain the model to this learner's error references and the fields the UI renders."""
    def record(**fields):
        return {"type": "object", "properties": fields, "required": list(fields),
                "additionalProperties": False}

    text = {"type": "string"}
    status = {"type": "string", "enum": list(STATUSES)}
    finding = record(claim=text, status=status, evidence=text)
    refs = [row["reference"] for row in payload["recent_errors"]]
    evidence = record(tag={"type": "string", "enum": list(WEAK_TAGS)},
                      references={"type": "array", "minItems": 2, "maxItems": 5,
                                  "items": {"type": "string", "enum": refs} if refs else text})
    return record(
        weakness_evidence={"type": "array", "items": evidence, "maxItems": 5 if len(refs) >= 2 else 0},
        persona=record(overview=text, vocabulary=text, dialog=text, grammar=text),
        overall_status=status,
        comparison=record(weakness=finding, persona=finding),
    )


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
    recent_errors = [dict(item[3], reference=f"E{i}") for i, item in enumerate(errors[:50], 1)]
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
            or not isinstance(comparison, dict) or set(comparison) != {"weakness", "persona"}
            or overall not in STATUSES):
        raise ValueError("Invalid analysis structure")
    sections = result.get("persona")
    if not isinstance(sections, dict):
        raise ValueError("Invalid persona")
    overview = clean_text(sections.get("overview"), 4200)
    bullets = [f"- {label}: {clean_text(sections.get(label.lower()), 4200)}"
               for label in ("Vocabulary", "Dialog", "Grammar")]
    persona = clean_text(overview + "\n\n" + "\n".join(bullets), 4200)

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
    for category in ("Weakness", "Persona"):
        finding = comparison[category.lower()]
        if not isinstance(finding, dict) or finding.get("status") not in STATUSES:
            raise ValueError("Invalid comparison finding")
        findings.append({
            "category": category, "status": finding["status"],
            "claim": clean_text(finding.get("claim"), 450),
            "evidence": clean_text(finding.get("evidence"), 650),
        })

    return {"weak_tag": sorted(counts, key=counts.__getitem__)[:5], "persona": persona,
            "overall_status": overall, "comparison": findings, "recency_note": payload["recency_note"]}


async def analyze_learner(model, payload):
    result = await model.request(ANALYSIS_PROMPT, payload, tokens=2600, schema=analysis_schema(payload))
    try:
        return validate_analysis(result, payload)
    except ValueError:
        raise ModelError(INVALID_RESPONSE) from None
