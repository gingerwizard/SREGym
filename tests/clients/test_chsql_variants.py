"""Tests for the SQL skill ablation: the description-only skill, the no-skill variant with schema comments,
their routing notes and task lines, the report families and the registrations."""

import importlib.util
import json
import re
from pathlib import Path

import pytest
import yaml

import clients.claudecode_clickstack.claudecode_agent as cs
from clients.claudecode_chsql import claudecode_agent as agent
from clients.claudecode_chsql.claudecode_agent import (
    ROUTING_NO_KUBECTL,
    ROUTING_NO_KUBECTL_BARE,
    ROUTING_NO_KUBECTL_DESC,
    SKILL_NAME,
    SKILLS_DIR,
    ClickHouseSqlClaudeCodeAgent,
    routing_path,
    skill_source,
)
from clients.claudecode_chsql.skills import build_skills
from clients.codex_chsql.codex_agent import agents_md
from tests.clients.test_claudecode_clickstack import FORBIDDEN_WORDS

REPO = Path(__file__).resolve().parents[2]
NEW_AGENTS = [f"{h}_chsql_only_t{t}_{v}" for h in ("claudecode", "codex") for t in (0, 3) for v in ("desc", "bare")]


def _module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


schema_comments = _module("schema_comments", REPO / "clickstack" / "schema_comments.py")
report = _module("clickstack_report", REPO / "clickstack" / "report.py")
campaign = _module("clickstack_campaign", REPO / "clickstack" / "campaign.py")


def _skill(tier: int, variant: str = "full") -> str:
    return (skill_source(tier, variant) / "SKILL.md").read_text()


def _leak_check(text: str, where: str) -> None:
    for word in FORBIDDEN_WORDS:
        assert not re.search(rf"\b{re.escape(word)}", text, flags=re.IGNORECASE), f"{where} mentions {word!r}"


# ----------------------------------------------------------------------------- description-only skill
@pytest.mark.parametrize("tier", [0, 1, 2, 3, 4])
def test_desc_skill_keeps_the_description_and_drops_every_example_query(tier):
    full, desc = _skill(tier), _skill(tier, "desc")
    assert "SELECT" not in desc and "## Query patterns" not in desc and " as shown above" not in desc
    assert "SELECT" in full and (tier > 4 or "## Query patterns" in full)
    for marker in ("default.otel_logs", "k8s-events", "`LIMIT`", "JSONExtractString", "INTERVAL 30 MINUTE", "Map(String, String)"):
        assert marker in desc, marker
    assert len(desc.split()) < len(full.split())
    for word, first_tier in (("k8s-objects", 1), ("ConfigMap", 2), ("node-state", 3), ("Investigation discipline", 4)):
        assert (word in desc) == (tier >= first_tier), (word, tier)


def test_desc_skills_are_generated_from_the_sections(tmp_path):
    words = build_skills.build(tmp_path, variant="desc")
    for tier in range(5):
        committed = SKILLS_DIR / f"tier{tier}-desc" / SKILL_NAME / "SKILL.md"
        assert (tmp_path / f"tier{tier}-desc" / SKILL_NAME / "SKILL.md").read_text() == committed.read_text(), "run build_skills.py"
        assert words[tier] == len(committed.read_text().split())
    with pytest.raises(ValueError):
        build_skills.build(tmp_path, variant="bogus")


def test_full_skills_are_untouched_by_the_variant_build(tmp_path):
    build_skills.build_all(tmp_path)
    for tier in range(5):
        assert (tmp_path / f"tier{tier}" / SKILL_NAME / "SKILL.md").read_text() == _skill(tier)
    assert (tmp_path / "routing_no_kubectl_bare.md").read_text() == ROUTING_NO_KUBECTL_BARE.read_text()
    assert (tmp_path / "routing_no_kubectl_desc.md").read_text() == ROUTING_NO_KUBECTL_DESC.read_text()


def test_strip_examples_handles_lists_paragraphs_and_sections():
    text = ("## Query patterns\n\n- `SELECT 1`\n\n## Data\n\nIntro. Example: `SELECT 2`. Tail sentence.\n\n"
            "- keep: `JSONExtractString(Body, 'a')`\n- drop: `SELECT 3`\n\n| t | `LIMIT` stays |\n\nOnly: `SELECT 4`.\n")
    out = build_skills.strip_examples(text)
    assert "## Query patterns" not in out and "SELECT" not in out
    assert "Intro. Tail sentence." in out and "keep:" in out and "drop:" not in out and "| t |" in out and "Only:" not in out


# ----------------------------------------------------------------------------- variants in the clients
def test_skill_source_and_routing_follow_the_variant():
    assert skill_source(3, "full") == SKILLS_DIR / "tier3" / SKILL_NAME
    assert skill_source(3, "desc") == SKILLS_DIR / "tier3-desc" / SKILL_NAME
    assert skill_source(3, "none") is None
    assert routing_path(False, "full") == ROUTING_NO_KUBECTL
    assert routing_path(False, "desc") == ROUTING_NO_KUBECTL_DESC
    assert routing_path(False, "none") == ROUTING_NO_KUBECTL_BARE
    with pytest.raises(RuntimeError):
        routing_path(True, "none")


def test_variant_env_is_validated(monkeypatch):
    monkeypatch.setenv("CHSQL_SKILL_VARIANT", "partial")
    with pytest.raises(RuntimeError):
        agent.chsql_skill_variant()
    monkeypatch.delenv("CHSQL_SKILL_VARIANT")
    assert agent.chsql_skill_variant() == "full"


def test_bare_variant_installs_no_skill_and_needs_none(monkeypatch, tmp_path):
    monkeypatch.setenv("CHSQL_SKILL_VARIANT", "none")
    monkeypatch.setenv("CLICKSTACK_TIER", "3")
    monkeypatch.chdir(tmp_path)
    a = ClickHouseSqlClaudeCodeAgent(logs_dir=tmp_path / "logs", model_name="claude-fable-5-2")
    assert agent.chsql_tier() == 3
    assert a._install_skill(3, "none") == []
    assert not (tmp_path / ".claude" / "skills").exists()


def test_desc_variant_installs_the_stripped_skill(monkeypatch, tmp_path):
    monkeypatch.setenv("CHSQL_SKILL_VARIANT", "desc")
    monkeypatch.setenv("CLICKSTACK_TIER", "0")
    monkeypatch.chdir(tmp_path)
    a = ClickHouseSqlClaudeCodeAgent(logs_dir=tmp_path / "logs", model_name="claude-fable-5-2")
    installed = a._install_skill(agent.chsql_tier(), "desc")
    assert len(installed) == 2
    for dest in installed:
        assert (dest / "SKILL.md").read_text() == _skill(0, "desc")


def test_codex_agents_md_per_variant():
    bare = agents_md(3, kubectl=False, variant="none")
    assert bare == ROUTING_NO_KUBECTL_BARE.read_text()
    assert "k8s-objects" not in bare and "## What is stored" not in bare and "comments" in bare and "list_tables" in bare
    desc = agents_md(3, kubectl=False, variant="desc")
    assert desc.startswith(ROUTING_NO_KUBECTL_DESC.read_text()) and "k8s-objects" in desc and "SELECT " not in desc.split("## What is stored", 1)[1]
    full = agents_md(3, kubectl=False)
    assert "## Query patterns" in full and "## Query patterns" not in desc


def test_claudecode_task_line_per_variant(monkeypatch):
    import clients.claudecode.driver as upstream

    monkeypatch.setattr(upstream, "build_instruction", upstream.build_instruction)  # importing the driver rewires it; restore after
    from clients.claudecode_chsql import driver

    monkeypatch.setattr(upstream, "build_instruction", driver.build_instruction)
    monkeypatch.setattr(cs, "AGENT_KUBECONFIG", Path("/nonexistent/kubeconfig"))
    monkeypatch.delenv("KUBECONFIG", raising=False)
    app = {"app_name": "demo", "namespaces": ["ns1"], "descriptions": "d", "stages": ["diagnosis"]}
    monkeypatch.setenv("CHSQL_SKILL_VARIANT", "none")
    bare = driver.build_instruction(app)
    assert driver.BARE_LINE in bare and driver.CLICKSTACK_LINE not in bare and "skill" not in bare.lower()
    assert "list_tables" in bare and "DESCRIBE" in bare
    monkeypatch.setenv("CHSQL_SKILL_VARIANT", "desc")
    desc = driver.build_instruction(app)
    assert driver.CLICKSTACK_LINE in desc and driver.BARE_LINE not in desc


def test_codex_task_line_per_variant(monkeypatch):
    import clients.codex.driver as upstream

    monkeypatch.setattr(upstream, "build_instruction", upstream.build_instruction)  # importing the driver rewires it; restore after
    from clients.codex_chsql import driver

    monkeypatch.setattr(upstream, "build_instruction", driver.build_instruction)
    monkeypatch.setattr(cs, "AGENT_KUBECONFIG", Path("/nonexistent/kubeconfig"))
    monkeypatch.delenv("KUBECONFIG", raising=False)
    app = {"app_name": "demo", "namespace": "ns1", "descriptions": "d", "stages": ["diagnosis"]}
    for variant, line in driver.TOOL_LINES.items():
        monkeypatch.setenv("CHSQL_SKILL_VARIANT", variant)
        text = driver.build_instruction(app)
        assert line in text
        assert sum(l in text for l in driver.TOOL_LINES.values()) == 1
    assert "AGENTS.md" not in driver.BARE_LINE and "comments" in driver.BARE_LINE


# ----------------------------------------------------------------------------- schema comments
@pytest.mark.parametrize("tier", [0, 1, 2, 3, 4])
def test_schema_comments_are_minimal_and_follow_the_tier(tier):
    plan = schema_comments.comments(tier)
    assert set(plan) == {"otel_logs", "otel_traces", "otel_metrics_gauge", "otel_metrics_sum", "otel_metrics_histogram"}
    everything = " ".join([t for t, _ in plan.values()] + [c for _, cols in plan.values() for c in cols.values()])
    for word in ("SELECT", "WHERE", "GROUP BY", "argMax", "LIMIT"):
        assert word not in everything, f"query advice {word!r} in the comments"
    _leak_check(everything, f"schema comments tier {tier}")
    for table, (comment, cols) in plan.items():
        assert comment.endswith(".") and comment.count(". ") == 0, f"{table}: one sentence only"
        assert cols and all(c and not c.endswith(".") for c in cols.values()), f"{table}: one clause per column"
    logs_comment, logs_cols = plan["otel_logs"]
    for kind, first_tier in (("k8s-objects", 1), ("k8s-changes", 1), ("node-syslog", 2), ("node-state", 3)):
        assert (kind in logs_comment) == (tier >= first_tier), (kind, tier)
        assert (kind in logs_cols["ServiceName"]) == (tier >= first_tier), (kind, tier)
    assert "k8s-events" in logs_comment and "'k8s-events'" in logs_comment


def test_schema_comment_statements_apply_and_clear():
    apply = schema_comments.statements(3, "c3")
    clear = schema_comments.statements(None, "c3")
    assert apply[0].startswith("ALTER TABLE IF EXISTS c3.otel_logs MODIFY COMMENT '")
    assert all(s.startswith("ALTER TABLE IF EXISTS c3.") for s in apply + clear)
    assert len(apply) == len(clear) and all(s.endswith(" ''") for s in clear)
    assert any("COMMENT COLUMN IF EXISTS Body '" in s for s in apply)
    with pytest.raises(ValueError):
        schema_comments.comments(7)


@pytest.mark.parametrize("path", [ROUTING_NO_KUBECTL_DESC, ROUTING_NO_KUBECTL_BARE, *(SKILLS_DIR / f"tier{t}-desc" / SKILL_NAME / "SKILL.md" for t in range(5))])
def test_variant_texts_name_nothing_benchmark_specific(path: Path):
    _leak_check(path.read_text(), path.name)


# ----------------------------------------------------------------------------- report and registrations
def test_families_of_the_ablation_arms_are_their_own():
    for harness in ("claudecode", "codex"):
        assert report.family_of(f"{harness}_chsql_only_t0_desc", 0) == "chsql_desc_t0"
        assert report.family_of(f"{harness}_chsql_only_t3_desc", 3) == "chsql_desc_t3"
        assert report.family_of(f"{harness}_chsql_only_t0_bare", 0) == "chsql_bare_t0"
        assert report.family_of(f"{harness}_chsql_only_t3_bare", 3) == "chsql_bare_t3"
        assert report.family_of(f"{harness}_chsql_only_t3", 3) == "chsql_only_t3"
        assert report.family_of(f"{harness}_chsql_t3", 3) == "kubectl_chsql_t3"
        assert report.family_of(f"{harness}_chsql", 2) == "kubectl_chsql"
    for fam in ("chsql_desc_t0", "chsql_desc_t3", "chsql_bare_t0", "chsql_bare_t3"):
        assert fam in report.FAMILY_ORDER and fam in report.FAMILY_LABEL
    assert report.FAMILY_LABEL["chsql_only_t3"] == "SQL with skill only, tier 3"
    assert report.FAMILY_LABEL["kubectl_chsql_t3"] == "kubectl + SQL with skill (tier 3)"
    assert report.FAMILY_LABEL["chsql_desc_t3"].startswith("SQL, description only") and report.FAMILY_LABEL["chsql_bare_t3"].startswith("SQL, schema comments only")


def test_report_constants_match_the_report_module():
    constants = json.loads((REPO / "clickstack" / "webapp" / "lib" / "report-constants.json").read_text())
    assert constants["famOrder"] == report.FAMILY_ORDER and constants["famLabel"] == report.FAMILY_LABEL, "run report.py --write-constants"


def test_ablation_arms_are_registered_and_profiled():
    reg = {a["name"]: a for a in yaml.safe_load((REPO / "agents.yaml").read_text())["agents"]}
    for name in NEW_AGENTS:
        r = reg[name]
        harness, tier, variant = name.split("_")[0], name.rsplit("_t", 1)[1][0], name.rsplit("_", 1)[1]
        assert r["cluster_access"] is False and r["kickoff_env"]["CLICKSTACK_EXPECT_KUBECTL"] == "false"
        assert r["kickoff_env"]["CLICKSTACK_TIER"] == tier
        assert r["kickoff_env"]["CHSQL_SKILL_VARIANT"] == ("desc" if variant == "desc" else "none")
        assert (r["kickoff_env"].get("CHSQL_SCHEMA_COMMENTS") == "true") == (variant == "bare")
        assert r["kickoff_command"] == reg[f"{harness}_chsql_only_t3"]["kickoff_command"]
        assert r["agent_version"] == reg[f"{harness}_chsql_only_t3"]["agent_version"]
        profile = campaign.arm_profile(reg, name)
        assert profile["schema_comments"] == (variant == "bare") and profile["stages"] == ["diagnosis"] and profile["tier"] == int(tier)
    assert campaign.arm_profile(reg, "claudecode_chsql_only_t3")["schema_comments"] is False
    assert campaign.arm_profile(reg, "claudecode")["schema_comments"] is False
