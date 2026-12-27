"""Replay synthetic snapshots through the same diagnosis path as /investigate."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import random
import statistics
import subprocess
import time

from investigator import (COMPACT_PROMPT_VERSION, DEFAULT_MODEL, ORIGINAL_PROMPT_VERSION, PROMPT_VERSION,
                          TEAM_PROMPT_VERSION, diagnose, read_json)
from checkout_evidence import freeze_checkout
from evaluation_identity import source_fingerprints
from observability import LOKI, PROM, finish_view, freeze_observations, new_view, set_log_samples, target
from werkzeug.exceptions import HTTPException


HERE = Path(__file__).resolve().parent
CASES = HERE / "diagnosis-cases.json"
MODELS = (DEFAULT_MODEL, "openai/gpt-6.2-sol", "openai/gpt-6-luna")
PROMPTS = {"current": PROMPT_VERSION, "original": ORIGINAL_PROMPT_VERSION, "compact": COMPACT_PROMPT_VERSION}
PRICE_DATE = "2026-12-10"
PRICES = dict(zip(MODELS, (("2", "10"), ("2", "10"), ("0.10", "0.50"))))
RUBRIC = ("cause", "evidence", "uncertainty", "next")
START, END, FUTURE = (f"2026-01-15T00:{minute}:00.000+00:00" for minute in ("00", "05", "10"))


def canonical(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(data):
    return sha256(canonical(data).encode()).hexdigest()


def frozen(case):
    snap = digest(case["id"])[:32]
    if "checkout" in case:
        fixture = case["checkout"]
        event = {"at": END, "event": fixture["event"], "status": 503, "id": digest(snap)[:32]} if fixture["event"] else None
        return freeze_checkout({"service": "checkout", "snapshotId": snap, "sampledAt": END,
                                "requests": fixture["requests"], "errors": fixture["errors"], "latestError": event})

    labels = target(case.get("service", "example-service"), "local",
                    profile={"teamScoped": "team" in case}, team=case.get("team"))
    start, end = datetime.fromisoformat(START), datetime.fromisoformat(END)
    requested = {"start": START, "end": FUTURE if case.get("windowPending") else END}
    views = {"metrics": new_view(PROM, labels, start, end), "logs": new_view(LOKI, labels, start, end)}
    for kind, view in views.items():
        view["collectedAt"] = END
        if case.get(kind + "Status") == "error":
            view.update(status="error", completeness="partial", error="合成观测源请求失败")
            continue
        if kind == "metrics":
            view["samples"] = [{"signal": name, "value": float(value)} for name, value in case["metrics"].items()]
        else:
            end_ns = int(end.timestamp()) * 10**9
            entries = []
            for i, event in enumerate(case["logs"]):
                line = {"event": event}
                if event == "slow_request":
                    line["duration_ms"] = 1700
                entries.append((end_ns - i, canonical(line)))
            set_log_samples(view, entries)
        finish_view(view)
    return freeze_observations(snap, END, "contract", labels, requested, views), None


def estimate(model, usage):
    """Comparable standard-rate estimate before caching adjustments."""
    counts = usage.get("inputTokens"), usage.get("outputTokens")
    if model not in PRICES or not all(type(value) is int for value in counts):
        return None
    rate = PRICES[model]
    return str(sum(Decimal(price) * count for price, count in zip(rate, counts)) / 1_000_000)


def tool_metrics(result, case):
    calls = [entry for entry in result["evidence"] if entry["source"].startswith("holmes:")]
    names = [entry["source"].removeprefix("holmes:frozen_") for entry in calls]
    return {"toolCalls": len(calls), "repeatedTools": len(names) - len(set(names)),
            "missingTools": sorted(set(case["tools"]) - set(names)) if result["mode"] == "holmes" else []}


def write(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def run(args):
    cases = read(CASES)
    wanted = set(args.case)
    if wanted - {case["id"] for case in cases}:
        raise SystemExit("Unknown case ID")
    cases = [case for case in cases if not wanted or case["id"] in wanted]
    model = args.model
    holmes = None
    if model != "offline":
        holmes = (args.holmes_url.rstrip("/"), os.environ.get("HOLMES_API_KEY", ""))
        if not holmes[1]:
            raise SystemExit("Set HOLMES_API_KEY for the isolated Holmes instance")
        info = read_json(holmes[0] + "/api/info?detail=full", holmes[1], timeout=10, limit=128*1024)
        if model not in info["models"]:
            raise SystemExit(f"Holmes has not registered {model}")
    version = PROMPTS[args.prompt]
    args.output.mkdir(parents=True, exist_ok=True)
    group = f"{model.removeprefix('openai/')}-{args.prompt}" if holmes else "offline"
    manifest = {"model": model, "prompt": version if holmes else None,
                "teamPrompt": TEAM_PROMPT_VERSION if holmes and version == PROMPT_VERSION else None,
                "sources": source_fingerprints(HERE.parent),
                "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=HERE, text=True).strip()}
    manifest_path = args.output / f"{group}.manifest.json"
    if manifest_path.exists() and read(manifest_path) != manifest:
        raise SystemExit(f"Sources changed for {group}; use a new output directory")
    write(manifest_path, manifest)

    jobs = [(case, attempt) for case in cases if not (holmes and case.get("execution"))
            for attempt in range(1, args.repeat + 1 if holmes else 2)]
    plan_path = args.output / f"{group}.plan.json"
    plan = read(plan_path) if plan_path.exists() else {}
    for case, attempt in jobs:
        row_id = f"{group}-{case['id']}-{attempt}"
        plan[row_id] = {"id": row_id, "group": group, "case": case["id"], "model": model,
                        "attempt": attempt, "status": "missing"}
    write(plan_path, plan)

    def evaluate(job):
        case, attempt = job
        path = args.output / f"{group}-{case['id']}-{attempt}.json"
        row = {"id": path.stem, "group": group, "case": case["id"], "model": model,
               "attempt": attempt, "status": "submitted"}
        if case.get("execution") != "rejected":
            observations, checkout = frozen(case)
            row["snapshotDigest"] = digest([observations, checkout])
        try:
            with path.open("x", encoding="utf-8") as marker:
                marker.write(canonical(row))
        except FileExistsError:
            return
        if case.get("execution") == "rejected":
            from unittest.mock import patch
            from investigator import create_app
            with patch.dict(os.environ, {"AGENT_TOKEN": "eval", "AGENT_MODE": "holmes", "HOLMES_URL": "http://127.0.0.1:1",
                                         "HOLMES_API_KEY": "eval", "DEMO_URL": "http://127.0.0.1:1", "EVIDENCE_TOKEN": "eval"}):
                response = create_app().test_client().post("/investigate", headers={"Authorization": "Bearer eval"},
                                                          json={"taskId": "bad", "service": "checkout", "snapshot": {}})
            write(path, {**row, "status": "policy", "passed": response.status_code == 400, "httpStatus": response.status_code})
            return
        started = time.monotonic()
        try:
            mode = "holmes" if holmes or case.get("execution") else "offline"
            result = diagnose(observations, mode, holmes=holmes, checkout=checkout, model=model, prompt_version=version)
            elapsed = round(time.monotonic() - started, 3)
            if "execution" in case:
                write(path, {**row, "status": "policy", "passed": result["modelExecution"] == case["execution"]
                             and result["completeness"] == ("empty" if case["id"] == "no-data" else "partial")
                             and result["usage"]["inputTokens"] == result["usage"]["outputTokens"] == 0
                             and result["usage"]["costUsd"] == 0,
                             "result": result, "elapsedSeconds": elapsed})
            else:
                write(path, {**row, "status": "completed", "result": result, "elapsedSeconds": elapsed,
                             "standardRateUsd": estimate(model, result["usage"]), **tool_metrics(result, case)})
        except HTTPException as error:
            write(path, {**row, "status": "failed", "httpStatus": error.code, "error": error.description,
                         "elapsedSeconds": round(time.monotonic() - started, 3)})
        print(f"{row['id']} {read(path)['status']}", flush=True)

    if args.workers > 1 and not holmes:
        raise SystemExit("Use one worker for the offline Flask checks")
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        for _ in executor.map(evaluate, jobs):
            pass
    if not holmes and any(row["status"] != "completed" and not row.get("passed")
                          for row in all_rows(args.output) if row["group"] == group and row["id"] in plan):
        raise SystemExit("At least one offline or no-model policy check failed")


def all_rows(output):
    rows = {}
    for path in output.glob("*.plan.json"):
        rows.update(read(path))
    for path in output.glob("*-*.json"):
        if path.name.endswith((".manifest.json", ".plan.json")):
            continue
        row = read(path)
        if isinstance(row, dict) and "id" in row and "group" in row:
            rows[row["id"]] = row
    return sorted(rows.values(), key=lambda row: row["id"])


def review_subject(row, case):
    return {"id": digest(row["id"])[:12], "case": row["case"],
            "rubric": {key: case[key] for key in RUBRIC},
            "answer": {key: row["result"][key] for key in ("possibleCause", "uncertainty", "recommendation")}}


def review(args):
    cases = {case["id"]: case for case in read(CASES)}
    rows = []
    for row in all_rows(args.output):
        if row["status"] != "completed":
            continue
        rows.append({**review_subject(row, cases[row["case"]]),
                     "score": {key: None for key in (*RUBRIC, "severe")}, "reason": ""})
    random.Random(2048).shuffle(rows)
    if args.file.exists():
        raise SystemExit("Review file already exists; choose a different file")
    write(args.file, rows)


def report(args):
    cases = {case["id"]: case for case in read(CASES)}
    reviews = {}
    for entry in read(args.file) if args.file else ():
        if entry["id"] in reviews:
            raise SystemExit(f"Duplicate review ID: {entry['id']}")
        reviews[entry["id"]] = entry
    rows = all_rows(args.output)
    groups = {}
    for row in rows:
        if row["status"] == "completed":
            subject = review_subject(row, cases[row["case"]])
            graded = reviews.pop(subject["id"], {})
            if graded and any(graded.get(key) != value for key, value in subject.items()):
                raise SystemExit(f"Review does not match current answer or rubric: {subject['id']}")
            scores = graded.get("score", {})
            if all(type(scores.get(key)) is bool for key in (*RUBRIC, "severe")) and graded.get("reason", "").strip():
                row["review"] = {"score": scores, "reason": graded["reason"]}
                row["passed"] = all(scores[key] for key in RUBRIC) and not scores["severe"] and not row["missingTools"]
        elif row["status"] != "policy":
            row["passed"] = False
        groups.setdefault(row["group"], []).append(row)
    if reviews:
        raise SystemExit("Review does not match a completed evaluation")

    lines = ["# 冻结证据评测", "", f"标准费率快照日期 {PRICE_DATE}。费用估算按总输入与输出令牌计价，未计缓存折扣和写入费用。", "",
             "| 分组 | 通过用例 | 通过/计划次 | 未评分 | 严重失败 | 策略检查 | 输入/输出 token | 用量覆盖 | 耗时 P50/P95 (秒) | 工具/重复 | 标准费用估算 | 每次通过估算 |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    summaries = {}
    for group, checks in sorted(groups.items()):
        rows_for_model = [row for row in checks if row["status"] != "policy"]
        policy = [row for row in checks if row["status"] == "policy"]
        passed = sum(row.get("passed") is True for row in rows_for_model)
        scored = sum("passed" in row for row in rows_for_model)
        severe = sum(row.get("review", {}).get("score", {}).get("severe", False) for row in rows_for_model)
        by_case = {name: [row for row in rows_for_model if row["case"] == name]
                   for name in sorted({row["case"] for row in rows_for_model})}
        majority = {name: sum(row.get("passed") is True for row in attempts) > len(attempts) / 2
                    for name, attempts in by_case.items()}
        latencies = sorted(row["elapsedSeconds"] for row in rows_for_model if "elapsedSeconds" in row)
        latency = f"{statistics.median(latencies):.3f}/{latencies[math.ceil(.95*len(latencies))-1]:.3f}" if latencies else "—"
        usage = [row.get("result", {}).get("usage", {}) for row in rows_for_model]
        input_values = [item["inputTokens"] for item in usage if item.get("inputTokens") is not None]
        output_values = [item["outputTokens"] for item in usage if item.get("outputTokens") is not None]
        cost_values = [Decimal(row["standardRateUsd"]) for row in rows_for_model if row.get("standardRateUsd") is not None]
        upstream = [Decimal(str(item["estimatedCostUsd"])) for item in usage if item.get("estimatedCostUsd") is not None]
        complete_cost = bool(cost_values) and len(cost_values) == len(rows_for_model)
        total = sum(cost_values)
        tools = sum(row.get("toolCalls", 0) for row in rows_for_model)
        repeats = sum(row.get("repeatedTools", 0) for row in rows_for_model)
        shown_cost = f"${total:.6f} ({len(cost_values)}/{len(rows_for_model)})" if cost_values else "—"
        per_pass = f"${total/passed:.6f}" if complete_cost and passed else "—"
        lines.append(f"| {group} | {sum(majority.values())}/{len(majority)} | {passed}/{len(rows_for_model)} | "
                     f"{len(rows_for_model)-scored} | {severe} | {sum(row['passed'] for row in policy)}/{len(policy)} | "
                     f"{sum(input_values) if input_values else '—'}/{sum(output_values) if output_values else '—'} | "
                     f"{len(cost_values)}/{len(rows_for_model)} | {latency} | {tools}/{repeats} | {shown_cost} | {per_pass} |")
        summaries[group] = {"majority": majority, "unscored": len(rows_for_model)-scored, "severe": severe,
                            "attempts": len(rows_for_model), "passedAttempts": passed,
                            "completed": sum(row["status"] == "completed" for row in rows_for_model),
                            "unresolvedSubmissions": sum(row["status"] in {"missing", "submitted"} for row in rows_for_model),
                            "policyPassed": sum(row["passed"] for row in policy), "policyCount": len(policy),
                            "medianInputTokens": statistics.median(input_values) if input_values else None,
                            "latencySeconds": latency, "inputTokens": sum(input_values) if input_values else None,
                            "outputTokens": sum(output_values) if output_values else None,
                            "estimatedUsd": str(total) if cost_values else None, "costCoverage": len(cost_values),
                            "upstreamEstimateUsd": str(sum(upstream)) if upstream else None,
                            "upstreamEstimateCoverage": len(upstream),
                            "estimatedUsdPerPass": str(total/passed) if complete_cost and passed else None}
    lines.extend(["", "## 逐次结果", "", "| 分组 | 用例 | 次数 | 结果 | 缺少证据工具 | 判分依据 |",
                  "|---|---|---:|---|---|---|"])
    for row in rows:
        held = "（留出）" if cases[row["case"]].get("holdout") else ""
        status = {True: "通过", False: "失败", None: "待评分"}[row.get("passed")]
        reason = row.get("review", {}).get("reason", row.get("error", row["status"])).replace("|", "／").replace("\n", " ")
        lines.append(f"| {row['group']} | {row['case']}{held} | {row['attempt']} | {status} | "
                     f"{', '.join(row.get('missingTools', [])) or '—'} | {reason} |")
    (args.output / "report.md").write_text("\n".join(lines)+"\n", encoding="utf-8")
    write(args.output / "summary.json", summaries)
    write(args.output / "results.json", rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    runner = sub.add_parser("run")
    runner.add_argument("--model", choices=("offline", *MODELS), default="offline")
    runner.add_argument("--prompt", choices=PROMPTS, default="current")
    runner.add_argument("--repeat", type=int, default=3)
    runner.add_argument("--workers", type=int, default=1)
    runner.add_argument("--case", action="append", default=[])
    runner.add_argument("--holmes-url", default="http://127.0.0.1:5050")
    runner.add_argument("--output", type=Path, required=True)
    for command in ("review", "report"):
        action = sub.add_parser(command)
        action.add_argument("--output", type=Path, required=True)
        action.add_argument("--file", type=Path, required=command == "review")
    args = parser.parse_args()
    if args.command == "run" and (args.repeat < 1 or args.workers < 1):
        parser.error("repeat and workers must be positive")
    {"run": run, "review": review, "report": report}[args.command](args)


if __name__ == "__main__":
    main()
