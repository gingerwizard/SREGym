#!/usr/bin/env python3
"""Run ON THE LAPTOP (ssh config ~/.ssh/sregym_config, IAP tunnel; `gcloud auth login` first if the tunnel refuses):
queue the no-skills campaign on every cluster behind whatever campaign queue is running there, without changing the
runner's code until that queue has finished.

  python3 clickstack/fleet/launch_noskill.py --dry-run            # what would be staged and chained
  python3 clickstack/fleet/launch_noskill.py [c2 c3 ...]          # default: every cluster

For each cluster it
  1. checks that the files this change replaces are, on the runner, byte for byte the base version (--base, default
     origin/ablation-launch), so nothing local to the runner is overwritten later
  2. stages the changed and new files under ~/noskill-stage (nothing in ~/SREGym is touched), with checksums
  3. writes the stage 1 queue to ~/fleet/queue3 (phase1-noskill) and the stage 2 queue to ~/fleet/queue4 (phase2-noskill)
  4. starts clickstack/fleet/chain_noskill.sh from the staging directory, waiting on the pid of the last queue of the
     running campaign; that script applies the files, self-checks, runs a gated shakedown per agent and then the queues
Idempotent: a cluster whose chain is already waiting is left alone. Every ssh call has a local timeout.
"""
import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FLEET = REPO / "clickstack" / "fleet"
SSH = ["ssh", "-F", os.path.expanduser(os.environ.get("SREGYM_SSH_CONFIG", "~/.ssh/sregym_config")), "-o", "BatchMode=yes",
       "-o", "ConnectTimeout=25", "-o", "StrictHostKeyChecking=no"]
# Files the runners never need for a campaign: tests, notes, the web app's generated constants.
SKIP_PREFIXES = ("tests/", "clickstack/notes/", "clickstack/webapp/", "documentation.md", "CLICKSTACK_PLAN.md")


def git(*args: str, binary: bool = False):
    out = subprocess.run(["git", "-C", str(REPO), *args], check=True, capture_output=True).stdout
    return out if binary else out.decode()


def sh(runner: str, cmd: str, stdin: bytes | None = None, timeout: int = 60) -> str:
    try:
        r = subprocess.run(SSH + [runner, cmd], input=stdin, capture_output=True, timeout=timeout)
        return (r.stdout + r.stderr).decode(errors="replace").strip()
    except subprocess.TimeoutExpired:
        return "TIMEOUT"


def changed_files(base: str) -> tuple[list[str], list[str]]:
    """(modified, added) between the base and the working tree's HEAD, runtime files only."""
    modified, added = [], []
    for line in git("diff", "--name-status", f"{base}..HEAD").splitlines():
        status, path = line.split("\t", 1)
        if path.startswith(SKIP_PREFIXES):
            continue
        if status == "M":
            modified.append(path)
        elif status == "A":
            added.append(path)
        else:
            raise SystemExit(f"unexpected change {line!r}: this launcher stages modified and added files only")
    return modified, added


def build_stage(base: str) -> tuple[bytes, list[str], list[str]]:
    modified, added = changed_files(base)
    if git("status", "--porcelain").strip():
        raise SystemExit("the working tree has uncommitted changes; commit them so the staged files are the committed ones")
    base_sums = "".join(f"{hashlib.sha256(git('show', f'{base}:{p}', binary=True)).hexdigest()}  {p}\n" for p in modified)
    staged_sums = "".join(f"{hashlib.sha256((REPO / p).read_bytes()).hexdigest()}  files/{p}\n" for p in modified + added)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for p in modified + added:
            tar.add(REPO / p, arcname=f"files/{p}")
        for name, text in (("base.sha256", base_sums), ("staged.sha256", staged_sums), ("HEAD", git("rev-parse", "HEAD"))):
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue(), modified, added


STATE_CMD = (
    'w=$(pgrep -f "^bash -c while kill -0 .*fleet/queue2" | head -1); '
    'p2=$(pgrep -f "run_queue[.]sh /home/sregym/fleet/queue2$" | head -1); '
    'p1=$(pgrep -f "run_queue[.]sh /home/sregym/fleet/queue$" | head -1); '
    'ch=$(pgrep -f "chain_noskil[l].sh" | head -1); '
    'q=$(ls ~/fleet/queue3 ~/fleet/queue4 2>/dev/null | wc -l | tr -d " "); '
    'echo "waiter=$w p2=$p2 p1=$p1 chain=$ch existing=$q"'
)
STAGE_CMD = (
    "rm -rf ~/noskill-stage && mkdir -p ~/noskill-stage && tar xzf - -C ~/noskill-stage && cd ~/noskill-stage && "
    "sha256sum --quiet -c staged.sha256 && echo staged-ok"
)


def launch_one(c: str, runner: str, stage: bytes, modified: list[str], base: str, dry_run: bool) -> bool:
    """Stage and chain on one cluster. Returns False when the cluster needs attention."""
    files = ((3, FLEET / "noskill" / f"{c}.queue"), (4, FLEET / "noskill-stage2" / f"{c}.queue"))
    queues = [(n, q.read_text()) for n, q in files if q.is_file() and q.read_text().strip()]
    print(f"== {c} ({runner}): " + ", ".join(f"queue{n} {len(t.splitlines())} pair(s)" for n, t in queues))
    state = sh(runner, STATE_CMD)
    if "waiter=" not in state:
        print(f"   !! unreachable ({state[:120]}); skipped")
        return False
    kv = dict(x.split("=", 1) for x in state.split())
    print(f"   state: {state}")
    if kv["chain"]:
        print(f"   chain already waiting (pid {kv['chain']}); left alone")
        return True
    target = kv["waiter"] or kv["p2"]
    if not target:
        print("   !! no stage 2 queue or waiter found for the running campaign; skipped (start the queues by hand)")
        return False
    if kv["existing"] != "0":
        print("   !! ~/fleet/queue3 or ~/fleet/queue4 already exists; skipped")
        return False
    # 1. the runner's copies of the files to be replaced must be the base versions
    check = sh(runner, "cd ~/SREGym && sha256sum " + " ".join(modified))
    have = {line.split()[1]: line.split()[0] for line in check.splitlines() if len(line.split()) == 2}
    differ = [p for p in modified if have.get(p) != hashlib.sha256(git("show", f"{base}:{p}", binary=True)).hexdigest()]
    if differ:
        print(f"   !! runner files differ from {base}: {differ}; skipped")
        return False
    print(f"   runner's {len(modified)} file(s) to be replaced match {base}")
    if dry_run:
        print(f"   dry run: would stage, write queue files and chain behind pid {target}")
        return True
    # 2. stage
    out = sh(runner, STAGE_CMD, stdin=stage, timeout=120)
    if not out.endswith("staged-ok"):
        print(f"   !! staging failed: {out[-200:]}")
        return False
    # 3. queue files
    for n, text in queues:
        out = sh(runner, f"mkdir -p ~/fleet && cat > ~/fleet/queue{n} && wc -l < ~/fleet/queue{n}", stdin=text.encode())
        if out.strip() != str(len(text.splitlines())):
            print(f"   !! could not write ~/fleet/queue{n}: {out[-120:]}; skipped")
            return False
    # 4. chain
    chain = (
        f"nohup setsid bash ~/noskill-stage/files/clickstack/fleet/chain_noskill.sh {target} > ~/fleet-noskill-chain.log 2>&1 < /dev/null & "
        "sleep 2; tail -1 ~/fleet-noskill-chain.log"
    )
    print(f"   chained behind pid {target}: {sh(runner, chain, timeout=40)[:200]}")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clusters", nargs="*")
    ap.add_argument("--base", default="origin/ablation-launch", help="the commit the runners' code was synced from")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    clusters = json.loads((FLEET / "clusters.json").read_text())
    stage, modified, added = build_stage(args.base)
    head = git("rev-parse", "--short", "HEAD").strip()
    print(f"stage: {len(modified)} modified and {len(added)} new file(s), {len(stage) // 1024} KiB, HEAD {head}")
    for p in modified:
        print(f"  M {p}")
    for p in added:
        print(f"  A {p}")
    results = [launch_one(c, clusters[c]["runner"], stage, modified, args.base, args.dry_run) for c in args.clusters or list(clusters)]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
