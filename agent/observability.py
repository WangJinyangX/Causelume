"""Freeze observations from operator-registered endpoints before diagnosis."""
import ipaddress
import json
import math
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4

from flask import abort

import skywalking


DEMO = {"id": "checkout-demo", "name": "Checkout 演示窗口", "type": "demo"}
LABEL = re.compile(r"[A-Za-z0-9_.-]{1,80}", re.ASCII)
SOURCE_ID = re.compile(r"[A-Za-z0-9_.-]{1,64}", re.ASCII)
PROM, LOKI = "prometheus", "loki"
SKY = "skywalking"
SIGNALS = {"min_up", "requests", "errors", "mean_seconds"}
LOG_LIMIT = 3


class SourceError(Exception):
    """A publishable failure reason, without URLs, credentials or body contents."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def sources(profile):
    return {"metrics": PROM, "logs": LOKI, **({"traces": SKY} if SKY in profile else {})}


def load_sources():
    registry = {DEMO["id"]: DEMO} if os.environ.get("DEMO_URL") else {}
    location = os.environ.get("SOURCE_REGISTRY_FILE")
    if not location:
        return registry
    profiles = json.loads(Path(location).read_text(encoding="utf-8"))
    if not isinstance(profiles, list) or len(profiles) > 64:
        raise ValueError("Expected a list of up to 64 registered source profiles")
    secret_dir = Path(os.environ.get("SOURCE_SECRET_DIR", "/run/secrets")).resolve()
    endpoint_modes = {}
    for p in profiles:
        if (not isinstance(p, dict) or not {"id", "name", PROM, LOKI} <= p.keys() <= {"id", "name", PROM, LOKI, SKY, "teamScoped"}
                or type(p.get("teamScoped", False)) is not bool or not isinstance(p["id"], str) or not SOURCE_ID.fullmatch(p["id"])
                or p["id"] in registry or p["id"] == DEMO["id"]
                or not isinstance(p["name"], str) or not 1 <= len(p["name"]) <= 100):
            raise ValueError("Invalid or duplicate source profile")
        for kind in sources(p).values():
            endpoint = p[kind]
            if not isinstance(endpoint, dict) or not {"url"} <= endpoint.keys() <= {"url", "secretFile"}:
                raise ValueError("Invalid source endpoint configuration")
            url = urlsplit(endpoint["url"])
            if (url.scheme not in {"http", "https"} or not url.hostname or url.username is not None
                    or url.password is not None or url.query or url.fragment or url.path not in ("", "/")
                    or url.hostname.lower() == "metadata.google.internal"):
                raise ValueError("Expected a registered HTTP origin without credentials, path or query")
            try:
                address = ipaddress.ip_address(url.hostname)
            except ValueError:
                address = None
            if address and (address.is_link_local or address.is_unspecified or address.is_multicast):
                raise ValueError("Link-local, multicast and unspecified source addresses are disallowed")
            endpoint["url"] = endpoint["url"].rstrip("/")
            mode_key = kind, url.scheme, url.hostname, url.port or (443 if url.scheme == "https" else 80)
            scoped = p.get("teamScoped", False)
            if endpoint_modes.setdefault(mode_key, scoped) != scoped:
                raise ValueError("A shared source origin cannot also be configured without a team selector")
            if "secretFile" in endpoint:
                if url.scheme != "https":
                    raise ValueError("A source using a credential requires HTTPS")
                path = Path(endpoint["secretFile"]).resolve()
                if not path.is_relative_to(secret_dir):
                    raise ValueError("A source credential must be under SOURCE_SECRET_DIR")
                endpoint["secretFile"] = path
        registry[p["id"]] = {**p, "type": "prometheus-loki"}
    return registry


def get_json(endpoint, path, params):
    headers = {"Accept": "application/json"}
    if "secretFile" in endpoint:
        try:
            value = endpoint["secretFile"].read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            raise SourceError("只读凭据不可用") from None
        if not re.fullmatch(r"[\x21-\x7e]{1,4096}", value):
            raise SourceError("只读凭据格式无效")
        headers["Authorization"] = "Bearer " + value
    req = Request(endpoint["url"] + path + "?" + urlencode(params), headers=headers)
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=4) as response:
            data = response.read(131073)
        if len(data) > 131072:
            raise SourceError("源响应超过 128 KiB")
        result = json.loads(data)
        if not isinstance(result, dict) or (path != skywalking.SEARCH and result.get("status") != "success"):
            raise SourceError("数据源拒绝查询")
        return result
    except HTTPError as exc:
        raise SourceError(f"查询失败（HTTP {exc.code}）") from None
    except (URLError, OSError, HTTPException):
        raise SourceError("数据源不可达、超时或响应中断") from None
    except (ValueError, RecursionError):
        raise SourceError("数据源 JSON 无效") from None


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def target(service, environment, *, profile=None, team=None):
    if not all(isinstance(v, str) and LABEL.fullmatch(v) for v in (service, environment)):
        abort(400, "service 和 environment 必须为 1–80 位 ASCII 标签")
    labels = {"service": service, "environment": environment}
    scoped = profile is not None and profile.get("teamScoped", False)
    if scoped:
        if not isinstance(team, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", team):
            abort(422, "共享数据源需要有效的团队范围")
        labels["team"] = team
    elif team is not None:
        abort(422, "数据源未配置团队范围")
    return labels


def selector(labels):
    return ",".join(f'{key}="{value}"' for key, value in labels.items())


def check_profile(profile, labels):
    match = selector(labels)
    end = datetime.now(timezone.utc).replace(microsecond=0)
    start = end - timedelta(minutes=5)

    def check(kind):
        checked = {"source": kind, "checkedAt": end.isoformat()}
        if kind == SKY:
            view = read_view(kind, profile, labels, start, end)
            return {**checked, "windowStart": view["windowStart"], "windowEnd": view["windowEnd"],
                    "status": "error" if "error" in view else "ok",
                    "sampleStatus": "unavailable" if "error" in view else "present" if view["samples"] else "empty",
                    "detail": view.get("error", "查询成功，有匹配调用" if view["samples"] else "当前范围无匹配调用")}
        if kind == PROM:
            path, params = "/api/v1/query", {
                "query": f"up{{{match}}}", "time": checked["checkedAt"], "limit": 1, "timeout": "2s"}
        else:
            checked.update(windowStart=start.isoformat(), windowEnd=end.isoformat())
            path, params = "/loki/api/v1/query_range", {
                "query": "{" + match + "}", "limit": 1,
                "start": int(start.timestamp()) * 10**9, "end": int(end.timestamp()) * 10**9}
        try:
            result = get_json(profile[kind], path, params)
            expected = "vector" if kind == PROM else "streams"
            data = result.get("data")
            if not isinstance(data, dict) or data.get("resultType") != expected or not isinstance(data.get("result"), list):
                raise SourceError("查询返回结构无效")
            if kind == LOKI and any(not isinstance(row, dict) or not isinstance(row.get("values"), list)
                                    for row in data["result"]):
                raise SourceError("日志流结构无效")
            found = bool(data["result"]) if kind == PROM else any(row["values"] for row in data["result"])
            return {**checked, "status": "ok", "sampleStatus": "present" if found else "empty",
                    "detail": "查询成功，有匹配样本" if found else "查询成功，当前范围无匹配样本"}
        except SourceError as exc:
            return {**checked, "status": "error", "sampleStatus": "unavailable", "detail": str(exc)}

    kinds = sources(profile).values()
    with ThreadPoolExecutor(max_workers=len(kinds)) as executor:
        return list(executor.map(check, kinds))


def seconds(value):
    if not isinstance(value, str) or len(value) > 40:
        abort(400, "缺少带时区的采样时间")
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        abort(400, "采样时间格式错误")
    if dt.tzinfo is None:
        abort(400, "采样时间必须包含时区")
    return dt.astimezone(timezone.utc)


def metric_query(labels, duration):
    # PromQL range selectors have an open left bound. Loki receives the same (start,end] window.
    def counter(metric, extra=""):
        return f'sum(increase({metric}{{{labels},uri!~"/actuator.*"{extra}}}[{duration}ms]))'
    count = counter("http_server_requests_seconds_count")
    elapsed = counter("http_server_requests_seconds_sum")
    signals = {
        "min_up": f"min(min_over_time(up{{{labels}}}[{duration}ms]))",
        "requests": count,
        "errors": counter("http_server_requests_seconds_count", ',status=~"5.."'),
        "mean_seconds": f"{elapsed} / ({count} > 0)",
    }
    return " or ".join(f'label_replace(({expr}), "signal", "{key}", "", "")' for key, expr in signals.items())


# Only known non-secret fields from structured application logs are retained. Free-form
# lines are classified locally: arbitrary log text can contain credentials in any format.
EVENTS = {
    "dependency_timeout", "connection_refused", "request_failed", "slow_request",
    "pool_exhausted", "checkout_ok", "upstream_unavailable", "health_ok",
}


def safe_log(line):
    try:
        obj = json.loads(line)
    except (ValueError, RecursionError):
        obj = None
    if isinstance(obj, dict):
        event = obj.get("event")
        safe = {"event": event if isinstance(event, str) and event in EVENTS else "unclassified"}
        level = obj.get("level")
        if isinstance(level, str) and level.upper() in {"TRACE", "DEBUG", "INFO", "WARN", "ERROR", "FATAL"}:
            safe["level"] = level.upper()
        for key, maximum in (("status", 599), ("duration_ms", 86400000)):
            if type(obj.get(key)) is int and 0 <= obj[key] <= maximum:
                safe[key] = obj[key]
        return safe
    return {"event": "unclassified", "format": "unstructured"}


def new_view(kind, labels, start, end):
    match = selector(labels)
    duration = (end - start) // timedelta(milliseconds=1)
    if kind == SKY:
        query = skywalking.query(labels)
    else:
        query = metric_query(match, duration) if kind == PROM else "{" + match + "}"
    return {"source": kind, "query": query, "windowStart": start.isoformat(timespec="milliseconds"),
            "windowEnd": end.isoformat(timespec="milliseconds"), "samples": [], "truncated": False}


def set_log_samples(view, entries):
    view["truncated"] = len(entries) > LOG_LIMIT
    for ns, line in sorted(entries, key=lambda r: r[0], reverse=True)[:LOG_LIMIT]:
        view["samples"].append({"timestampNs": str(ns), **safe_log(line)})


def finish_view(view, warnings=False):
    samples = view["samples"]
    if view["source"] == PROM:
        view["missingSignals"] = sorted(SIGNALS - {row["signal"] for row in samples})
    partial = warnings or view["truncated"] or (samples and view.get("missingSignals"))
    view.update(status="ok" if samples else "empty", completeness="partial" if partial else "complete")


def read_view(kind, profile, labels, start, end):
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    start_ms, end_ms = ((instant - epoch) // timedelta(milliseconds=1) for instant in (start, end))
    view = new_view(kind, labels, start, end)
    try:
        if kind == PROM:
            reply = get_json(profile[kind], "/api/v1/query", {"query": view["query"], "time": view["windowEnd"], "timeout": "3s"})
            data = reply["data"]
            if data["resultType"] != "vector" or not isinstance(data["result"], list) or len(data["result"]) > 4:
                raise SourceError("指标结果类型或数量异常")
            for row in data["result"]:
                name = row["metric"]["signal"]
                if name not in SIGNALS:
                    raise SourceError("指标信号无效")
                if row["value"][0] != end_ms / 1000:
                    raise SourceError("指标计算时间与查询窗口不符")
                number = float(row["value"][1])
                if not math.isfinite(number) or number < 0:
                    raise SourceError("指标样本数值无效")
                view["samples"].append({"signal": name, "value": number})
        elif kind == SKY:
            reply = skywalking.collect(get_json, profile[kind], view, labels, start_ms, end_ms)
        else:
            reply = get_json(profile[kind], "/loki/api/v1/query_range", {
                "query": view["query"], "start": start_ms * 1000000 + 1, "end": end_ms * 1000000 + 1,
                "direction": "backward", "limit": LOG_LIMIT + 1})
            data = reply["data"]
            if data["resultType"] != "streams" or not isinstance(data["result"], list):
                raise SourceError("日志结果类型无效")
            entries = []
            for stream in data["result"]:
                stream_labels = stream["stream"]
                if not isinstance(stream_labels, dict) or any(
                        stream_labels.get(key) != value for key, value in labels.items()):
                    raise SourceError("日志流的服务或环境标签与查询不符")
                for stamp, line in stream["values"]:
                    ns = int(stamp)
                    if not (start_ms * 1000000 < ns <= end_ms * 1000000) or not isinstance(line, str):
                        raise SourceError("日志时间或内容无效")
                    entries.append((ns, line))
            set_log_samples(view, entries)
        finish_view(view, bool(reply.get("warnings")))
    except (SourceError, KeyError, IndexError, TypeError, ValueError) as exc:
        view.update(status="error", completeness="partial", samples=[],
                    error=str(exc) if isinstance(exc, SourceError) else "采样数据结构无效")
    view["collectedAt"] = timestamp()
    return view


def observe(profile, body):
    labels = target(body.get("service"), body.get("environment"), profile=profile, team=body.get("team"))
    start, end = seconds(body.get("windowStart")), seconds(body.get("windowEnd"))
    # Freeze a common millisecond boundary across sources.
    start = start.replace(microsecond=start.microsecond // 1000 * 1000)
    end = end.replace(microsecond=end.microsecond // 1000 * 1000)
    if not timedelta(0) < end - start <= timedelta(hours=24):
        abort(400, "采样窗口须大于零且不超过 24 小时")
    sampled_at = timestamp()
    effective_end = min(end, datetime.fromisoformat(sampled_at))
    requested = {"start": start.isoformat(timespec="milliseconds"), "end": end.isoformat(timespec="milliseconds")}
    kinds = sources(profile)
    if start < effective_end:
        with ThreadPoolExecutor(max_workers=len(kinds)) as executor:
            jobs = {key: executor.submit(read_view, kind, profile, labels, start, effective_end)
                    for key, kind in kinds.items()}
            views = {key: job.result() for key, job in jobs.items()}
    else:
        # No elapsed interval exists. In particular, never send a zero-length range to Prometheus.
        views = {key: {"source": kind, "query": None, "windowStart": None, "windowEnd": None, "collectedAt": None,
                       "status": "pending", "samples": [], "truncated": False, "completeness": "partial"}
                 for key, kind in kinds.items()}
    return freeze_observations(uuid4().hex, sampled_at, profile["id"], labels, requested, views)


def freeze_observations(snapshot_id, sampled_at, source_id, labels, requested, views):
    start, end = views["metrics"]["windowStart"], views["metrics"]["windowEnd"]
    effective = {"start": start, "end": end} if end else None
    pending = end != requested["end"]
    for view in views.values():
        view["windowPending"] = pending
        if pending:
            view["completeness"] = "partial"
    if all(v["status"] == "empty" and v["completeness"] == "complete" for v in views.values()):
        state = "empty"
    else:
        state = "complete" if all(v["status"] == "ok" and v["completeness"] == "complete"
                                  for v in views.values()) else "partial"
    return {"snapshotId": snapshot_id, "sampledAt": sampled_at, **labels, "sourceId": source_id,
            "requestedRange": requested, "effectiveRange": effective, "windowStart": start,
            "windowEnd": end, "completeness": state, "observations": views,
            "limitation": "申请窗口含未来时段，只能分析采样时已发生的部分。" if pending else None,
            "evidence": [{"source": v["source"], "detail": json.dumps(
                {k: v[k] for k in ("status", "truncated", "samples", "error") if k in v},
                ensure_ascii=False, separators=(",", ":"))} for v in (views["metrics"], views["logs"])]}


def interpret(snapshot):
    views = snapshot["observations"]
    values = {row["signal"]: row["value"] for row in views["metrics"]["samples"]}
    events = {entry["event"] for entry in views["logs"]["samples"]}
    clues = []
    if values.get("min_up") == 0:
        clues.append("窗口内出现 Prometheus 抓取失败")
    if values.get("requests") == 0:
        clues.append("窗口内没有请求增量，不能据此判断服务健康")
    elif "requests" in values:
        clues.append(f"HTTP 请求增量 {values['requests']:g}")
    if "errors" in values:
        clues.append(f"HTTP 5xx 增量 {values['errors']:g}")
    if values.get("mean_seconds", 0) > 1:
        clues.append(f"窗口平均请求耗时 {values['mean_seconds']:g} 秒，超过 1 秒")
    if events:
        clues.append("脱敏日志事件 " + "、".join(sorted(events)))
    if "dependency_timeout" in events:
        clues.append("依赖读取或调用超时")
    if "connection_refused" in events:
        clues.append("依赖连接被拒绝")
    limits = []
    if "traces" in views and views["traces"]["samples"]:
        spans = views["traces"]["samples"]
        clues.append("同窗调用样本 " + "、".join(
            f'{row["kind"]} {row["event"]}' + (f' HTTP {row["status"]}' if "status" in row else "")
            for row in spans))
        limits.append("同窗调用和日志未按请求标识关联")
    for view in views.values():
        if view["status"] == "error":
            limits.append(view["source"] + " 查询失败")
        elif view["status"] == "empty":
            limits.append(view["source"] + " 无样本")
        if view["truncated"]:
            limits.append(view["source"] + " 样本截断")
    if snapshot.get("limitation"):
        limits.append(snapshot["limitation"])
    limits.append("窗口平均数不能代表尾延迟，有限样本无法确认根因或恢复。")
    scope = " / ".join(snapshot[k] for k in ("team", "service", "environment") if k in snapshot)
    next_step = f"在授权范围内人工核对 {scope} 的采集端点，查阅完整原始日志，按同一请求关联依赖和耗时分布。"
    if snapshot.get("limitation"):
        next_step += "待窗口结束后补采。"
    else:
        next_step += "核对真实业务请求，处理后重新采样并与前窗对照。"
    return (scope + "　" + ("；".join(clues) or "当前证据不足以定位故障。"),
            "；".join(limits), next_step)
