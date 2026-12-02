#!/usr/bin/env bash
# Run ON A RUNNER after its ~/SREGym checkout has been brought up to date (the runners are not git clones of
# the fork; the primary rsyncs the repository to them, excluding .git, .venv, results and the web app build):
#   rsync -az --exclude .git --exclude .venv --exclude results --exclude node_modules --exclude .next --exclude .vercel --exclude __pycache__ --exclude .claude ./ <runner>:~/SREGym/
#   ssh <runner> bash -s < clickstack/fleet/runner_update.sh
# Rebuilds the ClickStack and SQL skills for this cluster's database, restarts the MCP servers and probes the SQL server.
set -uo pipefail
cd ~/SREGym || exit 1
export PATH="$HOME/.local/bin:$PATH"
set -a; . "$HOME/.config/sregym/sregym.env"; set +a
echo "== $(hostname): database ${CLICKSTACK_DATABASE:-default}"
uv run python clients/claudecode_chsql/skills/build_skills.py "${CLICKSTACK_DATABASE:-default}" > /dev/null && echo "sql skills built (full and description-only, routing notes)"
uv run python clients/claudecode_clickstack/skills/build_skills.py "${CLICKSTACK_DATABASE:-default}" > /dev/null && echo "clickstack skills built"
grep -c "chsql_only_t[03]_\(desc\|bare\)" agents.yaml | sed 's/^/new agents registered: /'
sudo -n systemctl restart sregym-chsql-mcp sregym-mcp-proxy && sleep 3 && systemctl is-active sregym-chsql-mcp sregym-mcp-proxy | tr '\n' ' ' && echo
bash clickstack/chsql_probe.sh 2>&1 | tail -4
