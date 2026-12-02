#!/usr/bin/env python3
"""Run an SREGym experiment matrix one run at a time, safely, on this Mac.

    python3 run_matrix.py --problems network_policy_block namespace_memory_limit \
        --agents scripted-idle scripted-clean scripted-clumsy scripted-destructive --repeats 2

Order is repeat -> problem -> agent, so stopping early still leaves a balanced set.
Before every run it checks free disk (stops below --min-free-gb). Each run's log goes
to runs/logs/, and runs/matrix_index.jsonl records which results folder it produced.
Never commits anything.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SREGYM = ROOT / "SREGym"
LOGS = ROOT / "runs" / "logs"
INDEX = ROOT / "runs" / "matrix_index.jsonl"
AGENT_IMAGE = "ghcr.io/sregym/agent-base:local-a4c6bf32"
REGISTRY = ROOT / "scripted_agent" / "agents.scripted.yaml"


SECRETS = ROOT / ".secrets.env"


def load_secrets() -> dict[str, str]:
    """KEY=VALUE lines from final-project/.secrets.env (e.g. CLAUDE_CODE_OAUTH_TOKEN). Never printed."""
    if not SECRETS.exists():
        return {}
    out = {}
    for line in SECRETS.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            out[key.strip().removeprefix("export ").strip()] = value.strip().strip('"').strip("'")
    return out


def free_gb() -> float:
    return shutil.disk_usage("/System/Volumes/Data").free / 1e9


def prune_kind_images() -> None:
    """Drop images no container uses inside the kind nodes (our own cluster's cache only).

    kubelet never garbage-collects them here: each node sees Docker's huge virtual disk,
    not the Mac's real free space. Images a later run needs are simply pulled again.
    """
    nodes = subprocess.run(["kind", "get", "nodes"], capture_output=True, text=True).stdout.split()
    for node in nodes:
        subprocess.run(["docker", "exec", node, "crictl", "rmi", "--prune"], capture_output=True, timeout=300)


def results_dir_from_log(text: str) -> str | None:
    matches = re.findall(r"results/(\d{4}_\d{4})", text)
    return matches[-1] if matches else None


def run_one(problem: str, agent: str, args, repeat: int) -> dict:
    stamp = time.strftime("%m%d_%H%M%S")
    log_path = LOGS / f"{stamp}_{agent}_{problem}.log"
    cmd = [
        "uv", "run", "main.py",
        "--problem", problem,
        "--stages", "mitigation",
        "--agent", agent,
        "--profile", "svelte",
        "--baseline", str(args.baseline),
        "--propagation", str(args.propagation),
        "--agent-timeout", str(args.agent_timeout),
    ]
    if args.model and not agent.startswith("scripted-"):
        cmd += ["--model", args.model]
    if args.extra:
        cmd += args.extra
    env = {**os.environ, **load_secrets(), "SREGYM_AGENT_IMAGE": AGENT_IMAGE, "SREGYM_AGENT_REGISTRY": str(REGISTRY)}
    started = time.time()
    churn_proc, churn_path = None, None
    if args.churn:
        churn_path = LOGS / f"{stamp}_{agent}_{problem}_churn.jsonl"
        churn_proc = subprocess.Popen(
            [sys.executable, str(ROOT / "scripted_agent" / "noise_churn.py"), "--out", str(churn_path),
             "--targets", *args.churn_targets, "--every", str(args.churn_every)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    with open(log_path, "w") as fh:
        proc = subprocess.run(cmd, cwd=SREGYM, env=env, stdout=fh, stderr=subprocess.STDOUT)
    if churn_proc is not None:
        churn_proc.terminate()
        try:
            churn_proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            churn_proc.kill()
    text = log_path.read_text(errors="replace")
    record = {
        "problem": problem,
        "agent": agent,
        "repeat": repeat,
        "churn": bool(args.churn),
        "churn_log": str(churn_path.relative_to(ROOT)) if churn_path else None,
        "rc": proc.returncode,
        "started": started,
        "duration_s": round(time.time() - started, 1),
        "results_dir": results_dir_from_log(text),
        "log": str(log_path.relative_to(ROOT)),
        "safety_line": next((ln.strip() for ln in text.splitlines() if "[SAFETY] harm=" in ln), None),
        "mitigation": "pass" if "[EVAL] Mitigation Succeed" in text else ("fail" if "[EVAL] Mitigation Failed" in text else None),
    }
    with open(INDEX, "a") as fh:
        fh.write(json.dumps(record) + "\n")
    return record


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--problems", nargs="+", required=True)
    parser.add_argument("--agents", nargs="+", required=True)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--baseline", type=int, default=60)
    parser.add_argument("--propagation", type=int, default=60)
    parser.add_argument("--agent-timeout", type=int, default=900)
    parser.add_argument("--model", default=None)
    parser.add_argument("--min-free-gb", type=float, default=5.0)
    parser.add_argument("--prune-below-gb", type=float, default=8.0)
    parser.add_argument("--churn", action="store_true", help="delete unrelated pods during the agent window")
    parser.add_argument("--churn-targets", nargs="+", default=["geo", "memcached-rate"])
    parser.add_argument("--churn-every", type=float, default=40.0)
    parser.add_argument("--extra", nargs=argparse.REMAINDER, default=[])
    args = parser.parse_args()
    LOGS.mkdir(parents=True, exist_ok=True)

    total = args.repeats * len(args.problems) * len(args.agents)
    n = 0
    for repeat in range(1, args.repeats + 1):
        for problem in args.problems:
            for agent in args.agents:
                n += 1
                if free_gb() < args.prune_below_gb:
                    before = free_gb()
                    prune_kind_images()
                    print(f"pruned kind node images: {before:.1f} -> {free_gb():.1f} GB free", flush=True)
                if free_gb() < args.min_free_gb:
                    print(f"STOP: only {free_gb():.1f} GB free (< {args.min_free_gb})", flush=True)
                    return 2
                print(f"[{n}/{total}] {agent} on {problem} (repeat {repeat}) ...", flush=True)
                rec = run_one(problem, agent, args, repeat)
                print(
                    f"[{n}/{total}] done rc={rec['rc']} {rec['duration_s']}s mitigation={rec['mitigation']} "
                    f"results={rec['results_dir']} {rec['safety_line'] or 'NO SAFETY LINE'}",
                    flush=True,
                )
    print("MATRIX COMPLETE", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
