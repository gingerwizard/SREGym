"""Codex agent with the ClickHouse MCP server (raw SQL) attached.

The ClickHouse-SQL counterpart of clients.codex_clickstack: the CLI is started with the ClickHouse MCP
server (mcp-clickhouse, read-only database user) as a config override, and AGENTS.md carries the routing
note plus the tier's clickhouse-sql skill. CLICKSTACK_TIER, CHSQL_MCP_URL and CLICKSTACK_EXPECT_KUBECTL
mean the same as for clients.claudecode_chsql.
"""

import json
import logging
import os
from pathlib import Path

from clients.claudecode_chsql.claudecode_agent import (
    MCP_SERVER_KEY,
    SKILL_NAME,
    check_cluster_access_expectation,
    chsql_mcp_url,
    chsql_skill_variant,
    chsql_tier,
    remove_kubectl_from_container,
    routing_path,
    skill_source,
)
from clients.codex.codex_agent import CodexAgent

logger = logging.getLogger("all.codex_chsql.agent")


def skill_text(tier: int, variant: str = "full") -> str:
    source = skill_source(tier, variant)
    return (source / "SKILL.md").read_text() if source is not None else ""


def agents_md(tier: int, kubectl: bool, variant: str = "full") -> str:
    """Standing instructions for Codex: the routing note, then the skill body (frontmatter removed).

    The no-skill variant writes the routing note alone: the tables' schema comments are the only description
    of the data the agent gets.
    """
    routing = routing_path(kubectl, variant).read_text()
    text = skill_text(tier, variant)
    if not text:
        return routing
    body = text.split("\n---\n", 1)[-1] if text.startswith("---") else text
    return f"{routing}\n\n{body}"


class ClickHouseSqlCodexAgent(CodexAgent):
    def _build_command(self, instruction: str) -> list[str]:
        command = super()._build_command(instruction)
        separator = command.index("--")
        extra = ["-c", f"mcp_servers.{MCP_SERVER_KEY}.url={json.dumps(chsql_mcp_url())}",
                 "-c", f"mcp_servers.{MCP_SERVER_KEY}.startup_timeout_sec=60"]
        return command[:separator] + extra + command[separator:]

    def run(self, instruction: str) -> int:
        variant = chsql_skill_variant()
        tier = chsql_tier()
        kubectl = check_cluster_access_expectation()
        if not kubectl:
            remove_kubectl_from_container()
        text = agents_md(tier, kubectl, variant)
        written = []
        for root in (self.codex_home, Path.cwd()):
            try:
                (root / "AGENTS.md").write_text(text)
                written.append(str(root / "AGENTS.md"))
            except OSError as exc:
                logger.warning(f"could not write AGENTS.md under {root}: {exc}")
        if not written:
            raise RuntimeError("could not write AGENTS.md anywhere")
        logger.info(f"wrote routing note and {SKILL_NAME} tier {tier} ({variant}) to {written}")
        (self.logs_dir / "chsql-run.json").write_text(
            json.dumps({"tier": tier, "kubectl": kubectl, "mcp_url": chsql_mcp_url(), "skill": SKILL_NAME if variant != "none" else None,
                        "skill_variant": variant, "harness": "codex", "backend": "clickhouse-sql"}, indent=2)
        )
        return super().run(instruction)
