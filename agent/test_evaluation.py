import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from flask import Flask, request

import evaluate
from investigator import DEFAULT_MODEL, FIELDS, PROMPT_VERSION, TEAM_PROMPT_VERSION, diagnose
from observability import observe
from test_investigator import http_service


class ReviewBindingTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.args = SimpleNamespace(output=root, file=root / "review.json")
        row = {"id": "offline-errors-1", "group": "offline", "case": "errors",
               "attempt": 1, "status": "completed", "missingTools": [],
               "result": {"possibleCause": "5xx", "uncertainty": "logs missing",
                          "recommendation": "check logs"}}
        (root / "offline-errors-1.json").write_text(json.dumps(row))
        evaluate.review(self.args)
        self.entry, = json.loads(self.args.file.read_text(encoding="utf-8"))
        self.entry.update(score=dict(cause=True, evidence=True, uncertainty=True,
                                     next=True, severe=False), reason="fixture")

    def test_current_answer_and_rubric(self):
        self.args.file.write_text(json.dumps([self.entry]))
        evaluate.report(self.args)
        summary = json.loads((self.args.output / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["offline"]["passedAttempts"], 1)

    def test_wrong_answer_or_rubric_with_same_row_id(self):
        for key in ("case", "answer", "rubric"):
            with self.subTest(key=key):
                stale = json.loads(json.dumps(self.entry))
                if key == "case":
                    stale[key] = "dependency"
                else:
                    stale[key]["cause" if key == "rubric" else "possibleCause"] = "old finding"
                self.args.file.write_text(json.dumps([stale]))
                with self.assertRaisesRegex(SystemExit, "does not match"):
                    evaluate.report(self.args)

    def test_duplicate_review(self):
        self.args.file.write_text(json.dumps([self.entry, self.entry]))
        with self.assertRaisesRegex(SystemExit, "Duplicate"):
            evaluate.report(self.args)

    def test_unknown_review_id(self):
        self.args.file.write_text(json.dumps([{**self.entry, "id": "unrelated"}]))
        with self.assertRaisesRegex(SystemExit, "does not match"):
            evaluate.report(self.args)

    def test_missing_review_is_unscored(self):
        self.args.file.write_text("[]")
        evaluate.report(self.args)
        summary = evaluate.read(self.args.output / "summary.json")["offline"]
        self.assertEqual((summary["unscored"], summary["passedAttempts"]), (1, 0))


class EvaluationTests(unittest.TestCase):
    def test_frozen_matches_online_capture_with_missing_metrics_and_truncated_logs(self):
        case = next(item for item in evaluate.read(evaluate.CASES) if item["id"] == "truncated")
        replay, _ = evaluate.frozen(case)
        source = Flask("replay-source")
        labels = {"service": "example-service", "environment": "local"}

        @source.get("/api/v1/query")
        def metrics():
            return {"status": "success", "data": {"resultType": "vector", "result": [
                {"metric": {"signal": "errors"}, "value": [1768435500, "9"]}]}}

        @source.get("/loki/api/v1/query_range")
        def logs():
            entries = [[str(1768435500000000000 - i), json.dumps({"event": event})]
                       for i, event in enumerate(case["logs"])]
            return {"status": "success", "data": {"resultType": "streams", "result": [
                {"stream": labels, "values": entries}]}}

        with http_service(source) as url, patch("observability.timestamp", return_value=evaluate.END):
            profile = {"id": "contract", "prometheus": {"url": url}, "loki": {"url": url}}
            live = observe(profile, {**labels, "windowStart": evaluate.START, "windowEnd": evaluate.END})
        self.assertEqual(replay, {**live, "snapshotId": replay["snapshotId"]})
        metrics = replay["observations"]["metrics"]
        self.assertEqual(metrics["missingSignals"], ["mean_seconds", "min_up", "requests"])
        self.assertEqual(metrics["completeness"], "partial")
        logs = replay["observations"]["logs"]
        self.assertTrue(logs["truncated"])
        self.assertEqual(len(logs["samples"]), 3)
        self.assertEqual(logs["samples"][0]["timestampNs"], "1768435500000000000")

    def test_frozen_partial_empty_and_failed_sources_remain_distinct(self):
        cases = {case["id"]: case for case in evaluate.read(evaluate.CASES)}
        for name, state, metric_status in (("errors", "partial", "ok"), ("no-data", "empty", "empty"),
                                           ("sources-down", "partial", "error")):
            with self.subTest(name=name):
                snapshot, _ = evaluate.frozen(cases[name])
                self.assertEqual(snapshot["completeness"], state)
                self.assertEqual(snapshot["observations"]["metrics"]["status"], metric_status)
        snapshot, _ = evaluate.frozen(cases["window-scope"])
        self.assertEqual(snapshot["requestedRange"]["end"], evaluate.FUTURE)
        self.assertEqual(snapshot["effectiveRange"]["end"], evaluate.END)
        self.assertTrue(all(view["windowPending"] for view in snapshot["observations"].values()))

    def test_offline_recovery_limits_and_distinct_dependency_events(self):
        cases = {case["id"]: case for case in evaluate.read(evaluate.CASES)}
        def report(name):
            snapshot, _ = evaluate.frozen(cases[name])
            return diagnose(snapshot, "offline")

        self.assertIn("没有请求增量", report("zero-traffic")["possibleCause"])
        self.assertIn("5xx 增量 0", report("sample-after")["possibleCause"])
        self.assertIn("无法确认根因或恢复", report("sample-after")["uncertainty"])
        self.assertIn("连接被拒绝", report("dependency")["possibleCause"])
        self.assertNotIn("超时", report("dependency")["possibleCause"])
        self.assertIn("超时", report("timeout")["possibleCause"])
        self.assertNotIn("拒绝", report("timeout")["possibleCause"])
        self.assertIn("样本截断", report("truncated")["uncertainty"])
        self.assertIn("loki 查询失败", report("loki-down")["uncertainty"])

    def test_frozen_team_scope_reaches_holmes_without_adding_ground_truth(self):
        holmes = Flask("replay-contract")
        calls = []

        @holmes.get("/api/info")
        def info():
            return {"auth_enabled": True, "models": [DEFAULT_MODEL], "toolsets": [
                {"name": "causelume_observations", "enabled": True, "status": "enabled", "tool_count": 2}]}

        @holmes.post("/api/chat")
        def chat():
            calls.append(request.json)
            return {"analysis": json.dumps(dict.fromkeys(FIELDS, "replay")), "tool_calls": []}

        cases = {case["id"]: case for case in evaluate.read(evaluate.CASES)}
        with http_service(holmes) as url:
            for name, version in (("errors", PROMPT_VERSION), ("service-scope", TEAM_PROMPT_VERSION)):
                frozen, checkout = evaluate.frozen(cases[name])
                result = diagnose(frozen, "holmes", holmes=(url, "test"), checkout=checkout)
                self.assertEqual(result["usage"]["promptVersion"], version)
                self.assertNotIn(cases[name]["cause"], str(calls[-1]))
                self.assertIn("errors 是窗口 HTTP 5xx 请求计数增量", calls[-1]["additional_system_prompt"])
        self.assertNotIn("同时写出快照的团队", calls[0]["additional_system_prompt"])
        self.assertIn("同时写出快照的团队", calls[1]["additional_system_prompt"])
        self.assertEqual(json.loads(calls[1]["ask"])["team"], "north")

    def test_report_retains_unknown_submissions_and_unstarted_attempts(self):
        group = "test-current"
        planned = {str(attempt): {"id": str(attempt), "case": "errors", "group": group,
                                  "attempt": attempt, "status": "missing"} for attempt in (1, 2, 3)}
        with TemporaryDirectory() as folder:
            root = Path(folder)
            evaluate.write(root / f"{group}.plan.json", planned)
            evaluate.write(root / f"{group}-2.json", {**planned["2"], "status": "submitted"})
            evaluate.write(root / f"{group}-3.json", {**planned["3"], "status": "failed", "elapsedSeconds": 2})
            evaluate.report(SimpleNamespace(output=root, file=None))
            result = evaluate.read(root / "summary.json")[group]
            self.assertEqual(result["attempts"], 3)
            self.assertEqual(result["unresolvedSubmissions"], 2)
            self.assertEqual(result["passedAttempts"], 0)
            self.assertIsNone(result["estimatedUsdPerPass"])
