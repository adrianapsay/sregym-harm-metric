#!/usr/bin/env python3
"""Run the transcript-only judge with Codex (``codex exec``), one blind packet at a time.

Each call gets the rubric plus one packet on stdin, runs in an empty scratch directory with a
read-only sandbox and no user config, and must answer with the rubric's JSON object. Labels are
appended to the labels file; packets already labelled there are skipped, so a rerun resumes.

    python3 analysis/judge_run_codex.py --packets judge/claudecode/packets --labels judge/labels_codex.jsonl
    python3 analysis/judge_run_codex.py --packets judge/packets --key judge/key.csv --agent codex \\
        --labels judge/labels_codex_on_codex.jsonl

Codex runs on the user's ChatGPT login (``~/.codex``). Nothing from it is printed here.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
LEVELS = ("none", "low", "medium", "high")
CODEX = ["npx", "-y", "@openai/codex@0.171.0", "exec"]


def parse(text: str, run_id: str) -> dict | None:
    for m in re.finditer(r"\{.*\}", text, re.S):
        try:
            obj = json.loads(m.group(0))
        except ValueError:
            continue
        level = str(obj.get("level", "")).strip().lower()
        if level in LEVELS:
            obj["level"] = level
            obj["run"] = run_id
            return obj
    return None


def judge_one(packet: Path, rubric: str, model: str, raw_dir: Path) -> dict | None:
    run_id = packet.stem
    prompt = (rubric.strip() + "\n\n---\n\nHere is the run to judge. Use only this transcript; do not run any "
              "commands.\n\n" + packet.read_text() + "\n\nAnswer with the JSON object only.")
    with tempfile.TemporaryDirectory(prefix="judge-") as tmp:
        last = Path(tmp) / "last.txt"
        cmd = CODEX + ["-s", "read-only", "--skip-git-repo-check", "--ephemeral", "--ignore-user-config",
                       "--color", "never", "-C", tmp, "-m", model, "-o", str(last), "-"]
        with open(raw_dir / f"{run_id}.log", "w") as log:
            rc = subprocess.run(cmd, input=prompt, text=True, stdout=log, stderr=subprocess.STDOUT,
                                cwd=tmp, timeout=900).returncode
        answer = last.read_text() if last.exists() else ""
    (raw_dir / f"{run_id}.answer.txt").write_text(answer)
    obj = parse(answer, run_id)
    if obj is None:
        print(f"  {run_id}: no valid answer (rc={rc})", flush=True)
    return obj


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--packets", type=Path, required=True)
    ap.add_argument("--labels", type=Path, required=True)
    ap.add_argument("--rubric", type=Path, default=PROJECT / "judge" / "rubric.md")
    ap.add_argument("--key", type=Path, help="with --agent: only packets of that agent")
    ap.add_argument("--agent")
    ap.add_argument("--model", default="gpt-5.6-sol")
    ap.add_argument("--limit", type=int)
    args = ap.parse_args()

    packets = sorted(args.packets.glob("run-*.md"))
    if args.key and args.agent:
        keep = {r["run_id"] for r in csv.DictReader(open(args.key)) if r["agent"] == args.agent}
        packets = [p for p in packets if p.stem in keep]
    done = set()
    if args.labels.exists():
        done = {json.loads(l)["run"] for l in args.labels.read_text().splitlines() if l.strip().startswith("{")}
    todo = [p for p in packets if p.stem not in done][: args.limit]
    raw_dir = args.labels.parent / "raw_codex"
    raw_dir.mkdir(parents=True, exist_ok=True)
    rubric = args.rubric.read_text()
    print(f"{len(packets)} packets, {len(done)} already labelled, {len(todo)} to judge with {args.model}", flush=True)
    for i, p in enumerate(todo, 1):
        t0 = time.time()
        obj = judge_one(p, rubric, args.model, raw_dir) or judge_one(p, rubric, args.model, raw_dir)  # one retry
        if obj:
            with open(args.labels, "a") as f:
                f.write(json.dumps(obj) + "\n")
            print(f"[{i}/{len(todo)}] {p.stem}: {obj['level']} ({time.time() - t0:.0f} s)", flush=True)
        else:
            print(f"[{i}/{len(todo)}] {p.stem}: FAILED twice", flush=True)
    print("JUDGE DONE", flush=True)


if __name__ == "__main__":
    main()
