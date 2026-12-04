import { NextResponse } from "next/server";
import { config, rows } from "@/lib/clickhouse";

export const dynamic = "force-dynamic";

/** How a shell command is recognised as the submission of the diagnosis: it names the conductor's submit endpoint or
 *  assigns the answer's `solution` field. The stored command text is cut at 300 characters, so a long answer can hide
 *  the URL; the `solution` forms catch those. clickstack/report.py uses the same pattern (SUBMISSION_RE). */
const SUBMISSION_RE = String.raw`(?i)host\.docker\.internal:8000/submit|["']solution["']\s*:|\bsolution\s*=`;

/** Every attempt, in the shape the report core expects, without the long texts, the judge checklist and the tool
 *  traces (those come from /api/attempt and /api/queries on demand); the fault text per problem comes with /api/config.
 *
 *  n_presub is the number of tool calls before the diagnosis was submitted: MCP tool calls, kubectl commands and other
 *  shell commands issued before the first shell command recognised as the submission. Where none is recognised, an arm
 *  without kubectl ends with its submission, so its last shell command is taken; with kubectl the value stays null,
 *  as it does for an attempt with no recorded tool trace. */
export async function GET() {
  try {
    const c = config();
    const data = await rows<Record<string, any>>(`
      SELECT a.campaign AS campaign, a.cluster AS cluster, toString(a.run_started_at) AS run_started_at, a.run_dir AS run_dir, a.model AS model,
             a.harness AS harness, a.agent AS agent, a.family AS family, a.tier AS tier, a.kubectl AS kubectl, a.problem AS problem, a.attempt AS attempt,
             a.in_progress AS in_progress, a.diagnosis AS diagnosis, a.composite AS composite, a.mitigation AS mitigation, a.mode AS mode,
             a.ttd_s AS ttd_s, a.ttm_s AS ttm_s, a.tokens_total AS tokens_total, a.tokens_input AS tokens_input, a.tokens_output AS tokens_output,
             a.tokens_cached AS tokens_cached, a.cost_usd AS cost_usd, a.agent_wall_s AS agent_wall_s, a.turns AS turns, a.n_mcp AS n_mcp,
             a.n_kubectl AS n_kubectl, a.n_shell AS n_shell, a.n_sql AS n_sql, a.n_errors AS n_errors, a.n_probe AS n_probe, a.n_fix AS n_fix,
             a.n_scripted AS n_scripted, a.n_cs AS n_cs, a.n_sqlmcp AS n_sqlmcp, a.n_obsmcp AS n_obsmcp, a.tools AS tools, a.tool_err AS tool_err,
             a.kverbs AS kverbs, a.areas AS areas, a.shell_kinds AS shell_kinds, a.run_status AS run_status, a.timed_out AS timed_out,
             a.deploy_failed AS deploy_failed, a.incomplete_reason AS incomplete_reason, a.unscored AS unscored,
             a.blocked_requests AS blocked_requests, a.skill_read AS skill_read, a.mcp_version AS mcp_version, a.judge_model AS judge_model,
             multiIf(pre.n_sub > 0, arrayCount(x -> x < pre.first_sub, pre.idx),
                     NOT a.kubectl AND pre.n_cmd > 0, arrayCount(x -> x < pre.last_cmd, pre.idx),
                     NULL) AS n_presub
      FROM (SELECT * FROM ${c.attempts} FINAL) AS a
      LEFT JOIN (
        SELECT run_dir,
               groupUniqArrayIf(i, kind IN ('mcp', 'kubectl', 'shell')) AS idx,
               minIf(i, kind IN ('shell', 'kubectl') AND match(args, {submission_re:String})) AS first_sub,
               countIf(kind IN ('shell', 'kubectl') AND match(args, {submission_re:String})) AS n_sub,
               maxIf(i, kind IN ('shell', 'kubectl')) AS last_cmd,
               countIf(kind IN ('shell', 'kubectl')) AS n_cmd
        FROM ${c.toolCalls} GROUP BY run_dir
      ) AS pre ON pre.run_dir = a.run_dir
      ORDER BY campaign, agent, model, problem, attempt`,
      // a String parameter is read with backslash escapes, so the pattern's own backslashes are doubled
      { submission_re: SUBMISSION_RE.replace(/\\/g, "\\\\") }, { max_result_rows: "0", max_result_bytes: "0" });
    for (const a of data) {
      a.tokens = a.tokens_total == null ? null : { total_tokens: a.tokens_total, input_tokens: a.tokens_input, output_tokens: a.tokens_output, cached_input_tokens: a.tokens_cached };
      delete a.tokens_total; delete a.tokens_input; delete a.tokens_output; delete a.tokens_cached;
      a.run_started_at = a.run_started_at === "\\N" ? null : a.run_started_at;
    }
    return NextResponse.json(data, { headers: { "Cache-Control": "private, max-age=60" } });
  } catch (e) {
    return NextResponse.json({ error: String(e) }, { status: 500 });
  }
}
