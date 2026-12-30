"""Verify generation, grading, analysis and transport without external credentials."""

import asyncio
from concurrent.futures import Future
from copy import deepcopy
import json
from threading import Event
import unittest
from unittest.mock import patch

import httpx

from .live_model import LiveModel, ModelError
from .practice_session import PracticeSession


class StubModel:
    enabled = True
    submit = staticmethod(LiveModel.submit)

    def __init__(self, respond):
        self.respond = respond

    async def request(self, instructions, payload, *, tokens, schema=None):
        return self.respond(payload)


def model_analysis(payload, marker, spelling=False):
    evidence = []
    if spelling:
        refs = {row["answer"]: row["reference"] for row in payload["recent_errors"]}
        evidence.append({"tag": "Spelling", "references": [refs["fenster"], refs["Banhof"]]})
    return {
        "weakness_evidence": evidence,
        "persona": {"overview": marker, "vocabulary": "Recent written forms.",
                    "dialog": "Tasks completed.", "grammar": "Mixed forms."},
        "overall_status": "partly_supported",
        "comparison": {
            "weakness": {"claim": "Spelling", "status": "supported", "evidence": "Two spelling errors."},
            "persona": {"claim": "Grammar", "status": "insufficient_evidence", "evidence": "Sparse sample."},
        },
    }


class ModelWorkflowTest(unittest.TestCase):
    def send(self, session, name, mode=None, **data):
        view = session.view()
        context = {"userId": view["activeUser"], "day": view["day"]}
        if mode:
            context.update(module=mode, questionId=view["modules"][mode]["question"]["id"])
        session.receive({"requestId": view["requestId"] + 1, "name": name, "payload": {**context, **data}})

    def finish_job(self, session, future):
        try:
            future.result(timeout=3)
        except ModelError:
            pass
        self.send(session, "poll_model")

    def test_demo_release_smoke_path(self):
        def respond(payload):
            if "recent_errors" in payload:
                self.assertEqual((payload["learner"], payload["day"]), ("Alex", 5))
                self.assertEqual(payload["modules"]["vocabulary"]["by_day"][4]["correct"], 15)
                return model_analysis(payload, "Alex's updated practice", spelling=True)
            return {"exercises": []}

        session = PracticeSession(model=StubModel(respond))
        startup = session.view()
        self.assertEqual((startup["activeUser"], startup["day"]), ("alex", 4))
        self.assertEqual(startup["modules"]["vocabulary"]["completed"], 18)
        for answer in ("Fenster", "Park"):
            self.send(session, "check_answer", "vocabulary", answer=answer)
            self.assertTrue(session.view()["modules"]["vocabulary"]["feedback"]["correct"])
            self.send(session, "next_question", "vocabulary")
        self.assertEqual(session.view()["modules"]["vocabulary"]["completed"], 20)
        self.send(session, "next_day")
        self.finish_job(session, session.learner.day_job.future)
        self.assertEqual(session.view()["day"], 5)
        for module in session.view()["modules"].values():
            self.assertEqual((module["completed"], module["quantity"], module["review"]), (0, 20, 50))
        self.send(session, "analyze_user")
        self.finish_job(session, session.learner.analysis_job)
        comparison = session.view()["model"]["analysis"]
        self.assertEqual(comparison["weak_tag"], ["Spelling"])
        self.assertEqual({row["category"] for row in comparison["comparison"]}, {"Weakness", "Persona"})
        self.send(session, "change_user", targetUserId="sam")
        sam = session.view()
        self.assertEqual((sam["activeUser"], sam["day"]), ("sam", 7))
        self.assertEqual([module["completed"] for module in sam["modules"].values()], [20, 19, 19])
        self.assertIsNone(sam["model"]["analysis"])

    def test_generation_keeps_valid_items_and_uses_curated_after_invalid_rows_or_timeout(self):
        requests = {}

        def respond(payload):
            mode = payload["mode"]
            requests[mode] = payload
            if mode == "grammar":
                raise ModelError("The model request timed out.")
            tag = payload["targets"][0]["id"]
            valid = {
                "mode": mode, "level": "A1", "source": "live", "curr_tag": [tag],
                "prompt": f"{mode}: Fill in the fresh example. Ich wohne in ___.",
                "answers": ["Erfurt"], "hint": "A city in Thuringia.", "explanation": "Erfurt is a city.",
            }
            return {"exercises": [
                valid, {**valid, "prompt": f"  {valid['prompt']}  "},
                {**valid, "prompt": "Foreign curriculum ID", "curr_tag": ["unknown"]},
                {**valid, "prompt": "Reserved answer", "answers": ["next!"]},
                {**valid, "prompt": "Wrong level", "level": "A2"},
                {**valid, "prompt": "Invalid directions: " + chr(0x586B)},
                {**valid, "prompt": "Invalid hint", "hint": chr(0x63D0)},
                {**valid, "prompt": "Invalid explanation", "explanation": chr(0x89E3)},
            ]}

        session = PracticeSession(model=StubModel(respond))
        agent = session.learner.agent
        self.send(session, "next_day")
        self.assertEqual(agent.day["number"], 4)
        self.finish_job(session, session.learner.day_job.future)
        self.assertEqual(agent.day["number"], 5)
        self.assertIn("Curated exercises", session.view()["model"]["dayNotice"])
        self.assertIn("timed out", session.view()["model"]["dayNotice"])
        for mode, ids in agent.day["tasks"].items():
            self.assertEqual(len(set(ids)), 20)
            self.assertEqual(len(agent.day["plan"][mode]["new_ids"]), 10)
            live = [qid for qid in ids if agent.bank.items[qid].source == "live"]
            self.assertEqual(len(live), 0 if mode == "grammar" else 1)
        self.assertEqual(set(requests), {"vocabulary", "dialog", "grammar"})
        self.assertTrue(all(payload["count"] == 10 and payload["level"] == "A1"
                            for payload in requests.values()))
        for payload in requests.values():
            self.assertEqual([row["id"] for row in payload["targets"]][:len(payload["uncovered"])],
                             payload["uncovered"])
        self.send(session, "change_user", targetUserId="sam")
        self.assertTrue(all(q.source == "curated" for q in session.learner.agent.bank.items.values()))

    def test_failed_generation_preserves_progress_and_allows_one_day_retry(self):
        session = PracticeSession(model=StubModel(lambda payload: {"exercises": None}))
        self.send(session, "change_user", targetUserId="sam")
        self.send(session, "check_answer", "grammar", answer="Bussen")
        self.assertTrue(session.view()["modules"]["grammar"]["feedback"]["correct"])
        agent = session.learner.agent
        before = deepcopy(agent.learning)
        modules = session.view()["modules"]

        # Sam has fewer than 24 unseen vocabulary items for the offline fallback.
        self.send(session, "confirm_settings", quantity=24, newRatio=100)
        self.send(session, "next_day")
        job = session.learner.day_job
        self.send(session, "next_day")
        self.assertIs(session.learner.day_job, job)
        self.finish_job(session, job.future)

        failed = session.view()
        self.assertFalse(failed["model"]["dayRunning"])
        self.assertIn("invalid response", failed["model"]["dayNotice"])
        self.assertIn("Vocabulary", failed["model"]["dayNotice"])
        self.assertEqual(agent.learning, before)
        self.assertEqual(failed["modules"], modules)

        # A review-only retry needs no generated items.
        self.send(session, "confirm_settings", quantity=4, newRatio=0)
        self.send(session, "next_day")
        self.finish_job(session, session.learner.day_job.future)
        retried = session.view()
        self.assertEqual(retried["day"], 8)
        self.assertEqual(len(agent.learning["history"]), len(before["history"]) + 1)
        self.assertEqual(retried["model"]["dayNotice"], "")
        for module in retried["modules"].values():
            self.assertEqual((module["quantity"], module["review"]), (4, 100))

    def test_dialog_timeout_then_retry_checks_same_answer_and_records_one_result(self):
        attempts = []

        def respond(payload):
            attempts.append(payload["learner_answer"])
            if len(attempts) == 1:
                raise ModelError("The model request timed out.")
            return {"verdict": "accepted", "reason": "The answer explains the work conflict."}

        session = PracticeSession(model=StubModel(respond))
        self.send(session, "change_user", targetUserId="sam")
        question = session.question("dialogue")
        self.send(session, "show_hint", "dialogue")
        self.send(session, "check_answer", "dialogue", answer="  Ich habe leider Spätschicht.  ")
        self.finish_job(session, session.learner.dialog_job.future)
        self.assertIn("timed out", session.view()["model"]["dialogError"])
        self.assertEqual(session.view()["modules"]["dialogue"]["completed"], 19)
        self.send(session, "retry_dialog", "dialogue", answer="changed by client")
        self.finish_job(session, session.learner.dialog_job.future)
        self.send(session, "poll_model")
        self.assertEqual(attempts, ["  Ich habe leider Spätschicht.  ", "  Ich habe leider Spätschicht.  "])
        result = session.view()["modules"]["dialogue"]["feedback"]
        self.assertTrue(result["correct"])
        self.assertIn("work conflict", result["reason"])
        record = session.learner.agent.day["records"][question.id]
        self.assertEqual(len(record["attempts"]), 1)
        self.assertTrue(record["hint_check"])

    def test_next_day_invalidates_even_an_uninterruptible_dialog_result(self):
        class ControlledModel:
            enabled = True

            def submit(self, coroutine):
                coroutine.close()
                future = Future()
                future.set_running_or_notify_cancel()
                return future

        model = ControlledModel()
        session = PracticeSession(model=model)
        self.send(session, "change_user", targetUserId="sam")
        question = session.question("dialogue")
        self.send(session, "check_answer", "dialogue", answer="Ich habe leider Spätschicht.")
        old_request = session.learner.dialog_job
        model.enabled = False
        self.send(session, "next_day")
        self.assertIsNone(session.learner.dialog_job)
        old_request.future.set_result((True, "Late result"))
        self.send(session, "poll_model")
        archived = session.learner.agent.learning["history"][-1]
        self.assertEqual(archived["records"][question.id]["status"], "skipped")
        self.assertEqual(archived["records"][question.id]["attempts"], [])
        self.assertEqual(session.view()["model"]["dialogError"], "")
        self.assertEqual(session.view()["day"], 8)

    def test_uncertain_dialog_stays_ungraded_and_rejection_is_counted_once(self):
        responses = iter([
            {"verdict": "uncertain", "reason": "The intended boundary is unclear."},
            {"verdict": "rejected", "reason": "The prompt requires an expression meaning until."},
        ])
        session = PracticeSession(model=StubModel(lambda payload: next(responses)))
        self.send(session, "change_user", targetUserId="sam")
        self.send(session, "check_answer", "dialogue", answer="vor")
        self.finish_job(session, session.learner.dialog_job.future)
        self.assertIn("could not decide", session.view()["model"]["dialogError"])
        self.assertEqual(session.view()["modules"]["dialogue"]["completed"], 19)
        self.send(session, "retry_dialog", "dialogue")
        self.finish_job(session, session.learner.dialog_job.future)
        self.assertFalse(session.view()["modules"]["dialogue"]["feedback"]["correct"])
        self.assertEqual(session.view()["modules"]["dialogue"]["completed"], 20)

    def test_failed_next_day_keeps_cancelled_submissions_available_for_retry(self):
        class ControlledModel:
            enabled = True

            def submit(self, coroutine):
                coroutine.close()
                return Future()

        model = ControlledModel()
        session = PracticeSession(model=model)
        self.send(session, "change_user", targetUserId="sam")
        self.send(session, "check_answer", "dialogue", answer="Ich habe leider Spätschicht.")
        previous_job = session.learner.dialog_job
        model.enabled = False
        self.send(session, "confirm_settings", quantity=24, newRatio=100)
        self.send(session, "next_day")
        self.assertTrue(previous_job.future.cancelled())
        self.assertEqual(session.view()["day"], 7)
        self.assertEqual(session.view()["model"]["dialogError"], "")
        self.assertEqual(session.view()["modules"]["dialogue"]["pendingAnswer"], "Ich habe leider Spätschicht.")
        model.enabled = True
        self.send(session, "retry_dialog", "dialogue")
        self.assertIsNot(session.learner.dialog_job, previous_job)
        session.learner.dialog_job.future.cancel()

    def test_analysis_uses_original_vocabulary_evidence_and_updates_only_active_learner(self):
        calls = []

        def respond(payload):
            calls.append(payload)
            name = payload["learner"]
            return model_analysis(payload, f"{name} analysis {len(calls)}", spelling=name == "Alex")

        session = PracticeSession(model=StubModel(respond))
        for _ in range(2):
            self.send(session, "analyze_user")
            self.finish_job(session, session.learner.analysis_job)
        self.assertIn("Alex analysis 2", session.view()["model"]["analysis"]["persona"])
        self.assertEqual(session.view()["model"]["analysis"]["weak_tag"], ["Spelling"])
        self.assertEqual(len(calls[0]["recent_errors"]), 50)
        self.assertIn("cutoff", calls[0]["recency_note"])
        miss = next(row for row in calls[0]["recent_errors"] if row["answer"] == "fenster")
        self.assertEqual(calls[0]["exercises"][miss["id"]]["accepted_answers"], ("Fenster",))
        self.assertIn("Capitalization", miss["observed_difference"])

        self.send(session, "change_user", targetUserId="sam")
        self.assertIsNone(session.view()["model"]["analysis"])
        self.send(session, "analyze_user")
        self.finish_job(session, session.learner.analysis_job)
        self.assertIn("Sam analysis 3", session.view()["model"]["analysis"]["persona"])
        self.send(session, "change_user", targetUserId="alex")
        self.assertIn("Alex analysis 2", session.view()["model"]["analysis"]["persona"])

    def test_invalid_analysis_does_not_replace_a_valid_result(self):
        calls = 0

        def respond(payload):
            nonlocal calls
            calls += 1
            result = model_analysis(payload, "Usable analysis")
            if calls == 2:
                result["weakness_evidence"] = [{"tag": "Spelling", "references": ["fabricated", "other"]}]
            return result

        session = PracticeSession(model=StubModel(respond))
        for _ in range(2):
            self.send(session, "analyze_user")
            self.finish_job(session, session.learner.analysis_job)
        self.assertIn("Usable analysis", session.view()["model"]["analysis"]["persona"])
        self.assertIn("invalid response", session.view()["model"]["analysisError"])


class TransportTest(unittest.TestCase):
    def test_expiry_blocks_new_requests_in_an_existing_session(self):
        def unexpected_request(request):
            self.fail("An expired key must never reach the transport")

        model = LiveModel(api_key="fixture", expires_at=100, transport=httpx.MockTransport(unexpected_request))
        with patch(f"{LiveModel.__module__}.time", return_value=99) as now:
            self.assertTrue(model.enabled)
            for instant in (100, 101):
                now.return_value = instant
                self.assertFalse(model.enabled)
                with self.assertRaisesRegex(ModelError, "unavailable"):
                    asyncio.run(model.request("test", {}, tokens=10))

    def test_quota_and_rate_limits_are_distinct_and_redacted(self):
        for code, message in (("credit_balance_exhausted", "quota"),
                              ("api_key_spend_limit_exceeded", "quota"),
                              ("rate_limit_exceeded", "busy")):
            with self.subTest(code=code):
                def handle(request, code=code):
                    return httpx.Response(429, json={"error": {"code": code, "message": "private"}})
                model = LiveModel(api_key="fixture", transport=httpx.MockTransport(handle))
                with self.assertRaisesRegex(ModelError, message) as caught:
                    model.submit(model.request("Test", {}, tokens=350)).result(timeout=3)
                self.assertNotIn("private", str(caught.exception))

    def test_generation_timeout_and_explicit_override(self):
        for tokens, override, expected in ((350, None, 18), (2600, None, 60),
                                           (6500, None, 60), (2600, 3, 3)):
            with self.subTest(tokens=tokens, override=override):
                def handle(request, expected=expected):
                    self.assertEqual(request.extensions["timeout"]["read"], expected)
                    return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})
                model = LiveModel(api_key="fixture", timeout=override, transport=httpx.MockTransport(handle))
                self.assertEqual(model.submit(model.request("Test", {}, tokens=tokens)).result(timeout=3), {})

    def test_http_request_shape_and_quota_error(self):
        def handle(request):
            self.assertEqual(request.url.path, "/v1/chat/completions")
            data = json.loads(request.content)
            self.assertEqual(data["response_format"], {"type": "json_object"})
            self.assertEqual(json.loads(data["messages"][1]["content"]), {"answer": "Test"})
            return httpx.Response(429, json={"private": "do not show this"})
        model = LiveModel(api_key="fixture", transport=httpx.MockTransport(handle))
        with self.assertRaisesRegex(ModelError, "quota"):
            model.submit(model.request("Grading.", {"answer": "Test"}, tokens=350)).result(timeout=3)

    def test_cancelling_future_interrupts_in_flight_http_request(self):
        started, stopped = Event(), Event()

        async def handle(request):
            started.set()
            try:
                await asyncio.sleep(10)
                return httpx.Response(200, json={})
            finally:
                stopped.set()

        model = LiveModel(api_key="fixture", transport=httpx.MockTransport(handle))
        future = model.submit(model.request("Grading.", {}, tokens=350))
        self.assertTrue(started.wait(3))
        self.assertTrue(future.cancel())
        self.assertTrue(stopped.wait(3))
        self.assertTrue(future.cancelled())

    def test_malformed_provider_content_is_reported_as_invalid(self):
        def handle(request):
            return httpx.Response(200, json={"choices": [{"message": {"content": "not JSON"}}]})

        model = LiveModel(api_key="fixture", transport=httpx.MockTransport(handle))
        with self.assertRaisesRegex(ModelError, "invalid response"):
            model.submit(model.request("Grading.", {}, tokens=350)).result(timeout=3)


if __name__ == "__main__":
    unittest.main()
