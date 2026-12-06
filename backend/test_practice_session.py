"""Exercise the Streamlit-to-Agent Core boundary without a browser or API key."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from .practice_session import PracticeSession

DEMO = Path(__file__).parents[1] / "ui" / "streamlit" / "demo.json"


class PracticeSessionTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict("os.environ", {"GBA_TEST_SETTINGS": "", "OPENAI_API_KEY": "unused"})
        env.start()
        self.addCleanup(env.stop)
        self.session = self.create_session()

    def create_session(self, settings_path=None):
        session = PracticeSession(json.loads(DEMO.read_text(encoding="utf-8")), settings_path)
        self.addCleanup(session.data.cleanup)
        return session

    def send(self, name, mode=None, **data):
        view = self.session.view()
        context = {"userId": view["activeUser"], "day": view["day"]}
        if mode:
            context.update(module=mode, questionId=view["modules"][mode]["question"]["id"])
        event = {"requestId": view["requestId"] + 1, "name": name, "payload": {**context, **data}}
        self.session.receive(event)
        return event

    def test_answers_and_skips_update_live_progress_once(self):
        view = self.session.view()
        self.assertIsNone(view["totalAccuracy"])
        self.assertNotIn("answers", view["modules"]["vocabulary"]["question"])
        event = self.send("check_answer", "vocabulary", answer="  DIE TUER!  ")
        self.session.receive(event)
        self.send("check_answer", "vocabulary", answer="already graded")
        self.send("check_answer", "dialogue", answer="wrong")
        self.send("skip_question", "grammar")
        view = self.session.view()
        self.assertEqual(view["totalAccuracy"], 50)
        self.assertEqual([m["completed"] for m in view["modules"].values()], [1, 1, 1])
        self.assertTrue(view["modules"]["vocabulary"]["feedback"]["correct"])
        self.assertFalse(view["modules"]["dialogue"]["feedback"]["correct"])
        self.assertIsNone(view["modules"]["grammar"]["accuracy"])
        self.assertEqual(self.session.learner.agent.state.attempts, 2)
        self.send("next_question", "dialogue")
        self.assertIn("Thank you", self.session.view()["modules"]["dialogue"]["question"]["prompt"])

    def test_confirmed_next_day_plan_and_learner_isolation(self):
        self.send("check_answer", "vocabulary", answer="die Tür")
        self.send("toggle_bookmark", "vocabulary", marked=True)
        self.send("confirm_settings", quantity=4, newRatio=0)
        self.send("reset_settings")
        self.send("next_day")
        view = self.session.view()
        self.assertEqual(view["day"], 2)
        self.assertEqual(view["modules"]["vocabulary"]["quantity"], 4)
        self.assertEqual(view["modules"]["vocabulary"]["review"], 25)
        self.assertTrue(view["modules"]["vocabulary"]["question"]["bookmarked"])
        self.assertEqual(view["user"]["accuracy"]["vocabulary"], 100)
        self.assertIsNone(view["totalAccuracy"])
        self.send("change_user", targetUserId="sam")
        view = self.session.view()
        self.assertEqual(view["day"], 1)
        self.assertEqual(view["modules"]["vocabulary"]["quantity"], 20)
        self.assertFalse(view["modules"]["vocabulary"]["question"]["bookmarked"])
        self.send("change_user", targetUserId="alex")
        self.assertEqual(self.session.view()["day"], 2)

    def test_stale_question_and_wrong_day_are_rejected(self):
        self.send("skip_question", "grammar", questionId="unknown")
        self.send("skip_question", "grammar", day=2)
        self.send("confirm_settings", quantity=500, newRatio=-1)
        view = self.session.view()
        self.assertEqual(view["modules"]["grammar"]["completed"], 0)
        self.assertEqual(view["settings"]["confirmed"], {"quantity": 20, "newRatio": 50})
        self.assertEqual(view["requestId"], 3)

    def test_explicit_config_precedes_sidebar_and_sets_checkpoint(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text(json.dumps({"questions_per_module": 3, "accuracy_interval": 2,
                                        "old_new_ratio": {"old": 1, "new": 0}}), encoding="utf-8")
            self.session = self.create_session(path)
            self.send("confirm_settings", quantity=12, newRatio=100)
            self.send("skip_question", "grammar")
            self.send("skip_question", "grammar")
            view = self.session.view()
            self.assertTrue(view["settings"]["quantityLocked"])
            self.assertTrue(view["settings"]["ratioLocked"])
            self.assertEqual(view["settings"]["confirmed"], {"quantity": 3, "newRatio": 0})
            self.assertEqual(view["modules"]["grammar"]["checkpoint"],
                             {"start": 1, "end": 2, "size": 2, "accuracy": None})
            self.send("next_day")
            view = self.session.view()
            self.assertEqual(view["modules"]["grammar"]["quantity"], 3)
            self.assertAlmostEqual(view["modules"]["grammar"]["review"], 200 / 3)


if __name__ == "__main__":
    unittest.main()
