# The no-skills arms (campaigns `phase1-noskill` and `phase2-noskill`)

Proposed and approved on 4 December 2026. Queued behind the SQL skill ablation; not yet run.

## The question

The study compares the stock telemetry MCP arm (Prometheus, Loki and Jaeger tools, no kubectl) with ClickStack only
at tier 0. Neither is an out-of-the-box installation, and the two were not told the same amount:

| arm | what the agent is given | words | of which say how to investigate |
|---|---|---|---|
| stock telemetry MCP only (`obs_only`) | `clients/claudecode_obs/routing.md` | 153 | 32 |
| ClickStack only, tier 0 (`only_t0`) | `clients/claudecode_clickstack/routing_no_kubectl.md` and the tier 0 `clickstack-telemetry` skill | 108 + 739 = 847 | 226 |

The split between description and investigation guidance is a line-by-line reading of the three files. Lines that
nobody has on a fresh installation include, for tier 0, "start every query with the last 30 to 60 minutes, then
widen", "there is no older unrelated history", "`clickstack_service_health` on the Traces source first", a ready-made
query for warning events grouped by reason, and a catalogue of 43 metric names; for the stock arm, "alerts and error
rates first, then the logs of the failing component, then the state metrics that explain them", six metric names and a
sample LogQL query.

The agents followed that guidance (three study models, all 71 problems, shakedown campaigns excluded; the first
query is the first MCP call that is not a listing of tools, sources or labels):

- stock telemetry: `get_alerts` was the first query in 589 of 633 runs (93%)
- tier 0: `clickstack_service_health` was the first query in 508 of 634 runs (80%), and 633 of 634 runs called it

So the published gap between the two arms (tier 0 81% against 68%, three models, all 71 problems, pass@1) mixes the
product with the guidance. These arms remove the guidance from both.

## The two arms

| family | label | agents | what the agent is told |
|---|---|---|---|
| `only_t0_noskill` | ClickStack only, tier 0, no skills | `claudecode_clickstack_only_t0_noskill`, `codex_clickstack_only_t0_noskill` (`CLICKSTACK_SKILL_VARIANT=none`) | no skill; `clients/claudecode_clickstack/routing_no_kubectl_noskill.md` |
| `obs_only_noskill` | stock tools, MCP only, no skills | `claudecode_obs_noskill`, `codex_obs_noskill` (`OBS_NOTE_VARIANT=minimal`) | `clients/claudecode_obs/routing_noskill.md` |

The two notes are the same text apart from the server names (a test asserts it):

> There is no `kubectl`, no kubeconfig and no network path to the Kubernetes API. Your only view of the cluster is the
> [ClickStack | Prometheus, Loki and Jaeger] MCP tools. Only read tools are available. Bash is available for everything
> else, such as HTTP calls to the conductor API.

Nothing says how to run a query, which tool to call first, which time window to use, which metrics exist or where any
data is stored. The task instruction keeps the one line that replaces SREGym's kubectl line and names the tools; the
ClickStack line that pointed at the skill is dropped. Data, tools, models, judge, time limit and the tier 0 gateway
setting are unchanged, and each registration differs from its guided arm in the one variant variable (a test asserts
that too).

What stays is whatever each MCP server ships: its tool descriptions and, for ClickStack, any server instructions. That
is the product, and it is what a new user gets. It is not recorded per attempt, so the write-up should print both
servers' shipped text from a run's session files.

## Size and campaigns

2 arms x 3 study models x 71 problems x 3 attempts = 1,278 attempts.

- `phase1-noskill`: the 17 Lite problems, 6 pairs (306 attempts), queue files `clickstack/fleet/noskill/<cluster>.queue`
  (c1 to c6, one pair each)
- `phase2-noskill`: the 54 further problems in the three 18-problem chunks, 18 chunk-pairs (972 attempts), queue files
  `clickstack/fleet/noskill-stage2/<cluster>.queue` (two per cluster on c1 to c6, three on c7 and c8)

The campaign names carry the `phase1-` and `phase2-` prefixes, so the app's phase views include them. Gap fills run as
`phase1-noskill-fill` and `phase2-noskill-fill`.

## How it is launched

`python3 clickstack/fleet/launch_noskill.py` from the laptop. The harness must stay constant while a campaign runs, so
the launcher changes nothing in a runner's `~/SREGym` at launch time:

1. it checks that each file to be replaced is, on the runner, byte for byte the base version
2. it stages the changed and new files under `~/noskill-stage` with checksums
3. it writes `~/fleet/queue3` (stage 1) and `~/fleet/queue4` (stage 2)
4. it starts `clickstack/fleet/chain_noskill.sh` from the staging directory, waiting on the last queue of the running
   campaign

When that queue and every other campaign process on the runner has ended, the chain script copies the staged files into
place, runs `noskill_gate.py --selfcheck`, runs one shakedown attempt per agent in the runner's queues (campaign
`noskill-shakedown`) and gates on each (run finished, diagnosis submitted and scored, one or more MCP calls, no skill
read, the variant recorded in the run's own `clickstack-run.json` or `obs-run.json`), and only then runs the two queues.
A failed step stops that runner and starts nothing. No MCP server is restarted and no skill is rebuilt. Progress:
`~/fleet-noskill-chain.log`, then `~/fleet-queue3.log` and `~/fleet-queue4.log` (shown by `status.sh`).

One file is updated ahead of the chain, on the primary runner only: `clickstack/report.py`, which the hourly load uses
to name each attempt's family. Without it the first results of `claudecode_obs_noskill` from another cluster would be
loaded as family `stock` until the primary's own chain ran. The change adds two families and leaves every existing
agent's family as it was; it is not used by `campaign.py`.

## How to read the result

Four cells: guided and no-skills, for each of the two tools.

- If the no-skills gap is about the guided gap, the lead is the product.
- If tier 0 falls further than the stock arm, part of the lead was the skill.
- Calls before submission should be read beside each pass rate: without "work from symptoms to cause" or a tool order,
  an agent may stop earlier or later.

## The load generator (checked on 4 December, nothing changed)

The stock telemetry arm and ClickStack tier 0 see the same load generator telemetry, and both hide its Kubernetes
objects, so there is no asymmetry to remove:

- stock: 216 of 633 runs (34%) issued one or more telemetry queries whose text names the load generator (105 named
  `locust`, 75 the `wrk2` job, 72 `load-generator`); SREGym's MCP tools filter only the `chaos-mesh` and `khaos`
  namespaces
- tier 0: 176 of 634 runs (28%) did (66, 77 and 49), including queries written to exclude it; the gateway drops the
  load generator's objects and the events about them, not its logs, metrics or traces, and the deployment collector
  scrapes the locust exporters on purpose (`clickstack/helm/deployment-values.yaml`, jobs `locust-astronomy-shop` and
  `locust-train-ticket`)
- how it is counted: three study models, all 71 problems, shakedown campaigns excluded; MCP calls in `tool_calls` whose
  `args` or `sql` text matches `(?i)load-?generator|loadgen|locust|wrk2|wlgen`. The `sql` column holds the full query
  text (PromQL, LogQL and SQL); `args` is shortened, so counting on `args` alone gives 214 and 108
- one difference is a property of the stock stack: two `HighRequestErrorRate` alert rules are computed from locust
  metrics (train-ticket, astronomy-shop), and ClickStack has no alerts

Hiding the load generator from the stock arm alone would create a bias against it. Hiding it from both needs a gateway
change and would make new runs incomparable with the earlier ones; it is not planned.
