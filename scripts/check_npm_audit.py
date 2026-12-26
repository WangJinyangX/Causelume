"""Accept only a complete, clean npm audit v2 report."""

import json
import sys


def check(report):
    counts = report["metadata"]["vulnerabilities"]
    if report["auditReportVersion"] != 2 or "error" in report:
        raise ValueError("Unexpected npm audit response")
    for key in ("info", "low", "moderate", "high", "critical", "total"):
        if type(counts[key]) is not int or counts[key] < 0:
            raise ValueError(f"Invalid npm audit count: {key}")
    if any(counts.values()) or report["vulnerabilities"] != {}:
        raise ValueError("Review the npm audit findings above")


if __name__ == "__main__":
    data = json.load(sys.stdin)
    print(json.dumps(data, indent=2), flush=True)
    check(data)
