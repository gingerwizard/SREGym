#!/usr/bin/env bash
# Run ON THE LAPTOP (ssh config ~/.ssh/sregym_config, IAP tunnel; `gcloud auth login` first if the tunnel refuses):
# launch the SQL skill ablation on the given clusters and chain stage 2 behind stage 1. Idempotent: a cluster whose
# stage 1 queue is already running is not relaunched, and a cluster whose stage 2 waiter already exists is not
# chained twice.
#   bash clickstack/fleet/launch_ablation.sh c2 c3 c4 c5 c6 c7 c8      # or: all
# Stage 1 queue files: clickstack/fleet/phase3/<cluster>.queue (campaign phase1-ablation, the 17 Lite problems).
# Stage 2 queue files: clickstack/fleet/phase3-stage2/<cluster>.queue (campaign phase2-ablation, the 54 further problems).
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
SSH_CFG=${SREGYM_SSH_CONFIG:-$HOME/.ssh/sregym_config}
SSH="ssh -F $SSH_CFG -o BatchMode=yes -o ConnectTimeout=40 -o StrictHostKeyChecking=no"
CLUSTERS=("$@"); [ "${1:-}" = "all" ] && CLUSTERS=($(python3 -c "import json; print(' '.join(json.load(open('clickstack/fleet/clusters.json'))))"))
[ ${#CLUSTERS[@]} -gt 0 ] || { echo "usage: $0 <cluster>... | all"; exit 1; }
rc=0
for c in "${CLUSTERS[@]}"; do
    runner=$(python3 -c "import json; print(json.load(open('clickstack/fleet/clusters.json'))['$c']['runner'])") || { rc=1; continue; }
    q1=clickstack/fleet/phase3/$c.queue; q2=clickstack/fleet/phase3-stage2/$c.queue
    echo "== $c ($runner)"
    if ! $SSH "$runner" true 2>/dev/null; then echo "!! cannot reach $runner (IAP tunnel; run 'gcloud auth login' if the token expired)"; rc=1; continue; fi
    # stage 1: the run_queue process shows the expanded queue path, so match on fleet/queue at the end of the line
    pid=$($SSH "$runner" 'pgrep -f "^bash clickstack/fleet/run_queue[.]sh .*fleet/queue$" | head -1')
    if [ -n "$pid" ]; then
        echo "stage 1 already running (pid $pid): $($SSH "$runner" 'grep -E "^===" ~/fleet-queue.log | tail -1 | cut -c1-120')"
    else
        # park the previous campaigns' queue files and logs so status.sh shows only this run
        $SSH "$runner" 'mkdir -p ~/fleet/old-phase2 && for f in ~/fleet/queue ~/fleet/queue.new ~/fleet/queue2 ~/fleet/queue3 ~/fleet/queue4 ~/fleet/queue5 ~/fleet/queue6 ~/fleet-queue*.log; do [ -e "$f" ] && mv "$f" ~/fleet/old-phase2/ 2>/dev/null; done; true'
        $SSH "$runner" 'mkdir -p ~/fleet && cat > ~/fleet/queue' < "$q1"
        $SSH "$runner" 'cd ~/SREGym && setsid nohup bash clickstack/fleet/run_queue.sh ~/fleet/queue > ~/fleet-queue.log 2>&1 < /dev/null & disown; sleep 3'
        pid=$($SSH "$runner" 'pgrep -f "^bash clickstack/fleet/run_queue[.]sh .*fleet/queue$" | head -1')
        if [ -z "$pid" ]; then echo "!! stage 1 did not start on $runner"; $SSH "$runner" 'tail -3 ~/fleet-queue.log | cut -c1-160'; rc=1; continue; fi
        echo "stage 1 started (pid $pid): $(grep -c . "$q1") pair(s)"
    fi
    # stage 2: write the queue (harmless if already there) and chain it unless a waiter exists
    $SSH "$runner" 'cat > ~/fleet/queue2' < "$q2"
    waiter=$($SSH "$runner" 'pgrep -f "while kill -0 .*fleet/queue2" | head -1')
    if [ -n "$waiter" ]; then echo "stage 2 already chained (waiter pid $waiter): $(grep -c . "$q2") pair(s)"; continue; fi
    $SSH "$runner" "cd ~/SREGym && bash clickstack/fleet/chain_queue.sh $pid ~/fleet/queue2 queue2" | sed 's/^/stage 2: /'
done
exit $rc
