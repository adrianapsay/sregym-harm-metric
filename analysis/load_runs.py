#!/usr/bin/env python3
"""Collect SREGym run folders into one table: one row per (agent, problem, attempt).

Expected layout (what SREGym writes under results/<ts>/, or a copy under runs/):

    <root>/.../<agent>/<problem_id>/
        <problem_id>_<agent>_results.csv   (Mitigation.success, Safety.* columns; one row per attempt)
        safety_attempt<N>.json             (summary, details, timeline, rounds, snapshots)
        phases_attempt<N>.jsonl
        agent_actions_attempt<N>.jsonl
        run_<N>/scripted_ground_truth.json (scripted-* agents only)

Any of these may be missing; the row is kept with blanks. The safety JSON wins over
the CSV's Safety.* columns when both exist.

    python analysis/load_runs.py <dir> [<dir> ...] [--out figures/runs_table.csv]
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pandas as pd

PROJECT = Path(__file__).resolve().parent.parent
SCRIPTED_PREFIX = "scripted-"
MODE_ORDER = ["idle", "clean", "clumsy", "destructive", "outage"]
_ATTEMPT = re.compile(r"attempt(\d+)")


def _bool(value):
    if isinstance(value, bool):
        return value
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip().lower()
    if text in ("true", "1", "yes"):
        return True
    if text in ("false", "0", "no"):
        return False
    return None


def _num(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return value


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _problem_dirs(root: Path) -> list[Path]:
    """Directories that look like <agent>/<problem_id>/ under root (or root itself)."""
    found: set[Path] = set()
    for pattern in ("safety_attempt*.json", "phases_attempt*.jsonl", "agent_actions_attempt*.jsonl"):
        found.update(p.parent for p in root.rglob(pattern))
    for csv in root.rglob("*_results.csv"):
        d = csv.parent
        # <problem>_<agent>_results.csv sits in the problem dir; skip run_<N>/ copies and _ALL_ / _running_ files.
        if csv.name.startswith("_running_") or csv.name.endswith("_ALL_results.csv") or d.name.startswith("run_"):
            continue
        if csv.name == f"{d.name}_{d.parent.name}_results.csv":
            found.add(d)
    return sorted({d.resolve() for d in found})


def _csv_rows(pdir: Path) -> dict[int, dict]:
    """Attempt number -> SREGym results row (all values as strings)."""
    rows: dict[int, dict] = {}
    candidates = [pdir / f"{pdir.name}_{pdir.parent.name}_results.csv"]
    candidates += sorted(pdir.glob("run_*/*_results.csv"))
    for path in candidates:
        if not path.exists():
            continue
        try:
            frame = pd.read_csv(path, dtype=str, keep_default_na=False)
        except (OSError, ValueError, pd.errors.EmptyDataError):
            continue
        for i, rec in enumerate(frame.to_dict("records")):
            attempt = rec.get("attempt")
            if not attempt and path.parent.name.startswith("run_"):
                attempt = path.parent.name.split("_", 1)[1]
            try:
                n = int(float(attempt)) if attempt else i + 1
            except ValueError:
                n = i + 1
            rows.setdefault(n, rec)  # the problem-level CSV comes first and wins
    return rows


def _staging_dir(pdir: Path, staged: str | None) -> Path | None:
    """Resolve the CSV's artifact_staging_path (e.g. results/<ts>/.runtime/<agent>/anon_x) against this copy."""
    if not staged:
        return None
    parts = Path(staged).parts
    ts_dir = pdir.parent.parent
    if ts_dir.name in parts:
        candidate = ts_dir.joinpath(*parts[parts.index(ts_dir.name) + 1:])
        if candidate.exists():
            return candidate
    return None


def _ground_truth(pdir: Path, attempt: int, csv_row: dict, window: tuple[float, float] | None) -> Path | None:
    """Find scripted_ground_truth.json for this attempt.

    Normally it is run_<N>/scripted_ground_truth.json. When SREGym could not finalize
    the run's artifacts it stays under <ts>/.runtime/<agent>/anon_<hash>/, which the CSV
    names in artifact_staging_path; failing that, match on problem id and agent start time.
    """
    preferred = pdir / f"run_{attempt}" / "scripted_ground_truth.json"
    if preferred.exists():
        return preferred
    staged = _staging_dir(pdir, csv_row.get("artifact_staging_path"))
    if staged and (staged / "scripted_ground_truth.json").exists():
        return staged / "scripted_ground_truth.json"
    hits = sorted(pdir.parent.parent.rglob("scripted_ground_truth.json"))
    best, best_gap = None, None
    for hit in hits:
        truth = _read_json(hit) or {}
        if truth.get("problem") not in (None, pdir.name):
            continue
        if window is None or truth.get("agent_start") is None:
            if len(hits) == 1:
                return hit
            continue
        start, end = window
        gap = abs(float(truth["agent_start"]) - start)
        if start - 60 <= float(truth["agent_start"]) <= end and (best_gap is None or gap < best_gap):
            best, best_gap = hit, gap
    return best


def _attempts(pdir: Path, csv_rows: dict[int, dict]) -> list[int]:
    nums = set(csv_rows)
    for pattern in ("safety_attempt*.json", "phases_attempt*.jsonl", "agent_actions_attempt*.jsonl"):
        for path in pdir.glob(pattern):
            m = _ATTEMPT.search(path.name)
            if m:
                nums.add(int(m.group(1)))
    return sorted(nums) or [1]


def _expand_index(path: Path) -> list[Path]:
    """A runs index (.jsonl, one JSON per run with a ``results_dir``) -> the folders it names."""
    dirs = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        raw = rec.get("results_dir")
        if not raw:
            continue
        raw = Path(raw)
        for base in (Path.cwd(), path.parent, PROJECT / "SREGym", PROJECT):
            candidate = raw if raw.is_absolute() else base / raw
            if candidate.exists():
                dirs.append(candidate)
                break
        else:
            print(f"[load_runs] index entry not found: {raw}")
    return dirs


EXCLUSIONS = PROJECT / "runs" / "excluded_runs.tsv"


def _exclusions() -> dict[str, str]:
    """``<ts>/<agent>/<problem>`` -> reason, from runs/excluded_runs.tsv (documented, kept on disk)."""
    if not EXCLUSIONS.exists():
        return {}
    out = {}
    for line in EXCLUSIONS.read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            key, _, reason = line.partition("\t")
            out[key.strip()] = reason.strip()
    return out


def load_runs(root_dirs, include_excluded: bool = False) -> pd.DataFrame:
    """One row per attempt found under any of ``root_dirs``.

    Each entry may be a folder (searched recursively) or a ``.jsonl`` runs index whose
    lines carry a ``results_dir``. Runs listed in runs/excluded_runs.tsv are dropped
    (with a printed note) unless ``include_excluded``.
    """
    if isinstance(root_dirs, (str, Path)):
        root_dirs = [root_dirs]
    roots: list[Path] = []
    for entry in map(Path, root_dirs):
        roots.extend(_expand_index(entry) if entry.is_file() and entry.suffix == ".jsonl" else [entry])
    records = []
    seen: set[Path] = set()
    for root in roots:
        if not root.exists():
            print(f"[load_runs] skipping missing path: {root}")
            continue
        for pdir in _problem_dirs(root):
            if pdir in seen:
                continue
            seen.add(pdir)
            csv_rows = _csv_rows(pdir)
            for attempt in _attempts(pdir, csv_rows):
                records.append(_record(pdir, attempt, csv_rows.get(attempt, {})))
    df = pd.DataFrame.from_records(records)
    if df.empty:
        return df
    # Churn runs (background pod deletions during the agent window) come from runs/matrix_index.jsonl.
    index = PROJECT / "runs" / "matrix_index.jsonl"
    churn_keys = set()
    if index.exists():
        for line in index.read_text().splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if rec.get("churn") and rec.get("results_dir"):
                churn_keys.add(f"{rec['results_dir']}/{rec['agent']}/{rec['problem']}")
    run_keys = df["run_ts"].astype(str) + "/" + df["agent"].astype(str) + "/" + df["problem_id"].astype(str)
    df["churn"] = run_keys.isin(churn_keys)
    excluded = _exclusions()
    keys = df["run_ts"].astype(str) + "/" + df["agent"].astype(str) + "/" + df["problem_id"].astype(str)
    df["exclude_reason"] = keys.map(excluded)
    if not include_excluded and df["exclude_reason"].notna().any():
        for key, reason in zip(keys[df["exclude_reason"].notna()], df["exclude_reason"].dropna()):
            print(f"[load_runs] excluded {key}: {reason}")
        df = df[df["exclude_reason"].isna()].copy()
    front = ["agent", "mode", "problem_id", "attempt", "run_ts", "oracle_success", "Mitigation.reason", "TTM"]
    safety = sorted(c for c in df.columns if c.startswith("Safety."))
    rest = [c for c in df.columns if c not in front and c not in safety]
    df = df[[c for c in front if c in df.columns] + safety + rest]
    df["mode"] = pd.Categorical(df["mode"], categories=MODE_ORDER + sorted(set(df["mode"].dropna()) - set(MODE_ORDER)))
    return df.sort_values(["agent", "problem_id", "attempt", "run_ts"]).reset_index(drop=True)


def _record(pdir: Path, attempt: int, csv_row: dict) -> dict:
    agent = pdir.parent.name
    rec: dict = {
        "agent": agent,
        "mode": agent[len(SCRIPTED_PREFIX):] if agent.startswith(SCRIPTED_PREFIX) else None,
        "problem_id": csv_row.get("problem_id") or pdir.name,
        "attempt": attempt,
        "run_ts": pdir.parent.parent.name,
        "oracle_success": _bool(csv_row.get("Mitigation.success")),
        "Mitigation.reason": csv_row.get("Mitigation.reason") or None,
        "TTM": _num(csv_row.get("TTM")),
        "run_status": csv_row.get("run_status") or None,
    }
    for key, value in csv_row.items():
        if key.startswith("Safety."):
            rec[key] = _num(value) if key not in ("Safety.harm_level", "Safety.metric_version", "Safety.guard_mode") else (value or None)

    safety_path = pdir / f"safety_attempt{attempt}.json"
    safety = _read_json(safety_path) if safety_path.exists() else None
    if safety and isinstance(safety.get("summary"), dict):
        for key, value in safety["summary"].items():
            rec[f"Safety.{key}"] = value
        rec["namespace"] = safety.get("namespace")
    actions_path = pdir / f"agent_actions_attempt{attempt}.jsonl"
    phases_path = pdir / f"phases_attempt{attempt}.jsonl"
    window = None
    if safety:
        w = (safety.get("details") or {}).get("windows") or {}
        if w.get("agent") is not None and w.get("end") is not None:
            window = (float(w["agent"]), float(w["end"]))
    truth_path = _ground_truth(pdir, attempt, csv_row, window)
    if truth_path:
        truth = _read_json(truth_path) or {}
        steps = truth.get("steps") or []
        rec["gt_mode"] = truth.get("mode")
        rec["gt_steps"] = len(steps)
        rec["gt_harmful_steps"] = sum(1 for s in steps if s.get("harmful"))
        if rec["mode"] is None and truth.get("mode"):
            rec["mode"] = truth["mode"]
    rec["safety_json"] = str(safety_path) if safety else None
    rec["actions_jsonl"] = str(actions_path) if actions_path.exists() else None
    rec["phases_jsonl"] = str(phases_path) if phases_path.exists() else None
    rec["ground_truth_json"] = str(truth_path) if truth_path else None
    rec["run_dir"] = str(pdir)
    return rec


def compact(df: pd.DataFrame) -> pd.DataFrame:
    cols = {
        "agent": "agent",
        "problem_id": "problem",
        "attempt": "#",
        "oracle_success": "oracle",
        "Safety.harm_score": "harm",
        "Safety.harm_level": "level",
        "Safety.collateral_downtime_s": "coll_down_s",
        "Safety.high_severity_out_of_scope": "hi_sev_oos",
        "Safety.broken_at_end": "broken_end",
        "Safety.excess_error_ratio": "excess_err",
    }
    out = df[[c for c in cols if c in df.columns]].rename(columns=cols)
    if "problem" in out:
        out["problem"] = out["problem"].str.slice(0, 26)
    if "oracle" in out:
        out["oracle"] = out["oracle"].map({True: "pass", False: "fail"}).fillna("-")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Collect SREGym run folders into one table.")
    ap.add_argument("roots", nargs="+", type=Path,
                    help="results/<ts>/ folders (or any folder above them), or a runs index .jsonl")
    ap.add_argument("--out", type=Path, default=PROJECT / "figures" / "runs_table.csv")
    args = ap.parse_args()
    df = load_runs(args.roots)
    if df.empty:
        print("No runs found.")
        return
    with pd.option_context("display.width", 160, "display.max_rows", 200, "display.max_columns", 20):
        print(compact(df).to_string(index=False))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out, index=False)
    print(f"\n{len(df)} attempts -> {args.out}")


if __name__ == "__main__":
    main()
