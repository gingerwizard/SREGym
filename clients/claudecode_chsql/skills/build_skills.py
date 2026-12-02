#!/usr/bin/env python3
"""Compose the per-tier clickhouse-sql skills from the shared sections (SQL flavour of the ClickStack skills).

Tier N contains sections 00..N0. Two variants are generated and committed:

- `tier{N}/clickhouse-sql/SKILL.md`: the full skill, data description plus example queries ("SQL with skill").
- `tier{N}-desc/clickhouse-sql/SKILL.md`: the same text with the "Query patterns" section and every example
  SQL statement removed ("SQL, description only"). Tables, columns, the record kinds that partition the logs
  table, the JSON-in-Body note and the time-filter and LIMIT hygiene stay; nothing that shows a query goes.

The routing notes for the description-only and the no-skill variant ("SQL, schema comments only") are
generated here too, because they name the cluster's database like the skills do.

  uv run python clients/claudecode_chsql/skills/build_skills.py [database]
"""
from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).parent
CLIENT_DIR = HERE.parent
SECTIONS = sorted((HERE / "sections").glob("*.md"))
TIERS = {
    0: "container logs, Kubernetes Events, node logs, metrics and traces",
    1: "that plus Kubernetes object snapshots and the change history of workloads, Services, Nodes and volumes",
    2: "that plus ConfigMaps, policies, RBAC, webhooks, operator objects and control-plane logs",
    3: "that plus per-node kernel, network and kubelet configuration records",
    4: "the same data as tier 3, plus investigation rules: read whole manifests, look for a second cause, name the origin not the victim",
}
VARIANTS = ("full", "desc")
FRONTMATTER = """---
name: clickhouse-sql
description: How this cluster's telemetry and Kubernetes state are stored in ClickHouse and how to query them with SQL through the clickhouse MCP tool. Read before the first query. Covers {scope}.
---

# Investigating this cluster with SQL on ClickHouse

This skill describes what `mcp__clickhouse__run_query` can see in this environment and the SQL
patterns that work. It describes the data, not any particular incident.

"""
FRONTMATTER_DESC = """---
name: clickhouse-sql
description: How this cluster's telemetry and Kubernetes state are stored in ClickHouse, for querying with SQL through the clickhouse MCP tool. Read before the first query. Covers {scope}.
---

# Investigating this cluster with SQL on ClickHouse

This skill describes what `mcp__clickhouse__run_query` can see in this environment: the tables, their
columns and the kinds of record they hold. It describes the data, not any particular incident.

"""

# Routing notes (appended to the system prompt by Claude Code, written to AGENTS.md by Codex) for the two
# telemetry-only variants. The full variant's notes are the committed routing_*.md files, unchanged.
ROUTING_DESC = """## In this environment

The ClickHouse MCP tool `mcp__clickhouse__run_query` is your only interface to the cluster. There is no
`kubectl`, no kubeconfig and no network path to the Kubernetes API. Bash is available for everything
else, such as HTTP calls to the conductor API.

- Read the `clickhouse-sql` skill before your first query. It explains which tables and columns exist
  and how Kubernetes state is stored.
- Work in SQL: aggregate first (counts, error rates, latest state per object), then read individual rows.
  `mcp__clickhouse__list_tables` on database `{database}` lists the tables if you need to check.
- The database user is read-only, results are capped at 500 rows and 60 seconds per query, and there
  are no saved searches, dashboards or alert tools: write plain SELECT statements with a LIMIT.
"""
ROUTING_BARE = """## In this environment

The ClickHouse MCP tool `mcp__clickhouse__run_query` is your only interface to the cluster. There is no
`kubectl`, no kubeconfig and no network path to the Kubernetes API. Bash is available for everything
else, such as HTTP calls to the conductor API.

- This cluster's telemetry is in the ClickHouse database `{database}`. The tables and their columns carry
  comments that describe what they hold: `mcp__clickhouse__list_tables` with `database: {database}`
  returns every table with its comment and its columns, and `DESCRIBE {database}.<table>` shows the columns.
- The database user is read-only, results are capped at 500 rows and 60 seconds per query, and there
  are no saved searches, dashboards or alert tools: write plain SELECT statements with a LIMIT.
"""

SQL_SPAN = re.compile(r"`SELECT\b[^`]*`")
CODE_SPAN = re.compile(r"`[^`]*`")


def _drop_query_patterns(text: str) -> str:
    """Remove the '## Query patterns' section (heading to the next heading)."""
    out, skipping = [], False
    for line in text.split("\n"):
        if line.startswith("## "):
            skipping = line.strip() == "## Query patterns"
            if skipping:
                continue
        if not skipping:
            out.append(line)
    return "\n".join(out)


def _split_bullets(block: str) -> list[str]:
    bullets: list[str] = []
    for line in block.split("\n"):
        if line.startswith("- ") or not bullets:
            bullets.append(line)
        else:
            bullets[-1] += "\n" + line
    return bullets


def _drop_sentences_with_statements(block: str) -> str | None:
    """Join a paragraph, mask its code spans, drop every sentence that holds a SELECT statement."""
    para = " ".join(line.strip() for line in block.split("\n") if line.strip())
    spans: dict[str, str] = {}

    def mask(m: re.Match) -> str:
        key = f"\x00{len(spans)}\x00"
        spans[key] = m.group(0)
        return key

    masked = CODE_SPAN.sub(mask, para)
    sentences = re.split(r"(?<=\.)\s+", masked)
    kept = [s for s in sentences if not any(SQL_SPAN.fullmatch(spans[k]) for k in re.findall(r"\x00\d+\x00", s))]
    if not kept:
        return None
    text = " ".join(kept)
    for key, span in spans.items():
        text = text.replace(key, span)
    return text


def strip_examples(text: str) -> str:
    """The description-only variant of a section: no query-pattern section, no example statements."""
    text = _drop_query_patterns(text)
    blocks = []
    for block in text.split("\n\n"):
        if not SQL_SPAN.search(block):
            blocks.append(block)
            continue
        stripped = block.lstrip()
        if stripped.startswith("- "):
            bullets = [b for b in _split_bullets(block) if not SQL_SPAN.search(b)]
            if bullets:
                blocks.append("\n".join(bullets))
            continue
        if stripped.startswith("|") or stripped.startswith("#"):
            blocks.append(block)
            continue
        kept = _drop_sentences_with_statements(block)
        if kept:
            blocks.append(kept)
    out = "\n\n".join(blocks)
    # prose that pointed at a removed example
    out = out.replace(" as shown above", "").replace("\nPatterns:\n", "\nWhere things are in the manifests:\n")
    assert not SQL_SPAN.search(out), "an example statement survived the stripping"
    return re.sub(r"\n{3,}", "\n\n", out)


def section_text(path: Path, database: str, variant: str) -> str:
    text = path.read_text().rstrip().replace("default.otel_", f"{database}.otel_")
    if variant == "desc":
        text = strip_examples(text).rstrip()
    return text + "\n"


def skill_dir_name(tier: int, variant: str) -> str:
    return f"tier{tier}" if variant == "full" else f"tier{tier}-{variant}"


def build(dest: Path = HERE, database: str = "default", variant: str = "full") -> dict[int, int]:
    """Write the skills of one variant; returns the word count per tier.

    database: the ClickHouse database this cluster writes to; the sections are written for `default`.
    """
    if variant not in VARIANTS:
        raise ValueError(f"unknown skill variant {variant!r}; known: {VARIANTS}")
    frontmatter = FRONTMATTER if variant == "full" else FRONTMATTER_DESC
    words = {}
    for tier, scope in TIERS.items():
        parts = [section_text(p, database, variant) for p in SECTIONS if int(p.name[:2]) <= tier * 10]
        out = dest / skill_dir_name(tier, variant) / "clickhouse-sql" / "SKILL.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(frontmatter.format(scope=scope) + "\n".join(parts))
        words[tier] = len(out.read_text().split())
        print(f"wrote {out} ({words[tier]} words)")
    return words


def build_routing(dest: Path = CLIENT_DIR, database: str = "default") -> None:
    """Write the routing notes of the description-only and no-skill variants for this cluster's database."""
    for name, template in (("routing_no_kubectl_desc.md", ROUTING_DESC), ("routing_no_kubectl_bare.md", ROUTING_BARE)):
        path = dest / name
        path.write_text(template.format(database=database))
        print(f"wrote {path}")


def build_all(dest: Path = HERE, database: str = "default") -> None:
    for variant in VARIANTS:
        build(dest, database, variant)
    build_routing(dest.parent if dest == HERE else dest, database)


if __name__ == "__main__":
    import sys

    build_all(database=sys.argv[1] if len(sys.argv) > 1 else "default")
