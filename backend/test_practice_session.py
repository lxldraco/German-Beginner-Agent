"""Exercise the Streamlit-to-Agent Core boundary without a browser or API key."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from .agent_core import normalize_practice_answer
from .demo_data import DATA_ROOT, ExerciseIdRules, load_curated, load_json
from .practice_session import PracticeSession


class PracticeSessionTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict("os.environ", {"OPENAI_API_KEY": ""})
        env.start()
        self.addCleanup(env.stop)
        self.session = PracticeSession()

    def send(self, name, mode=None, **data):
        view = self.session.view()
        context = {"userId": view["activeUser"], "day": view["day"]}
        if mode:
            context.update(module=mode, questionId=view["modules"][mode]["question"]["id"])
        event = {"requestId": view["requestId"] + 1, "name": name, "payload": {**context, **data}}
        self.session.receive(event)
        return event

    def assert_progress(self, expected):
        self.assertEqual(
            [x["completed"] for x in self.session.view()["modules"].values()], expected
        )

    def test_curated_ids_follow_the_rules(self):
        path = DATA_ROOT / "Agent_Core_Rules" / "Exercise_ID_Rules.json"
        rules = ExerciseIdRules(path)
        for example in load_json(path)["examples"]:
            self.assertEqual(rules.exercise_id(example["mode"], example["input"]), example["id"])
        self.assertEqual(len(load_curated(DATA_ROOT)), 388)

    def test_initial_plans_and_cumulative_accuracy(self):
        view = self.session.view()
        self.assertEqual([u["name"] for u in view["users"]], ["Alex", "Sam"])
        self.assertEqual((view["activeUser"], view["day"]), ("alex", 4))
        self.assert_progress([18, 20, 20])
        self.assertEqual([m["quantity"] for m in view["modules"].values()], [20, 20, 20])
        self.assertEqual(list(view["user"]["accuracy"].values()), [70.2, 75.4, 56.1])
        vocabulary = view["modules"]["vocabulary"]["question"]
        self.assertEqual(vocabulary["id"], "voc_3bc08a2a490d0574")
        self.assertFalse(vocabulary["isNew"])
        self.assertNotIn("answers", vocabulary)
        self.send("change_user", targetUserId="sam")
        view = self.session.view()
        self.assertEqual((view["day"], view["user"]["level"]), (7, "A2"))
        self.assert_progress([20, 19, 19])
        self.assertEqual([m["quantity"] for m in view["modules"].values()], [20, 20, 20])
        self.assertEqual(list(view["user"]["accuracy"].values()), [89.2, 87.3, 77.5])
        self.assertTrue(view["modules"]["dialogue"]["question"]["isNew"])

    def test_sam_christmas_dialog_accepts_both_references_locally(self):
        answers = ["Leider muss ich arbeiten.", "Ich kann nicht, ich muss arbeiten."]
        for answer in answers:
            with self.subTest(answer=answer):
                self.session = PracticeSession()
                self.send("change_user", targetUserId="sam")
                question = self.session.question("dialogue")
                self.assertIn("Kommst du zur Weihnachtsfeier?", question.prompt)
                self.assertEqual(list(question.answers), answers)
                self.send("check_answer", "dialogue", answer=answer)
                self.assertTrue(self.session.view()["modules"]["dialogue"]["feedback"]["correct"])

    def test_answers_and_skips_update_live_progress_once(self):
        self.send("change_user", targetUserId="sam")
        event = self.send("check_answer", "dialogue", answer="  Leider muss ich arbeiten!  ")
        self.session.receive(event)
        self.send("check_answer", "dialogue", answer="already graded")
        self.send("skip_question", "grammar")
        self.assert_progress([20, 20, 20])
        view = self.session.view()
        feedback = view["modules"]["dialogue"]["feedback"]
        self.assertTrue(feedback["correct"])
        self.assertEqual(feedback["answer"], "  Leider muss ich arbeiten!  ")
        self.assertIsNone(view["modules"]["grammar"]["feedback"])
        self.send("next_question", "dialogue")
        self.assertIsNone(self.session.view()["modules"]["dialogue"]["question"])

    def test_allowed_normalization_preserves_case_and_internal_punctuation(self):
        examples = (
            ("  Können\tSie helfen ?!  ", "Koennen Sie helfen"),
            ("A\u0308pfel", "Aepfel"),
            ("ÜBER", "UEBER"),
            ("Größe", "Groesse"),
        )
        for original, equivalent in examples:
            with self.subTest(original=original):
                self.assertEqual(normalize_practice_answer(original), normalize_practice_answer(equivalent))
        for expected, different in (
            ("Fenster", "fenster"), ("Sie", "sie"), ("Äpfel", "aepfel"),
            ("über", "UEBER"), ("Ja, bitte!", "Ja bitte"), ("Straße", "Strase"),
        ):
            with self.subTest(expected=expected):
                self.assertNotEqual(normalize_practice_answer(expected), normalize_practice_answer(different))

    def test_wrong_case_counts_once_and_preserves_original_answer(self):
        question_id = self.session.question("vocabulary").id
        self.send("check_answer", "vocabulary", answer="  fenster ")
        self.send("check_answer", "vocabulary", answer="Fenster")
        self.assertFalse(self.session.view()["modules"]["vocabulary"]["feedback"]["correct"])
        self.assert_progress([19, 20, 20])
        history = list(self.session.learner.agent.practice_history("vocabulary"))
        records = [row for row in history if row["id"] == question_id and row["day"] == 4]
        self.assertEqual(records, [{
            "id": question_id, "day": 4, "correctness": "incorrect",
            "answer": "  fenster ", "hint_check": False,
        }])
        self.assertEqual(self.session.view()["user"]["accuracy"]["vocabulary"], 69.0)

    def test_hint_without_submission_is_archived_as_skip(self):
        agent = self.session.learner.agent
        question_id = self.session.question("vocabulary").id
        untouched_id = agent.day["tasks"]["vocabulary"][-1]
        self.assertNotEqual(question_id, untouched_id)
        expected_accuracy = self.session.view()["user"]["accuracy"]["vocabulary"]
        event = self.send("show_hint", "vocabulary")
        self.session.receive(event)
        self.send("show_hint", "vocabulary")
        self.assertEqual(agent.day["viewed_hints"], [question_id])
        self.assert_progress([18, 20, 20])
        self.assertEqual(agent.day["records"][question_id]["status"], "unseen")
        self.assertEqual(self.session.view()["user"]["accuracy"]["vocabulary"], expected_accuracy)
        self.send("next_day")
        self.assertEqual(self.session.view()["day"], 5)
        self.assertEqual(self.session.view()["user"]["accuracy"]["vocabulary"], expected_accuracy)
        archived = {r["id"]: r for r in agent.practice_history("vocabulary") if r["day"] == 4}
        self.assertEqual(archived[question_id], {
            "id": question_id, "day": 4, "correctness": "skipped", "answer": "", "hint_check": True,
        })
        self.assertEqual(archived[untouched_id], {
            "id": untouched_id, "day": 4, "correctness": "unseen", "answer": "", "hint_check": False,
        })

    def test_hint_with_answer_stays_on_the_resolved_record(self):
        self.send("show_hint", "vocabulary")
        self.send("check_answer", "vocabulary", answer="Fenster")
        record = self.session.learner.agent.day["records"][self.session.question("vocabulary").id]
        self.assertTrue(record["hint_check"])
        self.assertEqual(record["status"], "correct")

    def test_dialog_outside_list_remains_ungraded_until_skipped(self):
        self.send("change_user", targetUserId="sam")
        answer = "  etwas anderes "
        self.send("check_answer", "dialogue", answer=answer)
        self.send("check_answer", "dialogue", answer="Ich kann nicht, ich muss arbeiten.")
        self.assert_progress([20, 19, 19])
        module = self.session.view()["modules"]["dialogue"]
        self.assertEqual(module["pendingAnswer"], answer)
        self.assertIsNone(module["feedback"])
        self.send("skip_question", "dialogue")
        self.assert_progress([20, 20, 19])
        agent = self.session.learner.agent
        record = next(r for r in agent.practice_history("dialogue")
                      if r["id"] == module["question"]["id"] and r["day"] == 7)
        self.assertEqual(record["correctness"], "skipped")
        self.assertEqual(record["answer"], "")

    def test_next_day_archives_ungraded_dialog_with_hint(self):
        self.send("change_user", targetUserId="sam")
        question_id = self.session.question("dialogue").id
        self.send("show_hint", "dialogue")
        self.send("check_answer", "dialogue", answer="etwas anderes")
        accuracy = self.session.view()["user"]["accuracy"]["dialogue"]
        self.send("next_day")
        self.assertEqual(self.session.view()["day"], 8)
        self.assertEqual(self.session.view()["user"]["accuracy"]["dialogue"], accuracy)
        agent = self.session.learner.agent
        record = next(r for r in agent.practice_history("dialogue")
                      if r["id"] == question_id and r["day"] == 7)
        self.assertEqual(record["correctness"], "skipped")
        self.assertTrue(record["hint_check"])
        self.assertEqual(record["answer"], "")

    def test_live_progress_stays_in_memory_and_survives_switching(self):
        with patch("backend.storage.write_json", side_effect=AssertionError("Unexpected disk write")):
            self.session = PracticeSession()
            self.send("check_answer", "vocabulary", answer="Fenster")
            self.assert_progress([19, 20, 20])
            self.assertTrue(self.session.view()["modules"]["vocabulary"]["feedback"]["correct"])
            self.send("change_user", targetUserId="sam")
            self.assert_progress([20, 19, 19])
            self.send("change_user", targetUserId="alex")
            self.assert_progress([19, 20, 20])
            self.send("next_question", "vocabulary")
            self.assertIn("Wir gehen heute", self.session.view()["modules"]["vocabulary"]["question"]["prompt"])
            self.session = PracticeSession()
            self.assert_progress([18, 20, 20])

    def test_confirmed_next_day_settings_are_shared_in_this_session(self):
        self.send("confirm_settings", quantity=4, newRatio=0)
        self.send("next_day")
        view = self.session.view()
        self.assertEqual(view["day"], 5)
        self.assertEqual(view["modules"]["vocabulary"]["quantity"], 4)
        self.assertEqual(view["modules"]["vocabulary"]["review"], 100)
        self.assertIsNone(view["totalAccuracy"])
        self.send("change_user", targetUserId="sam")
        view = self.session.view()
        self.assertEqual(view["day"], 7)
        self.assertEqual(view["modules"]["vocabulary"]["quantity"], 20)
        self.assertEqual(view["settings"]["confirmed"], {"quantity": 4, "newRatio": 0})
        self.send("change_user", targetUserId="alex")
        self.assertEqual(self.session.view()["day"], 5)

    def test_reset_cancel_restores_unconfirmed_draft_and_keeps_confirmed_next_day_settings(self):
        self.send("change_user", targetUserId="sam")
        self.send("confirm_settings", quantity=4, newRatio=25)
        draft = {"quantity": 6, "newRatio": 70}
        self.send("draft_settings", settingsDraft=draft)
        self.send("reset_settings")
        view = self.session.view()
        self.assertEqual(view["settings"]["draft"], {"quantity": 20, "newRatio": 50})
        self.assertEqual(view["settings"]["confirmed"], {"quantity": 4, "newRatio": 25})
        self.assertTrue(view["settings"]["resetOpen"])
        self.send("cancel_reset_settings")
        view = self.session.view()
        self.assertFalse(view["settings"]["resetOpen"])
        self.assertEqual(view["settings"]["draft"], draft)
        self.assertIn("Click Confirm", view["status"])
        self.assertEqual((view["activeUser"], view["day"]), ("sam", 7))
        self.assert_progress([20, 19, 19])
        self.send("next_day")
        view = self.session.view()
        self.assertEqual(view["settings"]["draft"], draft)
        self.assertEqual(view["day"], 8)
        for module in view["modules"].values():
            self.assertEqual((module["quantity"], module["review"]), (4, 75))

    def test_reset_confirm_uses_defaults_for_next_day_and_preserves_active_progress(self):
        self.send("confirm_settings", quantity=4, newRatio=0)
        self.send("change_user", targetUserId="sam")
        self.send("reset_settings", settingsDraft={"quantity": 6, "newRatio": 65})
        self.send("confirm_reset_settings")
        view = self.session.view()
        self.assertEqual((view["activeUser"], view["day"]), ("sam", 7))
        self.assert_progress([20, 19, 19])
        self.assertEqual(view["settings"]["draft"], {"quantity": 20, "newRatio": 50})
        self.assertEqual(view["settings"]["confirmed"], view["settings"]["draft"])
        self.assertFalse(view["settings"]["resetOpen"])
        self.send("next_day")
        self.assertEqual(self.session.view()["day"], 8)
        for module in self.session.view()["modules"].values():
            self.assertEqual((module["quantity"], module["review"]), (20, 50))

    def test_reset_cancel_does_not_prompt_to_confirm_an_already_saved_draft(self):
        self.send("confirm_settings", quantity=4, newRatio=25)
        self.send("reset_settings")
        self.send("cancel_reset_settings")
        view = self.session.view()
        self.assertEqual(view["settings"]["draft"], view["settings"]["confirmed"])
        self.assertIn("last confirmed settings", view["status"])
        self.assertNotIn("Click Confirm", view["status"])

    def test_both_first_next_days_have_twenty_distinct_items_with_half_new_offline(self):
        with patch("backend.llm_adapter.LLMAdapter.request", side_effect=AssertionError("Model called")):
            for name, old_day in (("alex", 4), ("sam", 7)):
                with self.subTest(learner=name):
                    self.send("change_user", targetUserId=name)
                    agent = self.session.learner.agent
                    for mode in agent.day["tasks"]:
                        while question := self.session.question(mode):
                            self.send("check_answer", mode, answer=question.answers[0])
                            self.send("next_question", mode)
                    self.assert_progress([20, 20, 20])
                    self.send("next_day")
                    self.assertEqual(agent.day["number"], old_day + 1)
                    self.assertEqual([day["number"] for day in agent.learning["history"]],
                                     list(range(1, old_day + 1)))
                    for mode, ids in agent.day["tasks"].items():
                        seen = {row["id"] for row in agent.practice_history(mode)
                                if row["day"] <= old_day and row["correctness"] != "unseen"}
                        new_ids = set(agent.day["plan"][mode]["new_ids"])
                        self.assertEqual(len(ids), 20)
                        self.assertEqual(len(set(ids)), 20)
                        self.assertEqual(len(new_ids), 10)
                        self.assertEqual(set(ids) - new_ids, set(ids) & seen)
                        self.assertTrue(all(agent.bank.items[qid].mode == mode for qid in ids))
                        self.assertTrue(all(agent.bank.items[qid].level == agent.profile["initial"]["level"]
                                            for qid in new_ids))
                        self.assertEqual(self.session.view()["modules"][mode]["review"], 50)
                    self.assert_progress([0, 0, 0])
                    self.assertEqual(agent.day["records"], {})
            self.send("change_user", targetUserId="alex")
            self.assertEqual(self.session.view()["day"], 5)

    def test_one_module_shortage_preserves_direct_and_pending_progress_and_can_retry(self):
        self.send("change_user", targetUserId="sam")
        self.send("show_hint", "dialogue")
        self.send("check_answer", "dialogue", answer="etwas anderes")
        self.send("check_answer", "grammar", answer="Bussen")
        learner = self.session.learner
        agent = learner.agent
        referenced = {qid for day in [*agent.learning["history"], agent.day]
                      for qid in day["tasks"]["grammar"]}
        removed = {qid: q for qid, q in agent.bank.items.items()
                   if q.mode == "grammar" and q.level == "A2" and qid not in referenced}
        self.assertGreater(len(removed), 0)
        for qid in removed:
            del agent.bank.items[qid]
        before = deepcopy(agent.learning)
        before_settings = agent.settings
        before_modules = self.session.view()["modules"]
        self.send("next_day")
        self.assertEqual(agent.learning, before)
        self.assertIs(agent.settings, before_settings)
        self.assertEqual(self.session.view()["modules"], before_modules)
        self.assertIn("Grammar", self.session.view()["status"])
        self.assertEqual(self.session.view()["day"], 7)
        self.assertEqual(self.session.view()["modules"]["dialogue"]["pendingAnswer"], "etwas anderes")
        self.assertTrue(self.session.view()["modules"]["grammar"]["feedback"]["correct"])
        agent.bank.items.update(removed)
        self.send("next_day")
        self.assertEqual(self.session.view()["day"], 8)
        self.assertEqual(len(agent.learning["history"]), 7)
        self.assertEqual(learner.pending_dialog, {})
        self.assertEqual(learner.feedback, {})

    def test_stale_question_and_wrong_day_are_rejected(self):
        self.send("skip_question", "vocabulary", questionId="unknown")
        self.send("skip_question", "vocabulary", day=3)
        self.send("confirm_settings", quantity=500, newRatio=-1)
        view = self.session.view()
        self.assert_progress([18, 20, 20])
        self.assertEqual(view["settings"]["confirmed"], {"quantity": 20, "newRatio": 50})
        self.assertEqual(view["requestId"], 3)

    def test_explicit_config_precedes_sidebar_for_the_next_day(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text(json.dumps({"questions_per_module": 3, "accuracy_interval": 2,
                                        "old_new_ratio": {"old": 1, "new": 0}}), encoding="utf-8")
            self.session = PracticeSession(path)
            self.send("confirm_settings", quantity=12, newRatio=100)
            view = self.session.view()
            self.assertTrue(view["settings"]["quantityLocked"])
            self.assertTrue(view["settings"]["ratioLocked"])
            self.assertEqual(view["settings"]["confirmed"], {"quantity": 3, "newRatio": 0})
            self.assert_progress([18, 20, 20])
            self.send("next_day")
            self.send("skip_question", "grammar")
            self.send("skip_question", "grammar")
            view = self.session.view()
            self.assertEqual(view["modules"]["grammar"]["checkpoint"],
                             {"start": 1, "end": 2, "size": 2, "accuracy": None})
            self.assertEqual(view["modules"]["grammar"]["quantity"], 3)
            self.assertEqual(view["modules"]["grammar"]["review"], 100)


if __name__ == "__main__":
    unittest.main()
