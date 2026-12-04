#!/usr/bin/env python3
"""Apply or clear one-line comments on a cluster's ClickStack tables, for the SQL arm that has no skill.

The "SQL, schema comments only" arm (CHSQL_SKILL_VARIANT=none) gets no skill; the only description of the
data it can reach is the table and column comments that `list_tables` (mcp-clickhouse 0.7.0 reads them
from system.tables and system.columns) and `DESCRIBE` return. The text is deliberately minimal: at most one
sentence per table and one clause per column, the ServiceName values that partition the logs table, and
nothing about how to query. It follows the tier like the skills do: tier 0 text does not mention the
Kubernetes state records, tier 3 text does. `campaign.py` applies it before a pair whose agent asks for it
(CHSQL_SCHEMA_COMMENTS=true in agents.yaml) and clears it afterwards; every other arm never sees a comment.

  uv run python clickstack/schema_comments.py --tier 3 [--database c3] [--dry-run]
  uv run python clickstack/schema_comments.py --clear [--database c3]

Credentials come from $CLICKSTACK_ENV_FILE (default ~/.config/sregym/clickstack.env), like truncate.sh:
CLICKHOUSE_ENDPOINT, CLICKHOUSE_ADMIN_USER, CLICKHOUSE_ADMIN_PASSWORD; the database defaults to
$CLICKSTACK_DATABASE, then `default`.
"""
from __future__ import annotations

import argparse
import base64
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

LOG_KINDS = {
    # tier -> the record kinds in otel_logs beyond container logs, as (ServiceName value, what it is)
    0: [("k8s-events", "Kubernetes Events")],
    1: [("k8s-events", "Kubernetes Events"),
        ("k8s-objects", "Kubernetes object snapshots, one full manifest per object per minute as JSON in Body"),
        ("k8s-changes", "Kubernetes object changes, one record per create, update or delete with the object as JSON in Body")],
    2: [("k8s-events", "Kubernetes Events"),
        ("k8s-objects", "Kubernetes object snapshots of every kind, one full manifest per object per minute as JSON in Body"),
        ("k8s-changes", "Kubernetes object changes, one record per create, update or delete with the object as JSON in Body"),
        ("node-syslog", "node system logs")],
    3: [("k8s-events", "Kubernetes Events"),
        ("k8s-objects", "Kubernetes object snapshots of every kind, one full manifest per object per minute as JSON in Body"),
        ("k8s-changes", "Kubernetes object changes, one record per create, update or delete with the object as JSON in Body"),
        ("node-syslog", "node system logs"),
        ("node-state", "per-node kernel, network and kubelet configuration records, one per node per minute as JSON in Body and flattened into LogAttributes")],
}
LOG_KINDS[4] = LOG_KINDS[3]  # tier 4 ships tier 3 data


def _logs_comment(tier: int) -> str:
    kinds = LOG_KINDS[tier]
    listed = "; ".join(f"{what} under ServiceName '{name}'" for name, what in kinds)
    return f"Container stdout and stderr lines from every pod, with ServiceName the workload name, plus {listed}."


def _logs_columns(tier: int) -> dict[str, str]:
    names = [name for name, _ in LOG_KINDS[tier]]
    state = [n for n in names if n in ("k8s-objects", "k8s-changes", "node-state")]
    body = "the log line" + (f", or a JSON document for the {', '.join(state)} records" if state else "")
    attrs = "record attributes: k8s.event.reason, k8s.event.type, k8s.event.note, k8s.object.kind and k8s.object.name for Events"
    if "k8s-objects" in names:
        attrs += "; k8s.object.kind, k8s.object.name, k8s.object.uid and k8s.object.resource_version for object records; k8s.object.event (ADDED, MODIFIED, DELETED) for changes"
    if "node-state" in names:
        attrs += "; one key per setting for node-state records"
    return {
        "Timestamp": "record time, DateTime64",
        "TimestampTime": "record time rounded to the second, DateTime",
        "ServiceName": "workload name for container logs, or the record kind: " + ", ".join(names),
        "Body": body,
        "SeverityText": "log level when the line carried a recognisable one",
        "LogAttributes": attrs,
        "ResourceAttributes": "k8s.namespace.name, k8s.pod.name, k8s.container.name, k8s.node.name, k8s.container.restart_count, the workload names, and every pod label and annotation under its own key",
        "TraceId": "trace id when the line carried trace context",
        "SpanId": "span id when the line carried trace context",
    }


TRACES = (
    "Spans from the instrumented services, one row per span.",
    {
        "Timestamp": "span start time",
        "TraceId": "trace the span belongs to",
        "SpanId": "span id",
        "ParentSpanId": "parent span id, empty for a root span",
        "ServiceName": "service that emitted the span",
        "SpanName": "operation name",
        "SpanKind": "Server, Client, Internal, Producer or Consumer",
        "StatusCode": "STATUS_CODE_ERROR when the span failed",
        "StatusMessage": "error text when the span failed",
        "Duration": "span duration in nanoseconds",
        "SpanAttributes": "span attributes such as http.status_code, rpc.method, net.peer.name",
        "ResourceAttributes": "resource attributes, including k8s.namespace.name and k8s.pod.name when known",
    },
)
METRIC_COMMON = {
    "TimeUnix": "sample time",
    "MetricName": "metric name",
    "Attributes": "metric labels",
    "ResourceAttributes": "k8s.namespace.name, k8s.pod.name, k8s.container.name, k8s.node.name, service.instance.id and other resource attributes",
    "ServiceName": "collector, scrape job or probe job that produced the sample",
}
METRICS = {
    "otel_metrics_gauge": (
        "Gauge metrics, one row per sample: Kubernetes cluster and object state (k8s.*), pod, container and node usage, host system.* metrics, probe results and application gauges.",
        {**METRIC_COMMON, "Value": "sampled value"},
    ),
    "otel_metrics_sum": (
        "Cumulative counters, one row per sample: k8s.pod.cpu.time, container.cpu.time, container_* totals, traces_span_metrics.calls and application counters.",
        {**METRIC_COMMON, "Value": "cumulative value since the series started"},
    ),
    "otel_metrics_histogram": (
        "Histogram metrics, one row per sample: traces_span_metrics.duration, probe durations and application histograms.",
        {**METRIC_COMMON, "Count": "number of observations in the sample", "Sum": "sum of the observations",
         "BucketCounts": "per-bucket counts aligned with ExplicitBounds", "ExplicitBounds": "upper bounds of the buckets"},
    ),
}


def comments(tier: int) -> dict[str, tuple[str, dict[str, str]]]:
    """table -> (table comment, {column: comment}) for a tier."""
    if tier not in LOG_KINDS:
        raise ValueError(f"unknown tier {tier}")
    return {"otel_logs": (_logs_comment(tier), _logs_columns(tier)), "otel_traces": TRACES, **METRICS}


def _quote(text: str) -> str:
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


def statements(tier: int | None, database: str) -> list[str]:
    """The ALTER statements that apply the tier's comments, or clear every comment when tier is None."""
    out = []
    plan = comments(tier) if tier is not None else {t: ("", {c: "" for c in cols}) for t, (_, cols) in comments(3).items()}
    for table, (table_comment, cols) in plan.items():
        # ALTER TABLE takes no IF EXISTS on the table (ClickHouse rejects it with a syntax error); a missing table
        # is reported by run() and skipped instead
        out.append(f"ALTER TABLE {database}.{table} MODIFY COMMENT {_quote(table_comment)}")
        for col, text in cols.items():
            out.append(f"ALTER TABLE {database}.{table} COMMENT COLUMN IF EXISTS {col} {_quote(text)}")
    return out


def _load_env_file(path: Path) -> dict[str, str]:
    env = {}
    if not path.is_file():
        return env
    for line in path.read_text().splitlines():
        line = line.strip()
        if "=" in line and not line.startswith("#"):
            k, _, v = line.partition("=")
            env[k.strip().removeprefix("export ").strip()] = v.strip().strip("'\"")
    return env


def run(sql: str, endpoint: str, user: str, password: str, timeout: int = 90) -> str:
    """Run one statement over ClickHouse HTTP. A missing table (code 60) is skipped with a note; any other
    error is raised with ClickHouse's message, which urllib's HTTPError alone does not show."""
    url = endpoint.rstrip("/") + "/?" + urllib.parse.urlencode({"alter_sync": "2"})
    req = urllib.request.Request(url, data=sql.encode(), method="POST")
    req.add_header("Authorization", "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode()
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="replace")
        if "Code: 60." in body:   # UNKNOWN_TABLE: this database has no such table, nothing to comment
            print(f"schema_comments: skipped, no such table: {sql.split(' ')[2]}", file=sys.stderr)
            return ""
        raise RuntimeError(f"ClickHouse rejected: {sql[:120]}... -> HTTP {exc.code}: {body[:400]}") from None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--tier", type=int, help="apply the comments for this tier (0 to 4)")
    mode.add_argument("--clear", action="store_true", help="remove every comment the script manages")
    ap.add_argument("--database", default=None, help="defaults to $CLICKSTACK_DATABASE, then 'default'")
    ap.add_argument("--env-file", default=os.environ.get("CLICKSTACK_ENV_FILE", str(Path.home() / ".config" / "sregym" / "clickstack.env")))
    ap.add_argument("--dry-run", action="store_true", help="print the statements, change nothing")
    args = ap.parse_args()
    env = {**_load_env_file(Path(args.env_file)), **os.environ}
    database = args.database or env.get("CLICKSTACK_DATABASE") or "default"
    stmts = statements(None if args.clear else args.tier, database)
    if args.dry_run:
        print("\n".join(stmts))
        return 0
    missing = [k for k in ("CLICKHOUSE_ENDPOINT", "CLICKHOUSE_ADMIN_USER", "CLICKHOUSE_ADMIN_PASSWORD") if not env.get(k)]
    if missing:
        print(f"schema_comments: missing {missing} in {args.env_file} or the environment", file=sys.stderr)
        return 1
    for sql in stmts:
        run(sql, env["CLICKHOUSE_ENDPOINT"], env["CLICKHOUSE_ADMIN_USER"], env["CLICKHOUSE_ADMIN_PASSWORD"])
    what = "cleared" if args.clear else f"applied tier {args.tier}"
    print(f"schema_comments: {what} on {len(stmts)} statements in {database}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
