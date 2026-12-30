"""Regression tests for the offline v0.4 planner and its review ordering."""

from random import Random
import unittest

from .agent_core import Exercise, MODES, empty_day
from .day_planner import plan_next_day, practice_evidence, review_priority
from .settings import TestSettings as PlannerSettings


def record(status):
    return {"status": status, "attempts": []}


class DayPlannerTest(unittest.TestCase):
    def test_latest_result_and_all_graded_coverage(self):
        exercises = {
            "seen": Exercise("", (), "", "", "seen", "grammar", curr_tag=("seen-tag",)),
            "new": Exercise("", (), "", "", "new", "grammar", curr_tag=("new-tag",)),
        }
        past = empty_day(4, {"grammar": ["seen"]}, {})
        past["records"]["seen"] = record("incorrect")
        current = empty_day(5, {"grammar": ["seen", "new"]}, {})
        current["records"] = {"seen": record("unseen"), "new": record("skipped")}
        latest, coverage = practice_evidence([past, current], "grammar", exercises)
        self.assertEqual(latest, {"seen": ("incorrect", 4), "new": ("skipped", 5)})
        self.assertEqual(coverage, {"seen-tag"})
        current["records"]["seen"] = record("correct")
        latest, _ = practice_evidence([past, current], "grammar", exercises)
        self.assertEqual(latest["seen"], ("correct", 5))

    def test_review_groups_weakness_recency_and_id_tie_break(self):
        rows = [
            ("correct", "correct", 7, True),
            ("skip-old", "skipped", 5, False),
            ("recent", "incorrect", 7, False),
            ("b-tie", "incorrect", 6, True),
            ("skip-new", "skipped", 7, True),
            ("skip-unmatched", "skipped", 7, False),
            ("weak-old", "incorrect", 4, True),
            ("a-tie", "incorrect", 6, True),
        ]
        index = {
            "curriculum": {"weak": ["Dative Case"], "other": ["Articles"]},
            "exercises": {"skip-old": ["Dative Case"]},
        }

        def key(row):
            exercise_id, status, day, weak = row
            tag = "weak" if weak else "other"
            exercise = Exercise("", (), "", "", exercise_id, "grammar", curr_tag=(tag,))
            return review_priority(exercise, (status, day), 7, {"Dative Case"}, index)

        self.assertEqual([row[0] for row in sorted(rows, key=key)], [
            "a-tie", "b-tie", "weak-old", "recent", "skip-new", "skip-old", "skip-unmatched", "correct",
        ])

    def test_review_shortfall_releases_slots_to_new_and_mixes_items(self):
        exercises = {}
        tasks = {mode: [f"{mode}-0"] for mode in MODES}
        current = empty_day(1, tasks, {})
        for mode in MODES:
            current["records"][f"{mode}-0"] = record("skipped")
            for number in range(5):
                exercise_id = f"{mode}-{number}"
                exercises[exercise_id] = Exercise(
                    "", (), "", "", exercise_id, mode, curr_tag=("topic",)
                )

        settings = PlannerSettings(5, old_new_ratio={"old": 1, "new": 1})
        mapping = {"curriculum": {"topic": []}, "exercises": {}}
        draft = plan_next_day([], current, exercises, "A1", [], mapping, settings,
                              shuffle_slots=Random(4).shuffle)
        for mode, ids in draft["tasks"].items():
            classification = draft["plan"][mode]
            self.assertEqual(classification["target_old"], 3)
            self.assertEqual((classification["old"], classification["new"]), (1, 4))
            self.assertCountEqual(ids, [f"{mode}-{i}" for i in range(5)])
        self.assertEqual(current["number"], 1)
        self.assertEqual(current["tasks"], tasks)


if __name__ == "__main__":
    unittest.main()
