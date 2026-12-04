"""Tests for the no-skills arms: ClickStack only tier 0 without its skill, and the stock telemetry MCP arm with a
note that only names the tools. The two arms must be told the same thing, word for word, apart from the server names."""

import importlib.util
import json
import re
from pathlib import Path

import pytest
import yaml

import clients.claudecode_clickstack.claudecode_agent as cs
import clients.claudecode_obs.claudecode_agent as obs
from clients.claudecode_clickstack.claudecode_agent import (
    ROUTING_NO_KUBECTL,
    ROUTING_NO_KUBECTL_NOSKILL,
    SKILL_NAME,
    ClickStackClaudeCodeAgent,
    routing_path,
)
from clients.codex_clickstack.codex_agent import agents_md
from sregym.traces.convert import _TOOL_ALIASES
from tests.clients.test_claudecode_clickstack import FORBIDDEN_WORDS

REPO = Path(__file__).resolve().parents[2]
NEW_AGENTS = {
    "claudecode_clickstack_only_t0_noskill": "claudecode_clickstack_only_t0",
    "codex_clickstack_only_t0_noskill": "codex_clickstack_only_t0",
    "claudecode_obs_noskill": "claudecode_obs",
    "codex_obs_noskill": "codex_obs",
}
# Words that would tell the agent what to look at or in which order. Neither note may carry one.
STEERING = (
    "first", "then", "start", "before", "after", "skill", "alert", "error", "minute", "window", "example", "symptom",
    "verify", "builder", "sql", "promql", "logql", "metric", "log", "trace", "span", "event", "source",
    "clickstack_", "get_", "kube_", "container_", "service_health",
)


def _module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


report = _module("clickstack_report_noskill", REPO / "clickstack" / "report.py")
campaign = _module("clickstack_campaign_noskill", REPO / "clickstack" / "campaign.py")


def _registry() -> dict[str, dict]:
    return {a["name"]: a for a in yaml.safe_load((REPO / "agents.yaml").read_text())["agents"]}


# ----------------------------------------------------------------------------- the two notes
def test_the_two_notes_differ_only_in_the_server_names():
    clickstack = ROUTING_NO_KUBECTL_NOSKILL.read_text()
    stock = obs.ROUTING_MINIMAL.read_text()
    assert "the ClickStack MCP tools" in clickstack and "the Prometheus, Loki and Jaeger MCP tools" in stock
    normalise = lambda text: " ".join(text.split())  # noqa: E731  the files wrap at different words
    assert normalise(clickstack).replace("the ClickStack MCP tools", "the X MCP tools") == normalise(stock).replace(
        "the Prometheus, Loki and Jaeger MCP tools", "the X MCP tools"
    )


@pytest.mark.parametrize("path", [ROUTING_NO_KUBECTL_NOSKILL, obs.ROUTING_MINIMAL], ids=["clickstack", "stock"])
def test_notes_say_nothing_about_how_to_investigate(path):
    text = path.read_text()
    assert len(text.split()) < 60
    for word in FORBIDDEN_WORDS:
        assert not re.search(rf"\b{re.escape(word)}", text, flags=re.IGNORECASE), word
    for word in STEERING:
        assert not re.search(rf"\b{re.escape(word)}", text, flags=re.IGNORECASE), f"steering word {word!r}"
    assert "kubectl" in text and "Only read tools are available" in text


def test_the_guided_notes_are_untouched():
    assert "clickstack-telemetry" in ROUTING_NO_KUBECTL.read_text()
    assert "alerts and error rates first" in " ".join(obs.ROUTING.read_text().split())


# ----------------------------------------------------------------------------- ClickStack client
def test_clickstack_variant_env_is_validated(monkeypatch):
    monkeypatch.setenv("CLICKSTACK_SKILL_VARIANT", "partial")
    with pytest.raises(RuntimeError):
        cs.clickstack_skill_variant()
    monkeypatch.delenv("CLICKSTACK_SKILL_VARIANT")
    assert cs.clickstack_skill_variant() == "full"


def test_clickstack_routing_follows_the_variant():
    assert routing_path(False) == ROUTING_NO_KUBECTL and routing_path(False, "full") == ROUTING_NO_KUBECTL
    assert routing_path(True, "full") == cs.ROUTING_KUBECTL
    assert routing_path(False, "none") == ROUTING_NO_KUBECTL_NOSKILL
    with pytest.raises(RuntimeError):
        routing_path(True, "none")


def test_noskill_variant_installs_no_skill_and_removes_a_stale_copy(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    a = ClickStackClaudeCodeAgent(logs_dir=tmp_path / "logs", model_name="claude-fable-5-2")
    installed = a._install_skill(0)
    assert installed and all((d / "SKILL.md").is_file() for d in installed)
    assert a._install_skill(0, "none") == []
    assert not any(d.exists() for d in installed)
    assert not (tmp_path / ".claude" / "skills" / SKILL_NAME).exists()


@pytest.mark.parametrize("harness", ["claudecode", "codex"])
def test_noskill_task_instruction_drops_the_line_about_the_skill(monkeypatch, harness):
    if harness == "claudecode":
        import clients.claudecode.driver as upstream
        from clients.claudecode_clickstack import driver
        info = {"app_name": "demo", "namespaces": ["ns1"], "descriptions": "d", "stages": ["diagnosis"]}
    else:
        import clients.codex.driver as upstream
        from clients.codex_clickstack import driver
        info = {"app_name": "demo", "namespace": "ns1", "namespaces": ["ns1"], "descriptions": "d", "stages": ["diagnosis"]}
    monkeypatch.setattr(upstream, "build_instruction", driver.build_instruction)
    monkeypatch.setattr(cs, "AGENT_KUBECONFIG", Path("/nonexistent/kubeconfig"))
    monkeypatch.delenv("KUBECONFIG", raising=False)
    monkeypatch.delenv("CLICKSTACK_SKILL_VARIANT", raising=False)
    full = driver.build_instruction(info)
    monkeypatch.setenv("CLICKSTACK_SKILL_VARIANT", "none")
    bare = driver.build_instruction(info)
    assert driver.CLICKSTACK_LINE in full and driver.CLICKSTACK_LINE not in bare
    assert full.replace(driver.CLICKSTACK_LINE + "\n", "") == bare
    assert driver.NO_KUBECTL_LINE in bare and bare.endswith(driver.DIAGNOSIS_ONLY_NOTE)
    assert "skill" not in bare.lower() and "AGENTS.md" not in bare


def test_codex_noskill_standing_instructions_are_the_note_alone():
    note = ROUTING_NO_KUBECTL_NOSKILL.read_text()
    assert agents_md(0, False, "none") == note
    full = agents_md(0, False)
    assert full.startswith(ROUTING_NO_KUBECTL.read_text()) and "## Tool selection" in full
    with pytest.raises(RuntimeError):
        agents_md(0, True, "none")


# ----------------------------------------------------------------------------- stock telemetry client
def test_stock_note_variant(monkeypatch):
    monkeypatch.delenv("OBS_NOTE_VARIANT", raising=False)
    assert obs.obs_note_variant() == "full" and obs.routing_path(obs.obs_note_variant()) == obs.ROUTING
    monkeypatch.setenv("OBS_NOTE_VARIANT", "minimal")
    assert obs.routing_path(obs.obs_note_variant()) == obs.ROUTING_MINIMAL
    monkeypatch.setenv("OBS_NOTE_VARIANT", "none")
    with pytest.raises(RuntimeError):
        obs.obs_note_variant()


# ----------------------------------------------------------------------------- registrations, campaign, report
@pytest.mark.parametrize("new,base", NEW_AGENTS.items())
def test_registration_differs_from_its_guided_arm_only_in_the_variant(new, base):
    reg = _registry()
    a, b = dict(reg[new]), dict(reg[base])
    env_a, env_b = dict(a.pop("kickoff_env")), dict(b.pop("kickoff_env"))
    a.pop("name"), b.pop("name")
    assert a == b and a["cluster_access"] is False
    extra = {k: v for k, v in env_a.items() if env_b.get(k) != v}
    assert extra == ({"OBS_NOTE_VARIANT": "minimal"} if "_obs_" in new else {"CLICKSTACK_SKILL_VARIANT": "none"})
    assert {k: v for k, v in env_a.items() if k not in extra} == env_b


def test_campaign_profile_gives_the_stock_arms_their_mounts_by_registration():
    reg = campaign.registry()
    for arm in ("claudecode_obs", "codex_obs", "claudecode_obs_noskill", "codex_obs_noskill"):
        profile = campaign.arm_profile(reg, arm)
        assert profile["obs_mounts"] and profile["tier"] is None and profile["stages"] == ["diagnosis"], arm
    for arm in ("claudecode", "claudecode_clickstack_only_t0", "claudecode_clickstack_only_t0_noskill", "codex_chsql_only_t0_bare"):
        assert not campaign.arm_profile(reg, arm)["obs_mounts"], arm
    for arm in ("claudecode_clickstack_only_t0_noskill", "codex_clickstack_only_t0_noskill"):
        profile = campaign.arm_profile(reg, arm)
        assert profile["tier"] == 0 and not profile["kubectl"] and profile["stages"] == ["diagnosis"]


def test_report_families_keep_the_noskill_arms_apart():
    assert report.family_of("claudecode_clickstack_only_t0_noskill", 0) == "only_t0_noskill"
    assert report.family_of("codex_clickstack_only_t0_noskill", 0) == "only_t0_noskill"
    assert report.family_of("claudecode_obs_noskill", None) == "obs_only_noskill"
    assert report.family_of("codex_obs_noskill", None) == "obs_only_noskill"
    # the arms that existed before keep their families
    for agent, family in (("claudecode", "stock"), ("codex_obs", "obs_only"), ("claudecode_clickstack_only_t0", "only_t0"),
                          ("codex_clickstack_only_t4", "only_t4"), ("claudecode_chsql_only_t0_bare", "chsql_bare_t0"),
                          ("claudecode_chsql_only_t3", "chsql_only_t3"), ("codex_clickstack_t3", "kubectl_clickstack_t3")):
        assert report.family_of(agent, None) == family, agent
    for family in ("only_t0_noskill", "obs_only_noskill"):
        assert family in report.FAMILY_ORDER and "no skills" in report.FAMILY_LABEL[family]
    assert set(report.FAMILY_ORDER) == set(report.FAMILY_LABEL)


def test_trace_conversion_knows_the_new_agents():
    for agent in NEW_AGENTS:
        assert _TOOL_ALIASES[agent] == ("claudecode" if agent.startswith("claudecode") else "codex")


def test_queue_files_cover_every_pair_once():
    fleet = REPO / "clickstack" / "fleet"
    models = {"claude-fable-5-2": "claudecode", "claude-opus-5-5": "claudecode", "gpt-6.1-sol": "codex"}
    arms = ("{h}_clickstack_only_t0_noskill", "{h}_obs_noskill")
    want1 = {("phase1-noskill", "sregym-lite", "3", m, a.format(h=h)) for m, h in models.items() for a in arms}
    want2 = {("phase2-noskill", f"sregym-71-rest-{c}", "3", m, a.format(h=h)) for m, h in models.items() for a in arms for c in "abc"}
    for stage, want in (("noskill", want1), ("noskill-stage2", want2)):
        lines = [tuple(line.split()) for f in sorted((fleet / stage).glob("c*.queue")) for line in f.read_text().splitlines() if line.strip()]
        assert len(lines) == len(set(lines)) == len(want) and set(lines) == want, stage
    reg = _registry()
    assert all(line.split()[4] in reg for stage in ("noskill", "noskill-stage2")
               for f in (fleet / stage).glob("c*.queue") for line in f.read_text().splitlines() if line.strip())
    assert not any(f.stat().st_size == 0 for stage in ("noskill", "noskill-stage2") for f in (fleet / stage).glob("c*.queue"))
    json.loads((fleet / "clusters.json").read_text())
