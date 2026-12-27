import json
from pathlib import Path
import subprocess
import sys
import unittest

from check_npm_audit import check


class AuditTest(unittest.TestCase):
    def setUp(self):
        self.counts = dict(info=0, low=0, moderate=0, high=0, critical=0, total=0)
        self.report = {
            "auditReportVersion": 2,
            "metadata": {"vulnerabilities": self.counts},
            "vulnerabilities": {},
        }

    def test_clean(self):
        check(self.report)

    def test_all_severities_are_blocking(self):
        for level in ("info", "low", "moderate", "high", "critical"):
            with self.subTest(level=level):
                self.counts.update(total=1, **{level: 1})
                self.report["vulnerabilities"] = {"example": {"severity": level}}
                with self.assertRaises(ValueError):
                    check(self.report)
                self.counts[level] = 0

    def test_service_error_and_incomplete_data(self):
        for report in ({"error": {"code": "E503"}}, {}, {**self.report, "error": {}}):
            with self.assertRaises((KeyError, ValueError)):
                check(report)
        del self.counts["low"]
        with self.assertRaises(KeyError):
            check(self.report)

    def test_inconsistent_findings(self):
        self.report["vulnerabilities"]["example"] = {"severity": "high"}
        with self.assertRaises(ValueError):
            check(self.report)

    def test_cli_distinguishes_service_error_malformed_and_clean(self):
        for raw, status, message in (
            (json.dumps({"error": {"code": "E503"}}), 1, "No audit result"),
            ("not json", 1, "rejected"),
            ("{}", 1, "rejected"),
            (json.dumps(self.report), 0, ""),
        ):
            with self.subTest(raw=raw):
                result = subprocess.run([sys.executable, Path(__file__).with_name("check_npm_audit.py")],
                                        input=raw, capture_output=True, text=True)
                self.assertEqual(result.returncode, status)
                self.assertIn(message, result.stderr)


if __name__ == "__main__":
    unittest.main()
