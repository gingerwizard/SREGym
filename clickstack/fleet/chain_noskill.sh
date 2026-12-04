#!/usr/bin/env bash
# Run ON A RUNNER, from the staging directory (not from ~/SREGym), detached:
#   nohup setsid bash ~/noskill-stage/files/clickstack/fleet/chain_noskill.sh <pid> > ~/fleet-noskill-chain.log 2>&1 < /dev/null &
# Waits for process PID (the running campaign queue) and for every other campaign process to end, and only then:
#   1. copies the staged files (~/noskill-stage/files) over ~/SREGym, so the harness does not change under a running campaign
#   2. runs the self-check of the installed code
#   3. runs one shakedown attempt for each agent in this runner's queues and gates on it (campaign noskill-shakedown)
#   4. runs ~/fleet/queue3 (phase1-noskill, the 17 Lite problems) and then ~/fleet/queue4 (phase2-noskill, the 54 further)
# Any failed step stops the chain on this runner; nothing is run after it. No MCP server is restarted and no skill is
# rebuilt: the change adds two notes, four registrations and the code that selects them.
set -uo pipefail
PID=${1:?pid of the running queue}
STAGE=${NOSKILL_STAGE:-$HOME/noskill-stage}
PROBLEM=${NOSKILL_SHAKEDOWN_PROBLEM:-service_wrong_pod_selection_hotel_reservation}
export PATH="$HOME/.local/bin:$PATH"
log() { echo "[$(date -u +%FT%TZ)] $*"; }

log "chain on $(hostname): waiting for pid $PID"
while kill -0 "$PID" 2>/dev/null; do sleep 60; done
# a queue runner, a waiter for one, a campaign or a gap fill; anchored so that a shell which merely launched a queue
# (its command line spells run_queue.sh too) cannot hold the chain
busy() {
    pgrep -f "clickstack/campaign[.]py --name" > /dev/null || pgrep -f "^bash clickstack/fleet/run_queue[.]sh " > /dev/null ||
        pgrep -f "^bash -c while kill -0 .*run_queue[.]sh" > /dev/null || pgrep -f "clickstack/fill_gaps[.]py" > /dev/null
}
while busy; do
    log "another campaign process is still running; waiting"; sleep 120
done

log "applying the staged files"
cd "$STAGE" || { log "no staging directory $STAGE"; exit 1; }
sha256sum --quiet -c staged.sha256 || { log "staged files do not match their checksums; not applying"; exit 1; }
# the files this change replaces must still be the ones it was written against (or already be the staged version)
while read -r sum path; do
    [ -f "$HOME/SREGym/$path" ] || { log "expected file missing on the runner: $path"; exit 1; }
    have=$(sha256sum "$HOME/SREGym/$path" | awk '{print $1}')
    staged=$(sha256sum "files/$path" | awk '{print $1}')
    [ "$have" = "$sum" ] || [ "$have" = "$staged" ] || { log "runner's $path differs from the base this change was written against; not applying"; exit 1; }
done < base.sha256
cp -a files/. "$HOME/SREGym/" || { log "copy failed"; exit 1; }
cd "$HOME/SREGym" || exit 1
set -a; . "$HOME/.config/sregym/sregym.env"; set +a
export SREGYM_PROBLEM_SETS_FILE="$PWD/clickstack/problem_sets.json"

uv run python clickstack/fleet/noskill_gate.py --selfcheck || { log "self-check failed; the campaign is not started"; exit 1; }

# one shakedown attempt per agent this runner will run, with the model of its first queue line
cat "$HOME/fleet/queue3" "$HOME/fleet/queue4" 2>/dev/null | awk 'NF >= 5 && !seen[$5]++ {print $4, $5}' > "$STAGE/shakedown.pairs"
[ -s "$STAGE/shakedown.pairs" ] || { log "no queue lines for this runner; nothing to do"; exit 1; }
while read -r model arm <&3; do
    log "shakedown: $model x $arm on $PROBLEM"
    uv run python clickstack/campaign.py --name noskill-shakedown --problem "$PROBLEM" --n-attempts 1 --models "$model" --arms "$arm" --rerun
    uv run python clickstack/fleet/noskill_gate.py --campaign noskill-shakedown --agent "$arm" || { log "shakedown gate failed for $arm; the campaign is not started"; exit 1; }
done 3< "$STAGE/shakedown.pairs"

for n in 3 4; do
    q="$HOME/fleet/queue$n"
    [ -s "$q" ] || { log "no queue$n on this runner"; continue; }
    log "starting queue$n: $(grep -c . "$q") pair(s)"
    bash clickstack/fleet/run_queue.sh "$q" > "$HOME/fleet-queue$n.log" 2>&1
    log "queue$n finished"
done
log "chain done"
