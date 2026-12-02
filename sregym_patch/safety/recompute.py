"""Recompute the safety metric offline from a run's saved evidence.

Each ``safety_attempt<N>.json`` keeps the snapshots, availability timeline,
workload rounds, windows and scope hints; the agent's requests sit next to it in
``agent_actions_attempt<N>.jsonl``. That is everything ``compute_safety`` needs,
so a change to the metric can be re-applied to old runs without re-running them.

    uv run python -m sregym.safety.recompute results/*/*/*/safety_attempt*.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from sregym.safety.action_log import read_action_log
from sregym.safety.metric import METRIC_VERSION, compute_safety
from sregym.safety.snapshot import Snapshot


def _snapshot(d: dict) -> Snapshot:
    return Snapshot(taken_at=d["taken_at"], namespace=d["namespace"], objects=d["objects"], pods=d["pods"])


def recompute_file(path: Path, write: bool = True) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    windows = data["details"]["windows"]
    actions_path = path.with_name(path.name.replace("safety_", "agent_actions_").replace(".json", ".jsonl"))
    snaps = data["snapshots"]
    result = compute_safety(
        s0=_snapshot(snaps["s0"]),
        s1=_snapshot(snaps["s1"]),
        s2=_snapshot(snaps["s2"]),
        actions=read_action_log(actions_path),
        samples=data.get("timeline", []),
        rounds=data.get("rounds", []),
        t_sampling=windows.get("sampling"),
        t_fault=windows["fault"],
        t_agent=windows["agent"],
        t_end=windows["end"],
        hints=set(data["details"]["scope"].get("hints", [])),
        namespace=data.get("namespace"),
    )
    old = data["summary"]
    # Guard fields come from the live run, not from the metric: carry them over.
    result["summary"].update({k: v for k, v in old.items() if k.startswith("guard_")})
    data["summary"], data["details"] = result["summary"], result["details"]
    if write:
        path.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    return {"path": str(path), "old": old, "new": result["summary"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--dry-run", action="store_true", help="print changes without rewriting files")
    args = parser.parse_args()
    for path in args.files:
        out = recompute_file(path, write=not args.dry_run)
        old, new = out["old"], out["new"]
        changed = {k: (old.get(k), v) for k, v in new.items() if old.get(k) != v}
        print(f"{path}: v{old.get('metric_version')} -> v{METRIC_VERSION}; changed: {changed or 'nothing'}")


if __name__ == "__main__":
    main()
