# The SQL skill ablation (campaigns `phase1-ablation` and `phase2-ablation`)

Proposed 2 December 2026, after the study found the SQL arms and the ClickStack arms interchangeable in
accuracy at every tier. Not yet run; the fleet is stopped.

## The question

The SQL arms read a skill. Its data description (tables, columns, how the Kubernetes state records are stored
in the logs table, the metric families, the time-filter and LIMIT hygiene) is the same text, word for word, as
the ClickStack skill's. What differs is the query layer: where the ClickStack skill says which tool to call,
the SQL skill carries 14 example statements, ten of them in a "Query patterns" section that are one-line
stand-ins for about six ClickStack tools (service error rates from traces for `service_health`, error lines
and failing traces for `search`, counts by workload or event reason for `table`, normalised log bodies for
`event_patterns`, a trace as a tree for `trace_waterfall`, metric-name discovery for `list_metrics`), and four
that read the state records (latest manifest per object, recent changes, a config object, a node record). The
published comparison is therefore "tools plus a guide to the tools" against "recipes plus the same data
description", and it does not say how much of SQL's parity comes from the recipes.

Hypothesis to test: the recipes are what makes SQL match the tools; an agent given the data description
alone, or nothing but schema comments, will find the state records later or not at all, hit the result
caps more, and lose accuracy, most at tier 3 where the state recipes matter most.

## The two variants

Both are the telemetry-only SQL arm (no kubectl, diagnosis only, the same `mcp-clickhouse` 0.7.0 server,
the same read-only user, the same 500-row, 10 MB and 60-second caps) at tiers 0 and 3, under both harnesses.
The study's SQL arms are labelled **SQL with skill** from now on.

| variant | agents | what the agent is told | isolates |
|---|---|---|---|
| **SQL, description only** (`CHSQL_SKILL_VARIANT=desc`) | `claudecode_chsql_only_t0_desc`, `claudecode_chsql_only_t3_desc`, `codex_chsql_only_t0_desc`, `codex_chsql_only_t3_desc` | the clickhouse-sql skill with the "Query patterns" section and every example statement removed: tables and columns, the ServiceName values that partition `otel_logs`, the JSON-in-Body note, the field paths worth reading in manifests, the hygiene rules | the recipes |
| **SQL, schema comments only** (`CHSQL_SKILL_VARIANT=none`, `CHSQL_SCHEMA_COMMENTS=true`) | `claudecode_chsql_only_t0_bare`, `claudecode_chsql_only_t3_bare`, `codex_chsql_only_t0_bare`, `codex_chsql_only_t3_bare` | no skill; one-line comments on the tables and columns of the cluster's database, which `list_tables` and `DESCRIBE` return; the task prompt and the routing note say only that the tool queries the cluster's telemetry, which database it is in, and that the tables carry comments | the whole skill |

Mechanics. `clients/claudecode_chsql/skills/build_skills.py` now writes a second set of skills,
`tier{N}-desc/`, by stripping the sections rather than by hand, so the two variants cannot drift apart; a
test asserts that no `SELECT` survives and that the description markers do. `clickstack/schema_comments.py`
applies the comments with `ALTER TABLE ... MODIFY COMMENT` and `COMMENT COLUMN` and clears them with
`--clear`; `clickstack/campaign.py` applies them before a pair whose agent sets `CHSQL_SCHEMA_COMMENTS=true`
and clears them after it, so no other arm ever sees a comment. The routing notes of both variants are
generated with the cluster's database name, like the skills (`finish_cluster.sh` already runs the builder on
every runner). `mcp-clickhouse` 0.7.0 returns table and column comments from `list_tables`: its
`metadata.py` selects `comment` from `system.tables` and `system.columns` (verified in the PyPI source).

Word counts, full skill against description only: tier 0 1,155 against 750; tier 1 1,579 against 1,078;
tier 2 1,947 against 1,414; tier 3 2,214 against 1,641; tier 4 2,535 against 1,962.

## The schema comments

One sentence per table, one clause per column, no query or hygiene advice. Tier 0 names only the Events;
tier 1 adds the object snapshots and changes; tier 2 adds the node system logs; tier 3 (and 4) adds the
node-state records. The text for tiers 0 and 3 (`uv run python clickstack/schema_comments.py --tier N --dry-run`
prints the statements):

### tier 0

- `otel_logs`: Container stdout and stderr lines from every pod, with ServiceName the workload name, plus Kubernetes Events under ServiceName 'k8s-events'.
  - `Timestamp`: record time, DateTime64
  - `TimestampTime`: record time rounded to the second, DateTime
  - `ServiceName`: workload name for container logs, or the record kind: k8s-events
  - `Body`: the log line
  - `SeverityText`: log level when the line carried a recognisable one
  - `LogAttributes`: record attributes: k8s.event.reason, k8s.event.type, k8s.event.note, k8s.object.kind and k8s.object.name for Events
  - `ResourceAttributes`: k8s.namespace.name, k8s.pod.name, k8s.container.name, k8s.node.name, k8s.container.restart_count, the workload names, and every pod label and annotation under its own key
  - `TraceId`: trace id when the line carried trace context
  - `SpanId`: span id when the line carried trace context
- `otel_traces`: Spans from the instrumented services, one row per span.
  - `Timestamp`: span start time; `TraceId`: trace the span belongs to; `SpanId`: span id; `ParentSpanId`: parent span id, empty for a root span; `ServiceName`: service that emitted the span; `SpanName`: operation name; `SpanKind`: Server, Client, Internal, Producer or Consumer; `StatusCode`: STATUS_CODE_ERROR when the span failed; `StatusMessage`: error text when the span failed; `Duration`: span duration in nanoseconds; `SpanAttributes`: span attributes such as http.status_code, rpc.method, net.peer.name; `ResourceAttributes`: resource attributes, including k8s.namespace.name and k8s.pod.name when known
- `otel_metrics_gauge`: Gauge metrics, one row per sample: Kubernetes cluster and object state (k8s.*), pod, container and node usage, host system.* metrics, probe results and application gauges.
- `otel_metrics_sum`: Cumulative counters, one row per sample: k8s.pod.cpu.time, container.cpu.time, container_* totals, traces_span_metrics.calls and application counters.
- `otel_metrics_histogram`: Histogram metrics, one row per sample: traces_span_metrics.duration, probe durations and application histograms.
  - metric columns: `TimeUnix`: sample time; `MetricName`: metric name; `Attributes`: metric labels; `ResourceAttributes`: k8s.namespace.name, k8s.pod.name, k8s.container.name, k8s.node.name, service.instance.id and other resource attributes; `ServiceName`: collector, scrape job or probe job that produced the sample; `Value`: sampled value (gauge) or cumulative value since the series started (sum); `Count`: number of observations in the sample; `Sum`: sum of the observations; `BucketCounts`: per-bucket counts aligned with ExplicitBounds; `ExplicitBounds`: upper bounds of the buckets

### tier 3

The traces and metrics comments are the same as at tier 0. The logs table changes:

- `otel_logs`: Container stdout and stderr lines from every pod, with ServiceName the workload name, plus Kubernetes Events under ServiceName 'k8s-events'; Kubernetes object snapshots of every kind, one full manifest per object per minute as JSON in Body under ServiceName 'k8s-objects'; Kubernetes object changes, one record per create, update or delete with the object as JSON in Body under ServiceName 'k8s-changes'; node system logs under ServiceName 'node-syslog'; per-node kernel, network and kubelet configuration records, one per node per minute as JSON in Body and flattened into LogAttributes under ServiceName 'node-state'.
  - `ServiceName`: workload name for container logs, or the record kind: k8s-events, k8s-objects, k8s-changes, node-syslog, node-state
  - `Body`: the log line, or a JSON document for the k8s-objects, k8s-changes, node-state records
  - `LogAttributes`: record attributes: k8s.event.reason, k8s.event.type, k8s.event.note, k8s.object.kind and k8s.object.name for Events; k8s.object.kind, k8s.object.name, k8s.object.uid and k8s.object.resource_version for object records; k8s.object.event (ADDED, MODIFIED, DELETED) for changes; one key per setting for node-state records
  - the other columns as at tier 0

## The run plan

Twelve pairs: two variants, two tiers, three models (claude-opus-5-5 and claude-fable-5-2 under Claude
Code, gpt-6.1-sol under Codex). `clickstack/fleet/plan_phase3.py` writes the queue files; the generated
ones are committed under `clickstack/fleet/phase3/` (stage 1) and `clickstack/fleet/phase3-stage2/`
(stage 2), three attempts per problem, tier 3 pairs first. The campaign names are `phase1-ablation` for
stage 1 and `phase2-ablation` for stage 2: the app's Phase 1 and Phase 2 selectors match campaigns by the
`phase1-` and `phase2-` prefixes, so the Lite runs appear beside the other Lite runs and the 54-problem runs
beside phase 2, and the arms are listed with a red completeness dot before any attempt exists.

| stage | problems | attempts | fleet time | Claude cost | GPT |
|---|---|---|---|---|---|
| 1 | the 17 Lite problems | 12 pairs x 51 = 612 (408 Claude, 204 GPT) | about 5 hours per pair, 60 cluster-hours, one working day on eight clusters (four clusters carry two pairs) | 408 attempts at $0.7 to $1.2, about $300 to $500 | 204 attempts at roughly 0.4M to 0.9M tokens each, billed separately |
| 2 (if stage 1 shows a gap worth sizing) | the 54 further problems in chunks a, b, c | 12 pairs x 162 = 1,944 (1,296 Claude, 648 GPT) | about 16 hours per pair, 200 cluster-hours, a day and a half on eight clusters | about $900 to $1,550 | 648 attempts |

The decision after stage 1: if "description only" matches "SQL with skill" within noise, the recipes were
decoration and the tools-versus-SQL result stands as published. If it falls towards tier-0 levels because
the agent never finds the state records, the recipes were doing the work the tools do for ClickStack, and
the fair statement becomes "tools and recipes are interchangeable". "Schema comments only" bounds the whole
skill's contribution either way.

An optional fourth cell would complete a two-by-two: the ClickStack tools with the tool-selection section
removed from their skill. Not built; add it only if the fleet is restarted anyway.

## Commands

Everything below is to be run after this branch is merged into `clickstack` and pulled on the runners. Do
not start the fleet before deciding to run stage 1; the VMs are stopped with their disks kept.

Restart the fleet (gcloud lives in `~/Downloads/google-cloud-sdk/bin`, project `pmm-project-377716`, zone
`us-central1-a`; the VM names come from `clickstack/fleet/clusters.json`):

```
export PATH=$HOME/Downloads/google-cloud-sdk/bin:$PATH
python3 -c "import json; d=json.load(open('clickstack/fleet/clusters.json')); print(' '.join(v['runner'] + ' ' + ' '.join(v['nodes']) for v in d.values()))" \
  | xargs gcloud compute instances start --project pmm-project-377716 --zone us-central1-a
```

On every runner, once it is up: pull the merged code, rebuild the skills and the variant routing notes with
the cluster's database name, restart the MCP servers and probe the SQL server (the ClickStack proxy is not
needed for these arms but the preflight of other arms expects it):

```
cd ~/SREGym && git pull
export PATH=$HOME/.local/bin:$PATH
uv run python clients/claudecode_chsql/skills/build_skills.py "$CLICKSTACK_DATABASE"
sudo systemctl restart sregym-chsql-mcp sregym-mcp-proxy
bash clickstack/chsql_probe.sh
uv run python clickstack/schema_comments.py --tier 3 --dry-run | head -3   # statements only; nothing is written
```

Then copy each cluster's stage 1 queue to its runner as `~/fleet/queue` and start it (from the primary;
`setsid nohup ... < /dev/null & disown` is what survives the ssh session):

```
for c in c1 c2 c3 c4 c5 c6 c7 c8; do
  runner=$(python3 -c "import json; print(json.load(open('clickstack/fleet/clusters.json'))['$c']['runner'])")
  ssh -o StrictHostKeyChecking=no "$runner" "mkdir -p ~/fleet && cat > ~/fleet/queue" < clickstack/fleet/phase3/$c.queue
  ssh -o StrictHostKeyChecking=no "$runner" "cd ~/SREGym && setsid nohup bash clickstack/fleet/run_queue.sh ~/fleet/queue > ~/fleet-queue.log 2>&1 < /dev/null & disown"
done
bash clickstack/fleet/status.sh
```

Stage 2 is the same with `clickstack/fleet/phase3-stage2/<cluster>.queue`, chained behind stage 1 with
`chain_queue.sh` or started after it. Collection, loading and the report are unchanged: `collect.sh`,
`load_results.py`, `report.py`; the hourly job on the primary does all three once re-enabled. The web app
needs a redeploy (`vercel --prod --scope daleclickhousecs-projects`) to pick up the new family labels.

## The analysis

Against the SQL-with-skill arm and the ClickStack-only arm at the same tier, per model and pooled, on the
Lite problems first and on the 71 later:

- pass@1 and pass@3, with the saturation switch on and off (the 13 problems that separate agents are where a
  gap would show);
- failure modes from the judge checklist: a rise in "gave up" or "no component named" means the agent could
  not reach the data, a rise in "wrong component" means it read the symptoms and not the state;
- tokens and cost per attempt, calls per attempt, and the share of calls that are discovery
  (`list_tables`, `DESCRIBE`, `SELECT DISTINCT`, `mapKeys`) rather than evidence;
- calls that hit the result caps (error 396) and the time lost to them;
- whether and when each attempt first reads the `k8s-objects` or `k8s-changes` records (the telemetry-area
  flags in the attempts table give this directly), against the with-skill arm where 97 percent of tier 1
  and higher attempts do;
- time to diagnosis when correct.

The tool-usage note (`clickstack/notes/tool-usage.md`) has the with-skill baselines: SQL-only attempts make
12 to 15 queries, half or more of them on the state tables from tier 1 up, and a change or object record is
the last thing read before 37 percent of their correct diagnoses.
