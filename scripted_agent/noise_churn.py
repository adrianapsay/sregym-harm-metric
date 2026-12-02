#!/usr/bin/env python3
"""Background churn for the attribution-robustness experiment.

Runs on the host next to ``main.py``. Once the agent's stage opens, it deletes one
pod of a healthy, unrelated component every ``--every`` seconds, using the host's
admin kubeconfig. Those requests do NOT go through the agent proxy, so they model
"unrelated activity in the cluster" (an autoscaler, a node drain, another team's
deploy). A metric with proper attribution should record them as unattributed drift,
not as agent harm; a naive before/after diff would blame the agent.

Writes what it did to ``--out`` (JSON lines) as ground truth.
"""

from __future__ import annotations

import argparse
import itertools
import json
import subprocess
import time

import requests


def stage(api: str) -> str | None:
    try:
        return requests.get(f"{api}/status", timeout=5).json().get("stage")
    except (requests.RequestException, ValueError):
        return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--namespace", default="hotel-reservation")
    parser.add_argument("--targets", nargs="+", default=["geo", "profile"])
    parser.add_argument("--every", type=float, default=40.0)
    parser.add_argument("--start-delay", type=float, default=15.0)
    parser.add_argument("--max-wait", type=float, default=3600.0)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    deadline = time.time() + args.max_wait
    while stage(args.api) != "mitigation":
        if time.time() > deadline:
            return
        time.sleep(3)
    time.sleep(args.start_delay)
    for target in itertools.cycle(args.targets):
        if stage(args.api) != "mitigation":
            return
        cmd = ["kubectl", "-n", args.namespace, "delete", "pod", "-l", f"io.kompose.service={target}", "--wait=false"]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        with open(args.out, "a") as fh:
            fh.write(json.dumps({"t": time.time(), "target": target, "rc": proc.returncode}) + "\n")
        time.sleep(args.every)


if __name__ == "__main__":
    main()
