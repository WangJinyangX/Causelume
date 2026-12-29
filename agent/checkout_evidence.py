"""Normalize demo snapshot evidence and provide deterministic offline findings."""
import re
from datetime import datetime

from flask import abort

from observability import DEMO, EVENTS


def is_timestamp(value):
    if not isinstance(value, str) or len(value) > 40:
        return False
    try:
        return datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def freeze_checkout(snapshot):
    if not isinstance(snapshot, dict) or snapshot.get("service") != "checkout":
        abort(502, "快照来源无效")
    snapshot_id, at = snapshot.get("snapshotId"), snapshot.get("sampledAt")
    count, errors = snapshot.get("requests"), snapshot.get("errors")
    if (not isinstance(snapshot_id, str) or not re.fullmatch(r"[a-f0-9]{32}", snapshot_id)
            or not is_timestamp(at) or type(count) is not int or type(errors) is not int
            or not 0 <= errors <= count <= 50 or "latestError" not in snapshot):
        abort(502, "快照字段无效")
    row = snapshot["latestError"]
    if errors:
        if (not isinstance(row, dict) or type(row.get("status")) is not int or not 500 <= row["status"] <= 599
                or not is_timestamp(row.get("at")) or not isinstance(row.get("id"), str)
                or not re.fullmatch(r"[a-f0-9]{32}", row["id"])
                or not isinstance(row.get("event"), str) or not 0 < len(row["event"]) <= 128):
            abort(502, "快照缺少有效错误日志")
        snapshot["latestError"] = {key: row[key] for key in ("at", "id", "status", "event")}
        row = snapshot["latestError"]
        if row["event"] not in EVENTS:
            row["event"] = "unclassified"
    elif row is not None:
        abort(502, "快照错误计数与日志不一致")
    if count == 0:
        abort(422, "尚无 checkout 请求样本")
    evidence = [{"source": "checkout:/metrics", "detail": f"{at} 最近 {count} 次请求，5xx 共 {errors} 次。"}]
    if row is not None:
        detail = f'{row["at"]} request={row["id"]} status={row["status"]} event={row["event"]}'
        evidence.append({"source": "checkout:/logs", "detail": detail})
    return {"snapshotId": snapshot_id, "sampledAt": at, "service": "checkout", "sourceId": DEMO["id"],
            "evidence": evidence}, snapshot


def offline_analysis(snapshot):
    latest_error = snapshot["latestError"]
    if latest_error is None:
        return (f"最近 {snapshot['requests']} 次请求未发现 5xx。",
                "近期样本无法确认持续恢复或解释更早的告警。", "人工核对告警时间及最新业务请求。")
    if latest_error["event"] == "pool_exhausted":
        return (f"最近 {snapshot['requests']} 次请求中有 {snapshot['errors']} 次 5xx。"
                f"最新错误为 HTTP {latest_error['status']}，pool_exhausted 提示资源池压力。",
                "单条日志无法确认池的类型、耗尽原因、影响是否持续或其他错误是否同源。",
                "按错误请求和发生时段核对资源占用时长、释放路径与池容量，处理后重新访问 /checkout 并人工验证指标。")
    return "5xx 的具体原因待确认。", "当前日志未提供可归因的连接池错误。", "人工比对错误请求与同一时段日志。"
