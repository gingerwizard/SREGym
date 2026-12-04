#!/usr/bin/env python3
"""Write the queue files for the SQL skill ablation (campaigns `phase1-ablation` and `phase2-ablation`; see clickstack/notes/sql-ablation.md).

Twelve pairs: the two ablation variants ("description only", "schema comments only") at tiers 0 and 3, for
claude-opus-5-5 and claude-fable-5-2 under Claude Code and gpt-6.1-sol under Codex. Stage 1 runs them on
SREGym-Lite; stage 2, if stage 1 shows a gap worth sizing, on the 54 further problems in the three
18-problem chunks, chunk-major like phase 2. Pairs are spread over the eight clusters by estimated hours,
tier 3 first because it carries the state recipes whose removal is the question.

  uv run python clickstack/fleet/plan_phase3.py --out clickstack/fleet/phase3            # stage 1, Lite
  uv run python clickstack/fleet/plan_phase3.py --stage2 --out clickstack/fleet/phase3-stage2
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MODELS = {"claudecode": ["claude-opus-5-5", "claude-fable-5-2"], "codex": ["gpt-6.1-sol"]}
ARMS = ["_chsql_only_t3_desc", "_chsql_only_t3_bare", "_chsql_only_t0_desc", "_chsql_only_t0_bare"]
CHUNKS = ["sregym-71-rest-a", "sregym-71-rest-b", "sregym-71-rest-c"]
# hours per 17-problem Lite pair and per 18-problem chunk (3 attempts): about 5 to 6 minutes an attempt for the
# SQL-only arms; the no-skill variants are given a quarter more for discovery queries
HOURS = {"codex": 4.5, "claudecode": 5.5}


def plan(stage2: bool, campaign: str, n_attempts: int, clusters: list[str]) -> dict[str, list[str]]:
    load = {c: 0.0 for c in clusters}
    queues: dict[str, list[str]] = {c: [] for c in clusters}
    suites = CHUNKS if stage2 else ["sregym-lite"]
    for suite in suites:
        for suffix in ARMS:
            for harness, models in MODELS.items():
                arm = harness + suffix
                for model in models:
                    target = min(clusters, key=lambda c: load[c])
                    queues[target].append(f"{campaign} {suite} {n_attempts} {model} {arm}")
                    load[target] += HOURS[harness] * (1.25 if suffix.endswith("_bare") else 1.0)
    return queues


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--campaign", default=None, help="default phase1-ablation for stage 1 and phase2-ablation for stage 2, so the app's phase views pick the runs up")
    ap.add_argument("--n-attempts", type=int, default=3)
    ap.add_argument("--stage2", action="store_true", help="the 54 further problems in three chunks instead of Lite")
    ap.add_argument("--clusters", default=str(REPO / "clickstack" / "fleet" / "clusters.json"))
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    clusters = list(json.loads(Path(args.clusters).read_text()))
    campaign = args.campaign or ("phase2-ablation" if args.stage2 else "phase1-ablation")
    queues = plan(args.stage2, campaign, args.n_attempts, clusters)
    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    for c in clusters:
        (out / f"{c}.queue").write_text("\n".join(queues[c]) + ("\n" if queues[c] else ""))
        print(f"{c}: {len(queues[c])} pair(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
