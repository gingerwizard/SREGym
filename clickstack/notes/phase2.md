# Phase 2 (22 November to 30 November 2026): every arm on the 54 problems outside Lite

Phase 2 ran all 36 arms for claude-fable-5-2, claude-opus-5-5 and gpt-6.1-sol on the 54 problems of the 71-problem
set that are not in SREGym-Lite, three attempts each: 54 pairs, 8,748 attempts, all scored. It ran on eight clusters
in three 18-problem chunks. Together with the Lite campaigns it gives every arm a complete result on 71 problems.

## Headline
- The new problems split into one hard chunk and two easy ones: the stock agent scored 93% on the first 18 and 97 to
  100% on the other 36. Every arm moves with them, so compare arms within a problem set, not across.
- Over the 54 problems the telemetry-only arms at tiers 3 and 4 are level with the stock agent for the Claude models
  (96 to 98% against 97%) and one to two points behind for gpt-6.1-sol (94 to 95% against 96%). On Lite they were
  three to six points behind. pass@k is 98% for both, the same as stock.
- Tier 1 is still the step that matters: 7 to 9 points over tier 0 for every model. Tier 4's rules help the weaker
  readers (opus 93 to 98%, sol 94 to 95%) and cost 20 to 40% more tokens.
- ClickStack's tools and raw SQL over the same tables remain interchangeable at every tier; SQL uses 25 to 45% fewer
  tokens.
- Adding ClickStack or SQL to a kubectl agent does not change accuracy (95 to 98% against 96 to 97%) and costs 1.2 to
  2.8 times the tokens, depending on how much the model uses the extra tools; opus mostly ignores them.
- SREGym's own telemetry without kubectl (Prometheus, Loki, Jaeger) stays far behind at 59 to 81%: it has no object
  specs, no change history and no events.
- Mitigation is harder on the new problems: every kubectl arm fixes 70 to 79% of what it diagnoses, against 88 to 100%
  on Lite.

## What the telemetry-only arms still miss, over all 71 problems
- Only two problems separate them from stock by more than a quarter: secret_rotation (which side holds the new
  credential; Secret data is stripped by design) and valkey_auth_disruption (the same question for a cache password).
  Everything else they miss, stock misses too.

## Incidents during the run
- The SQL arms' MCP server refused every query for the first 18 hours (profile cap on the driver's connection-setup
  query); the affected pairs were retired and re-run (details in the phase 1 notes).
- One pair, kubectl + SQL tier 2 with opus on chunk c, aborted twice on one cluster in SREGym's cleanup step at the
  same problem and completed on another cluster.
- The edge-proxy problem's fault injection failed six times in a row for three SQL-arm cells of phase 1; they are
  recorded as missing (9 attempts of 1,836).
