# SREGym × ClickStack results app

Next.js app serving the benchmark report from the ClickHouse results database that `clickstack/load_results.py`
fills. The analysis and rendering logic is `lib/report-core.js`, shared with the single-file report that
`clickstack/report.py` builds; this app adds server-side data access so no credential reaches the browser.

- `app/api/attempts` every attempt (no long texts), `app/api/attempt?id=` one attempt's texts and tool calls,
  `app/api/queries` the agents' SQL for a set of attempts, `app/api/sql` read-only free SQL for the SQL tab,
  `app/api/config` vocabulary, problem sets and schema.
- Configuration is environment only (see `.env.example`): ClickHouse URL, user, password, database and table names.
- `middleware.ts` protects every request when `APP_PASSWORD` is set: browsers are sent to `/login`, a one-field form
  that sets a signed cookie (rotating the password signs everyone out); tools may send the password as HTTP Basic
  auth with any username. No Vercel account is needed to open the report.

- **Links reproduce views.** Every filter is read from and written to the query string, so the address bar is a link to
  the view on screen (and "Copy link to this view" copies it): `phase` (`p1`, `p2`, `study` for all 71 problems, `all`)
  or `camps`; `models` (names, `study` or `all`); `arms` (family keys, left out for all); `harness`; `set`; `prob` or
  `xprob`; `q`; `sat` (`1` hides saturated problems); `satbasis` (`study`, the default, judges saturation on the three
  study models whatever the model filter says; `view` on the models in view); `satref`, `satthr`, `satcell`; `mit=1`;
  `balanced=1`; the tab is the hash. Example: `/?phase=p1&models=claude-opus-5-5&arms=stock,obs_only,only_t0&sat=1`.
- **Phases leave out shakedowns.** A campaign joins a phase by name prefix (fills, ablation and no-skill stages
  included); one with `shakedown` in its name counts only under Everything.
- **Calls before submission** (`n_presub`) is computed in `/api/attempts` from the tool_calls table; `documentation.md`
  section 8 gives the definition.
- **Planned arms** come from `report-constants.json` (written by `clickstack/report.py --write-constants`); an arm
  with no attempts yet is listed with a red dot until its first attempt loads.

Local: `cp .env.example .env.local`, fill it in, `npm install`, `npm run dev`.
Deploy: `vercel --scope daleclickhousecs-projects` from this directory (the project's environment variables hold
the credentials); set `APP_PASSWORD` there; the data includes agent transcripts.
