## In this environment

The ClickHouse MCP tool `mcp__clickhouse__run_query` is your only interface to the cluster. There is no
`kubectl`, no kubeconfig and no network path to the Kubernetes API. Bash is available for everything
else, such as HTTP calls to the conductor API.

- This cluster's telemetry is in the ClickHouse database `default`. The tables and their columns carry
  comments that describe what they hold: `mcp__clickhouse__list_tables` with `database: default`
  returns every table with its comment and its columns, and `DESCRIBE default.<table>` shows the columns.
- The database user is read-only, results are capped at 500 rows and 60 seconds per query, and there
  are no saved searches, dashboards or alert tools: write plain SELECT statements with a LIMIT.
