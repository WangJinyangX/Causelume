"""Scoped OTLP fixture based on SkyWalking 11.1 TraceQL span sets."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from flask import Flask, request

from investigator import create_app
from test_investigator import auth, http_service


def span(**overrides):
    attrs = {"service.name": "orders", "deployment.environment.name": "local", "service.namespace": "alpha",
             "span.kind": "SPAN_KIND_SERVER", "status": "error", "error.type": "private-error", **overrides}
    return {"spanID": "private-id", "startTimeUnixNano": "1793505600100000001", "durationNanos": "40000000",
            "attributes": [{"key": key, "value": {"stringValue": value}} for key, value in attrs.items()] +
                          [{"key": "http.response.status_code", "value": {"intValue": "503"}}]}


class TraceTests(unittest.TestCase):
    def setUp(self):
        self.registry = Path(self.enterContext(TemporaryDirectory())) / "sources.json"
        self.enterContext(patch.dict(os.environ, {"SOURCE_REGISTRY_FILE": str(self.registry),
                          "AGENT_TOKEN": "fixture", "AGENT_MODE": "offline", "DEMO_URL": ""}))
        self.body = {"taskId": "t", "sourceId": "test", "service": "orders", "environment": "local", "team": "alpha",
                     "windowStart": "2026-11-01T04:00:00.100Z", "windowEnd": "2026-11-01T04:05:00Z"}
        self.spans = [span()]
        self.queries = []
        self.failure = False
        self.empty = False
        fixture = Flask("otel")

        @fixture.get("/otlp/api/search")
        def traces():
            self.queries.append(request.args.copy())
            if self.failure:
                return "private-error", 503
            if not self.spans:
                return {"traces": []}
            return {"traces": [{"traceID": "private-trace", "rootServiceName": "different-service",
                                "serviceStats": {"private-team": {}},
                                "spanSets": [{"matched": len(self.spans), "spans": self.spans}]}]}

        @fixture.get("/api/v1/query")
        def metrics():
            return {"status": "success", "data": {"resultType": "vector", "result": []}}

        @fixture.get("/loki/api/v1/query_range")
        def logs():
            entry = {"stream": {"service": "orders", "environment": "local", "team": "alpha"},
                     "values": [["1793505600200000000", '{"event":"request_failed"}']]}
            return {"status": "success", "data": {"resultType": "streams", "result": [] if self.empty else [entry]}}

        endpoint = {"url": self.enterContext(http_service(fixture))}
        self.profile = dict(id="test", name="Test", teamScoped=True, prometheus=endpoint, loki=endpoint, skywalking=endpoint)
        self.registry.write_text(json.dumps([self.profile]))
        self.app = create_app().test_client()

    def investigate(self):
        r = self.app.post("/investigate", json=self.body, headers=auth("fixture"))
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("private-", r.text)
        self.assertNotIn("different-service", r.text)
        return r.json

    def test_scoped_child_only_and_fixed_query(self):
        result = self.investigate()
        self.assertEqual(result["observations"]["traces"]["samples"], [{
            "event": "span_error", "timestampNs": "1793505600100000001", "kind": "SERVER", "status": 503, "duration_ms": 40}])
        self.assertIn("span_error", result["possibleCause"])
        self.assertIn("未按请求标识关联", result["uncertainty"])
        self.assertEqual(len(self.queries), 1)
        self.assertEqual(self.queries[0]["q"], '{resource.service.name="orders" && resource.deployment.environment.name="local"'
                         ' && resource.service.namespace="alpha"}')
        self.assertEqual(self.queries[0]["spss"], "4")
        self.assertEqual(self.app.post("/investigate", json={**self.body, "query": "{}"}, headers=auth("fixture")).status_code, 400)
        self.profile.pop("skywalking")
        self.registry.write_text(json.dumps([self.profile]))
        self.app = create_app().test_client()
        previous = self.investigate()
        self.assertNotIn("traces", previous["observations"])
        self.assertNotEqual(previous["sourceFingerprint"], result["sourceFingerprint"])
        self.assertEqual(len(self.queries), 1)

    def test_mixed_scope_or_source_failure_discards_only_traces(self):
        for field in ("service.name", "deployment.environment.name", "service.namespace"):
            self.spans = [span(), span(**{field: "other"})]
            views = self.investigate()["observations"]
            self.assertEqual(views["traces"]["status"], "error")
            self.assertEqual(views["traces"]["samples"], [])
            self.assertEqual(views["logs"]["status"], "ok")
        self.failure = True
        self.assertEqual(self.investigate()["observations"]["traces"]["status"], "error")
        result = self.app.get("/sources/test/check?service=orders&environment=local&team=alpha", headers=auth("fixture"))
        self.assertFalse(result.json["available"])
        self.assertEqual(result.json["checks"][-1]["sampleStatus"], "unavailable")

    def test_exact_boundary_duration_and_limits(self):
        for bad in ({"durationNanos": "0"}, {"startTimeUnixNano": "1793505600100000000"},
                    {"startTimeUnixNano": "1793505899999999999"}):
            self.spans = [span(), {**span(), **bad}]
            view = self.investigate()["observations"]["traces"]
            self.assertEqual(len(view["samples"]), 1)
            self.assertEqual(view["completeness"], "partial")
        self.spans = [span() for _ in range(4)]
        view = self.investigate()["observations"]["traces"]
        self.assertTrue(view["truncated"])
        self.assertEqual(len(view["samples"]), 3)
        self.body.update(windowStart="2100-01-01T00:00:00Z", windowEnd="2100-01-01T00:01:00Z")
        self.assertEqual(self.investigate()["observations"]["traces"]["status"], "pending")
        self.assertEqual(len(self.queries), 4)

    def test_empty_all_sources_skips_model_and_never_adds_a_trace_tool(self):
        self.empty = True
        with patch.dict(os.environ, {"AGENT_MODE": "holmes", "HOLMES_URL": "http://127.0.0.1:1",
                                     "HOLMES_API_KEY": "test-only"}):
            self.app = create_app().test_client()
        self.assertEqual(self.app.post("/investigate", json=self.body, headers=auth("fixture")).status_code, 422)
        self.assertEqual(self.queries, [])
        self.body["allowModel"] = True
        self.spans = []
        self.assertEqual(self.investigate()["modelExecution"], "skipped_no_evidence")
        self.spans = [span()]
        with patch("investigator.ask_holmes", return_value=({}, [], {})) as model:
            self.assertEqual(self.investigate()["modelExecution"], "called")
            self.assertEqual(set(model.call_args.args[3]), {"frozen_metrics", "frozen_logs"})
