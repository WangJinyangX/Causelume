"""Accept only a complete, clean npm audit v2 report."""

import json
import sys


def check(report):
    if not isinstance(report, dict) or "error" in report or report.get("auditReportVersion") != 2:
        raise ValueError("Unexpected npm audit response")
    counts = report["metadata"]["vulnerabilities"]
    for key in ("info", "low", "moderate", "high", "critical", "total"):
        if type(counts[key]) is not int or counts[key] < 0:
            raise ValueError(f"Invalid npm audit count: {key}")
    if any(counts.values()) or report["vulnerabilities"] != {}:
        raise ValueError("Review the npm audit findings above")


if __name__ == "__main__":
    try:
        data = json.load(sys.stdin)
        if isinstance(data, dict) and "error" in data:
            raise SystemExit("npm audit reported an error. No audit result is available.")
        print(json.dumps(data, indent=2), flush=True)
        check(data)
    except (ValueError, KeyError, TypeError) as error:
        raise SystemExit(f"npm audit rejected: {error}") from error
