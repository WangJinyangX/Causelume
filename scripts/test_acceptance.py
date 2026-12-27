"""Isolation and positive evidence required by the disposable acceptance commands."""
import os
import subprocess
import unittest
from unittest.mock import call, patch

import e2e
from e2e import check_investigation
from verify_local import local_env
import verify_v9_h2 as h2


class IsolationTests(unittest.TestCase):
    def test_local_config_ignores_operator_settings(self):
        with patch.dict(os.environ, {"PATH": "bin", "CAUSELUME_BROWSER": "edge", "AGENT_MODE": "holmes",
                                     "SPRING_DATASOURCE_URL": "jdbc:other", "SMTP_HOST": "unused",
                                     "BIND_HOST": "0.0.0.0", "JAVA_TOOL_OPTIONS": "-Dspring.profiles.active=prod"},
                        clear=True):
            self.assertEqual(local_env(), {"PATH": "bin", "CAUSELUME_BROWSER": "edge"})

    @patch.object(h2, "docker")
    def test_launch_failure_retires_created_container_and_volume(self, docker):
        def command(*args):
            if args[:2] == ("volume", "create"):
                self.label, self.name = args[-2:]
            if "--filter" in args:
                self.assertEqual(args[-1], "label=" + self.label)
                return "container-id" if args[0] == "ps" else self.name
            return ""
        docker.side_effect = command
        with patch.object(subprocess, "run", side_effect=subprocess.CalledProcessError(125, "run")) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                h2.main()
        self.assertIn(self.label, run.call_args.args[0])
        docker.assert_has_calls([call("rm", "-f", "container-id"), call("volume", "ls", "-q", "--filter",
                                                                         "label=" + self.label),
                                 call("volume", "rm", self.name)])

    @patch.object(h2, "docker", return_value="")
    def test_existing_unlabelled_volume_is_never_used_or_removed(self, docker):
        with patch.object(subprocess, "run") as run, self.assertRaisesRegex(RuntimeError, "another run"):
            h2.main()
        run.assert_not_called()
        self.assertFalse(any("rm" in c.args for c in docker.call_args_list))

    @patch.object(h2, "docker", side_effect=["first\nsecond", subprocess.TimeoutExpired("rm", 120), "", "vol", ""])
    def test_cleanup_reports_failure_after_other_removals(self, docker):
        with self.assertRaises(ExceptionGroup):
            h2.cleanup("test=run")
        docker.assert_any_call("rm", "-f", "second")
        docker.assert_called_with("volume", "rm", "vol")


class EvidenceTests(unittest.TestCase):
    @patch.dict(os.environ, {"DEMO_CONTROL_TOKEN": "fixture", "APP_ADMIN_PASSWORD": "fixture"})
    @patch("sys.argv", ["e2e.py"])
    @patch("e2e.Client")
    def test_mode_mismatch_stops_before_fault_or_investigation(self, client):
        client.return_value.call.side_effect = [None, {"mode": "holmes"}]
        with self.assertRaises(SystemExit) as exit_code:
            e2e.main()
        self.assertEqual(exit_code.exception.code, 2)
        self.assertEqual([c.args[0] for c in client.return_value.call.call_args_list], ["/api/login", "/api/budget"])

    def test_holmes_requires_model_and_both_frozen_tools(self):
        evidence = [{"source": s} for s in ("checkout:/metrics", "checkout:/logs", "holmes:frozen_metrics",
                                            "holmes:frozen_logs")]
        result = {"modelExecution": "called", "evidence": evidence}
        task = {"mode": "holmes", "status": "SUCCEEDED", "result": result}
        check_investigation(task, "holmes")
        for missing in evidence:
            result["evidence"] = [e for e in evidence if e != missing]
            with self.assertRaises(AssertionError):
                check_investigation(task, "holmes")
        result.update(modelExecution="skipped_no_evidence", evidence=evidence)
        with self.assertRaises(AssertionError):
            check_investigation(task, "holmes")
        result.update(modelExecution="offline", evidence=evidence[:2])
        task["mode"] = "offline"
        check_investigation(task, "offline")


if __name__ == "__main__":
    unittest.main()
