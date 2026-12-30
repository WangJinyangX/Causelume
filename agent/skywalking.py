"""Read only bounded, scoped OTLP span samples from SkyWalking TraceQL."""
import re

SEARCH = "/otlp/api/search"
LIMIT = 3
RESOURCE = {"service": "service.name", "environment": "deployment.environment.name", "team": "service.namespace"}
KINDS = {"SPAN_KIND_" + k for k in ("SERVER", "CLIENT", "INTERNAL", "CONSUMER", "PRODUCER", "UNSPECIFIED")}


def query(labels):
    return "{" + " && ".join(f'resource.{RESOURCE[k]}="{v}"' for k, v in labels.items()) + "}"


def integer(value):
    if type(value) is int or isinstance(value, str) and re.fullmatch("[0-9]{1,19}", value):
        return int(value)
    raise ValueError("invalid OTLP integer")


def sample(span, labels, start_ns, end_ns):
    attrs = {}
    for attr in span["attributes"]:
        name = attr["key"]
        if name in attrs:
            raise ValueError("ambiguous span attribute")
        attrs[name] = attr["value"]
    if any(attrs[RESOURCE[k]] != {"stringValue": v} for k, v in labels.items()):
        raise ValueError("span outside requested scope")
    when = integer(span["startTimeUnixNano"])
    duration = integer(span["durationNanos"])
    if not start_ns < when <= end_ns or duration <= 0 or when + duration > end_ns:
        return None
    status = attrs["status"]["stringValue"]
    kind = attrs["span.kind"]["stringValue"]
    if status not in ("ok", "error", "unset") or kind not in KINDS:
        raise ValueError("invalid span status or kind")
    # Never expose raw attributes, trace identifiers, names, root or service statistics.
    row = {"timestampNs": str(when), "event": "span_" + status,
           "kind": kind.removeprefix("SPAN_KIND_"), "duration_ms": duration / 1_000_000}
    if "http.response.status_code" in attrs:
        code = integer(attrs["http.response.status_code"]["intValue"])
        if not 100 <= code <= 599:
            raise ValueError("invalid HTTP response code")
        row["status"] = code
    return row


def collect(fetch, endpoint, view, labels, start_ms, end_ms):
    # TraceQL bounds are seconds. Recheck each span at the snapshot's exact boundaries.
    reply = fetch(endpoint, SEARCH, {"q": view["query"], "start": start_ms // 1000 - 1,
                                    "end": end_ms // 1000 + 1, "limit": LIMIT + 1, "spss": LIMIT + 1})
    traces = reply["traces"]
    if "error" in reply or not isinstance(traces, list) or len(traces) > LIMIT + 1:
        raise ValueError("invalid trace list")
    partial = len(traces) > LIMIT
    rows = []
    for trace in traces:
        groups = trace["spanSets"]
        if not isinstance(groups, list) or len(groups) != 1:
            raise ValueError("expected a single span set")
        group = groups[0]
        spans = group["spans"]
        if not isinstance(spans, list) or not 1 <= len(spans) <= LIMIT + 1:
            raise ValueError("invalid span list")
        partial |= integer(group["matched"]) != len(spans)
        for span in spans:
            row = sample(span, labels, start_ms * 1000000, end_ms * 1000000)
            if row is None:
                partial = True
            else:
                rows.append(row)
    view["truncated"] = partial or len(rows) > LIMIT
    view["samples"] = sorted(rows, key=lambda row: int(row["timestampNs"]), reverse=True)[:LIMIT]
    return reply
