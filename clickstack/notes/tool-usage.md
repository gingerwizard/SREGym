# Tool usage in phase 2

Scope: the `phase2` campaign (the 54 problems outside Lite), the three study
models (claude-fable-5-2, claude-opus-5-5, gpt-6.1-sol), 8,748 judged attempts
in 8,703 run directories (45 attempts share a directory with another and are
counted with it).
Calls are counted in the diagnosis stage only: every call before the first one
that carries a non-empty solution text (the submission itself, or the file or
heredoc that prepares it). That boundary was found in 8,568 attempts; the other
135 are counted whole. 125,003 calls.

Source: `sregym_results.tool_calls`, read with `FINAL`. The hourly loader
re-inserted every call on each run, so the raw table holds each call about 2.7
times (566,269 rows for 213,423 calls). The attempts views already deduplicate;
anything that reads `tool_calls` directly (including the SQL tab presets) must
add `FINAL` or count `uniqExact(run_dir, i)`.

## Calls per attempt

| arm group | attempts | calls | kubectl | MCP | other shell | Skill / ToolSearch |
|---|---|---|---|---|---|---|
| stock | 483 | 6.6 | 5.8 | 0 | 0.8 | 0 |
| kubectl + ClickStack (t2, t3, t4) | 1,457 | 12.6 | 5.0 | 5.6 | 1.2 | 0.7 |
| kubectl + SQL (t2, t3, t4) | 1,454 | 10.5 | 4.6 | 4.3 | 0.8 | 0.8 |
| ClickStack only (t0 to t4) | 2,413 | 15.2 | 0 | 12.4 | 1.2 | 1.6 |
| SQL only (t0 to t4) | 2,413 | 15.5 | 0 | 13.3 | 0.8 | 1.4 |
| stock telemetry MCP (Prometheus, Loki, Jaeger) | 483 | 28.7 | 0 | 21.8 | 6.1 | 0.8 |

A telemetry path beside kubectl barely reduces kubectl use (5.8 to 5.0 or 4.6
calls per attempt) and roughly doubles the number of calls.

## Which tools are used

"% attempts" is the share of attempts, in the arms that have the tool, that
call it at least once. "calls" is per attempt in those arms.

ClickStack MCP, 8 arms, 3,870 attempts, about 38,000 calls:

| tool | % attempts | calls / attempt | share of ClickStack calls | errors | used for |
|---|---|---|---|---|---|
| clickstack_search | 73% | 2.8 | 29% | 5.2% | logs 41%, changes 30%, events 19% |
| clickstack_sql | 68% | 2.1 | 22% | 3.9% | changes 39%, objects 30%, events 15% |
| clickstack_table | 76% | 1.4 | 14% | 0.8% | events 36%, metrics 28%, traces 17% |
| clickstack_describe_source | 33% | 1.0 | 10% | 0.2% | discovery |
| clickstack_service_health | 80% | 0.9 | 9% | 1.3% | first look at the services |
| clickstack_list_sources | 85% | 0.9 | 9% | 0% | discovery |
| clickstack_describe_metric | 32% | 0.4 | 4% | 0% | discovery |
| clickstack_trace_waterfall | 22% | 0.2 | 2% | 0% | one trace |
| clickstack_timeseries | 5% | 0.1 | 0.6% | 0% | metrics 62%, traces 31% |
| clickstack_event_patterns | 4% | <0.1 | 0.5% | 21% | logs 55%, events 32% |
| clickstack_list_metrics | 2% | <0.1 | 0.3% | 1% | |
| emerging_signals, event_deltas, describe_table, trace_top_time_consuming_operations, get_source_filter_values | <1% | 0 | 0 | | |

Nine tools see regular use; three of them are discovery. Discovery costs
2.4 calls per attempt in the ClickStack-only arms and 1.9 beside kubectl.

SQL MCP (mcp-clickhouse), 8 arms, 3,867 attempts:

| tool | % attempts | calls / attempt | errors | used for |
|---|---|---|---|---|
| run_query | 88% | 9.9 | 1.4% | changes 22%, traces 19%, metrics 18%, objects, events, logs |
| list_tables | 2% | 0.1 | 0% | |

Stock telemetry MCP, 1 arm, 483 attempts:

| tool | % attempts | calls / attempt | errors |
|---|---|---|---|
| get_metrics (PromQL) | 100% | 12.4 | 1.3% |
| get_logs (LogQL) | 99% | 6.0 | 20% |
| get_alerts | 100% | 1.2 | 13% |
| get_traces | 50% | 0.9 | 37% |
| get_services | 54% | 0.6 | 8% |
| get_label_values | 25% | 0.4 | 12% |
| get_dependency_graph | 11% | 0.1 | 14% |

kubectl, 7 arms, 3,394 attempts:

| verb | % attempts | calls / attempt | errors |
|---|---|---|---|
| get pod | 100% | 1.6 | 5.6% |
| get deployment | 63% | 0.8 | 5.2% |
| get configmap | 47% | 0.6 | 4.4% |
| logs deployment | 37% | 0.5 | 4.0% |
| exec deployment | 19% | 0.3 | 17.5% |
| get service | 20% | 0.3 | 4.2% |
| get replicaset | 10% | 0.1 | 3.1% |
| describe pod | 7% | 0.1 | 3.6% |
| rollout history deployment | 6% | 0.1 | 3.3% |
| logs pod | 5% | 0.1 | 4.5% |
| get node, get event, top pod, get endpoints | 3% each | <0.1 | |

Share of kubectl calls: stock get pod 24%, get deployment 14%, logs deployment
13%, get configmap 9%, get service 8%, exec deployment 7%. With ClickStack or
SQL beside it: get pod 32 to 33%, get deployment 17 to 18%, get configmap 12%,
logs deployment 9 to 10%, exec deployment 6 to 7%, get service 5%.

Other calls: non-kubectl shell in 44% of attempts (1.3 per attempt, 10%
errors: conductor requests, reading the skill file, jq and python over
results); ToolSearch in 52% (0.6; Claude Code loading deferred MCP tool
schemas); Skill in 50% (0.5; the clickstack-telemetry or clickhouse-sql skill).

## Which tools are the most useful

Three readings.

1. The closing call: the last data call before the diagnosis was submitted,
   passing attempts.

| arm group | passes | last data call before the diagnosis |
|---|---|---|
| stock | 448 | get configmap 19%, get deployment 16%, logs deployment 14%, get pod 10%, exec deployment 9%, get service 6% |
| kubectl + ClickStack | 1,318 | a kubectl call 66% (logs deployment 10, get configmap 9, get pod 9, get deployment 8, exec 7, get service 6); ClickStack 34%, by area changes 10%, metrics 9%, traces 8%, logs 4% |
| kubectl + SQL | 1,383 | a kubectl call 66%; run_query on changes 10%, metrics 9%, traces 7% |
| ClickStack only | 2,257 | clickstack_sql on changes 27%, search on logs 14%, table on metrics 10%, sql on objects 9%, sql on events 7%, sql on metrics 5%; by area changes 31%, metrics 19%, logs 17%, traces 12%, events 10%, objects 10% |
| SQL only | 2,250 | run_query on changes 22%, metrics 21%, logs 16%, objects 15%, traces 15%, events 10% |
| stock telemetry | 337 | get_metrics 44%, get_logs 44%, get_traces 11% |

   Failing attempts end on metrics far more often. SQL-only fails close on
   metrics 38% of the time (passes 21%) and on changes 7% (passes 22%);
   ClickStack-only fails close on SQL over metrics 17% (passes 5%) and on
   changes 7% (passes 27%). The agent that fails is still looking at the
   symptom when it submits; the one that passes has just read a change or an
   object record (41% of ClickStack-only passes, 37% of SQL-only passes).

2. Pass against fail within the same cell. 173 (problem, model, arm) cells have
   both passes and fails: 289 passes, 225 fails. Passes make fewer calls
   (21.6 against 24.5 per attempt).
   - kubectl arms: passes read ConfigMaps far more often (61% against 37%);
     fails read deployment logs (47% against 36%) and exec into deployments
     (27% against 20%) more.
   - telemetry arms: no tool separates passes from fails by more than four
     points. Fails call more: search 5.2 against 4.1, run_query 17.7 against
     15.2, clickstack_sql 4.3 against 3.7.
   The tool that helps is the one that reaches configuration (a ConfigMap, an
   object, a change). No telemetry tool is the useful one; the useful step is
   reading state.

3. Reliability, errors per call: run_query 1.4%, ClickStack builder tools
   3.3%, clickstack_sql 3.9%, kubectl 6.0%, Prometheus/Loki/Jaeger MCP 9.1%
   (get_traces 37%, get_logs 20%), shell 10%. clickstack_search over the
   changes table fails 12.5% of the time (manifest bodies), clickstack_sql
   over events 9%, clickstack_event_patterns 21%.

## How often SQL is used, by tier

ClickStack arms, clickstack_sql against the builder tools:

| arm | ClickStack calls / attempt | SQL calls / attempt | SQL share of ClickStack calls | of data calls (discovery excluded) | attempts using SQL | SQL calls on Kubernetes state tables | SQL share by model (Fable / Opus / GPT) |
|---|---|---|---|---|---|---|---|
| ClickStack only t0 | 14.8 | 2.7 | 19% | 23% | 72% | 53% | 38 / 23 / 3 |
| ClickStack only t1 | 11.9 | 3.2 | 27% | 34% | 97% | 86% | 35 / 40 / 18 |
| ClickStack only t2 | 11.2 | 3.0 | 27% | 35% | 97% | 92% | 36 / 37 / 19 |
| ClickStack only t3 | 11.5 | 2.8 | 24% | 31% | 97% | 94% | 32 / 33 / 17 |
| ClickStack only t4 | 12.5 | 3.5 | 28% | 34% | 98% | 93% | 45 / 34 / 17 |
| kubectl + ClickStack t2 | 5.2 | 0.5 | 10% | 16% | 20% | 64% | 38 / 42 / 2 |
| kubectl + ClickStack t3 | 5.4 | 0.5 | 10% | 15% | 24% | 75% | 31 / 53 / 3 |
| kubectl + ClickStack t4 | 6.2 | 0.7 | 12% | 17% | 38% | 80% | 31 / 46 / 4 |

From tier 1 up nearly every ClickStack-only attempt writes SQL at least once;
SQL is a quarter of ClickStack calls and a third of data calls; and 86 to 94%
of those SQL calls go to the Kubernetes state tables (changes, objects,
events). At tier 0 the skill does not mention those tables, yet 53% of the SQL
still reaches them. The builder tools cover logs, metrics and traces; the agent
writes SQL when it needs an object or a change. Beside kubectl SQL falls to a
tenth of ClickStack calls, most of it Opus (46 to 53% of its ClickStack
calls); GPT almost never writes SQL in those arms (2 to 4%).

SQL arms (run_query is SQL by definition): 15.2 queries per attempt at tier 0,
then 13.1, 12.0, 11.6 and 14.3 at tiers 1 to 4 for SQL only; 3.6, 3.8 and
5.4 beside kubectl. The share on Kubernetes state tables is 26% at tier 0 and
50 to 59% from tier 1.

## Caveats

- The diagnosis-stage boundary is a heuristic on the call arguments, which the
  loader truncates at about 580 characters; 135 attempts are counted whole.
- Co-occurrence of a tool with success is confounded by problem difficulty.
  The mixed-cell comparison controls for problem, model and arm but has small
  samples (66 passes against 49 fails in the kubectl arms).
- Lite (phase 1) attempts include the mitigation stage; the diagnosis-stage
  split above is phase 2 only.
