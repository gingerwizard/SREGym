#!/usr/bin/env python3
"""Run ON A RUNNER, before the no-skills campaign starts there. Two checks, each exits non-zero on failure:

  uv run python clickstack/fleet/noskill_gate.py --selfcheck
      the installed code is the no-skills code: the two notes exist and differ in the server names alone, the four
      agents are registered with their variant, the campaign runner gives the stock arms their mounts, and the
      report keeps the new arms in their own families.

  uv run python clickstack/fleet/noskill_gate.py --campaign noskill-shakedown --agent <agent>
      the agent's latest shakedown attempt ran as a no-skills attempt: the run finished, a diagnosis was submitted
      and scored, one or more MCP calls succeeded, no skill was read, and the run's own record names the variant.
      Whether the diagnosis was right is not checked.
"""
import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "clickstack"))

AGENTS = ("claudecode_clickstack_only_t0_noskill", "codex_clickstack_only_t0_noskill", "claudecode_obs_noskill", "codex_obs_noskill")


def fail(message: str) -> int:
    print(f"GATE FAILED: {message}")
    return 1


def selfcheck() -> int:
    import campaign  # noqa: PLC0415
    import report  # noqa: PLC0415
    import yaml  # noqa: PLC0415

    from clients.claudecode_clickstack import claudecode_agent as cs  # noqa: PLC0415
    from clients.claudecode_obs import claudecode_agent as obs  # noqa: PLC0415

    words = lambda path: " ".join(path.read_text().split())  # noqa: E731
    a, b = words(cs.ROUTING_NO_KUBECTL_NOSKILL), words(obs.ROUTING_MINIMAL)
    if a.replace("the ClickStack MCP tools", "X") != b.replace("the Prometheus, Loki and Jaeger MCP tools", "X") or a == b:
        return fail("the two no-skills notes do not differ in the server names alone")
    if cs.routing_path(False, "none") != cs.ROUTING_NO_KUBECTL_NOSKILL or obs.routing_path("minimal") != obs.ROUTING_MINIMAL:
        return fail("the variants do not select the no-skills notes")
    reg = {x["name"]: x for x in yaml.safe_load((REPO / "agents.yaml").read_text())["agents"]}
    for agent in AGENTS:
        if agent not in reg:
            return fail(f"{agent} is not registered in agents.yaml")
        env = reg[agent].get("kickoff_env") or {}
        want = ("OBS_NOTE_VARIANT", "minimal") if "_obs_" in agent else ("CLICKSTACK_SKILL_VARIANT", "none")
        if env.get(want[0]) != want[1] or reg[agent].get("cluster_access") is not False:
            return fail(f"{agent}: registration lacks {want[0]}={want[1]} or has cluster access")
        profile = campaign.arm_profile(reg, agent)
        if profile["obs_mounts"] != ("_obs_" in agent) or profile["stages"] != ["diagnosis"]:
            return fail(f"{agent}: campaign profile is wrong: {profile}")
        family = report.family_of(agent, None)
        if family != ("obs_only_noskill" if "_obs_" in agent else "only_t0_noskill"):
            return fail(f"{agent}: report family is {family}")
    print("selfcheck ok: notes, registrations, campaign profiles and report families are the no-skills ones")
    return 0


def check_attempt(campaign_name: str, agent: str) -> int:
    import report  # noqa: PLC0415

    root = REPO / "results"
    # records merged in from other clusters by collect.sh carry a cluster name; this runner's own do not
    runs = [r for r in report.load_manifests(root, campaign_name) if r["agent"] == agent and not r.get("cluster")]
    if not runs:
        return fail(f"no {campaign_name} record for {agent}")
    run = max(runs, key=lambda r: r.get("started_at") or "")
    if run.get("exit_code") != 0:
        return fail(f"{agent}: shakedown exit code {run.get('exit_code')} (log {run.get('log')})")
    attempts = report.load_attempts(root, [run])
    if len(attempts) != 1:
        return fail(f"{agent}: expected one shakedown attempt, found {len(attempts)}")
    a = attempts[0]
    problems = []
    if a["diagnosis"] is None:
        problems.append("the diagnosis was not scored")
    if not a["submission"].strip():
        problems.append("no diagnosis was submitted")
    if a["timed_out"] or a["deploy_failed"]:
        problems.append("the attempt timed out or the deploy failed")
    if a["n_mcp"] < 1:
        problems.append("no MCP call was made")
    if a["skill_read"]:
        problems.append("a skill was read")
    run_dir = REPO / run["results_dir"] / agent / a["problem"] / f"run_{a['attempt']}"
    record_path = run_dir / ("obs-run.json" if "_obs_" in agent else "clickstack-run.json")
    try:
        record = json.loads(record_path.read_text())
    except (OSError, ValueError) as exc:
        return fail(f"{agent}: cannot read the run's own record {record_path}: {exc}")
    if "_obs_" in agent:
        if record.get("note_variant") != "minimal":
            problems.append(f"obs-run.json note_variant is {record.get('note_variant')!r}")
    elif record.get("skill_variant") != "none" or record.get("skill") is not None:
        problems.append(f"clickstack-run.json records skill={record.get('skill')!r}, variant={record.get('skill_variant')!r}")
    if problems:
        return fail(f"{agent}: " + "; ".join(problems))
    print(f"gate ok: {agent} on {a['problem']}: {a['n_mcp']} MCP calls, diagnosis {'passed' if a['diagnosis'] else 'failed'}, no skill, variant recorded")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selfcheck", action="store_true")
    ap.add_argument("--campaign")
    ap.add_argument("--agent")
    args = ap.parse_args()
    if args.selfcheck:
        return selfcheck()
    if not (args.campaign and args.agent):
        ap.error("give --selfcheck, or --campaign and --agent")
    return check_attempt(args.campaign, args.agent)


if __name__ == "__main__":
    sys.exit(main())
