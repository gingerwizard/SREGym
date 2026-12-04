import { NextResponse } from "next/server";
import constants from "@/lib/report-constants.json";
import { config, rows } from "@/lib/clickhouse";

export const dynamic = "force-dynamic";

/** Arms that are decided and queued but not yet in report-constants.json (clickstack/report.py writes that file, and
 *  a test keeps the two equal). Each is listed after its anchor arm with a red dot until its first attempt loads.
 *  An entry is ignored once the constants carry the family, so this list empties itself as report.py catches up. */
const QUEUED_FAMILIES: { family: string; label: string; after: string }[] = [
  { family: "obs_only_noskill", label: "stock tools, MCP only, no skills (Prometheus, Loki, Jaeger tools; no kubectl)", after: "obs_only" },
  { family: "only_t0_noskill", label: "ClickStack only, tier 0, no skills", after: "only_t0" },
];

function withQueuedFamilies(base: { famOrder: string[]; famLabel: Record<string, string> }) {
  const famOrder = [...base.famOrder];
  const famLabel = { ...base.famLabel };
  for (const q of QUEUED_FAMILIES) {
    if (famOrder.includes(q.family)) continue;
    const at = famOrder.indexOf(q.after);
    famOrder.splice(at < 0 ? famOrder.length : at + 1, 0, q.family);
    famLabel[q.family] = q.label;
  }
  return { famOrder, famLabel };
}

/** Vocabulary and configuration the report core needs: arm order and labels, problem sets, where the SQL tab should
 *  send queries, and the schema of the results tables (names only, nothing secret). */
export async function GET() {
  try {
    const c = config();
    const [setRows, colRows, faultRows] = await Promise.all([
      rows<{ set_name: string; problem: string }>(`SELECT set_name, problem FROM ${c.problemSets} FINAL ORDER BY set_name, problem`),
      rows<{ table: string; name: string; type: string }>(
        `SELECT table, name, type FROM system.columns WHERE database = {db:String} AND table IN ({tables:Array(String)}) ORDER BY table, position`,
        { db: c.database, tables: [c.attempts, c.toolCalls, c.problemSets].map((t) => t.split(".")[1]) },
      ),
      // alias must not shadow the column used in WHERE (ClickHouse would see an aggregate in WHERE)
      rows<{ problem: string; fault_text: string }>(`SELECT problem, anyLast(fault) AS fault_text FROM ${c.attempts} FINAL WHERE fault != '' GROUP BY problem`),
    ]);
    const faults: Record<string, string> = {};
    for (const r of faultRows) faults[r.problem] = r.fault_text;
    const sets: Record<string, string[]> = {};
    for (const r of setRows) (sets[r.set_name] ??= []).push(r.problem);
    const schema: Record<string, [string, string][]> = {};
    for (const r of colRows) (schema[r.table] ??= []).push([r.name, r.type]);
    return NextResponse.json({
      ...constants,
      ...withQueuedFamilies(constants),
      sets,
      faults,
      ch: { proxy: "/api/sql", database: c.database, tables: { scored: c.scored, calls: c.toolCalls }, schema },
    }, { headers: { "Cache-Control": "private, max-age=60" } });
  } catch (e) {
    return NextResponse.json({ error: String(e) }, { status: 500 });
  }
}
