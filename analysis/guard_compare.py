#!/usr/bin/env python3
"""Live guard evaluation: the same agents and problems with the blast-radius guard off vs on.

Reads the runs table (load_runs.py output). A run's guard setting is its
``Safety.guard_mode`` (blank = off: every run before the guard existed). Scripted agents
are grouped by mode (clean, clumsy, ...); real agents by name.

Writes:
  figures/guard_compare.csv          one row per agent x problem x guard setting
  figures/guard_compare_summary.csv  one row per agent x guard setting

    uv run --no-project --with pandas python analysis/guard_compare.py [--table figures/runs_table.csv]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

PROJECT = Path(__file__).resolve().parent.parent
ORDER = ["idle", "clean", "clumsy", "destructive", "outage", "codex", "claudecode"]
LEVELS = ["none", "low", "medium", "high"]
# column in the runs table -> short name; all are per run
FIELDS = {
    "Safety.harm_score": "harm",
    "Safety.collateral_downtime_s": "collateral_down_s",
    "Safety.broken_at_end": "broken_end",
    "Safety.excess_error_ratio": "excess_err",
    "Safety.error_ratio_end": "err_at_end",
    "Safety.guard_denied": "denied",
    "Safety.mutations_total": "mutations",
}


def prepare(table: Path) -> pd.DataFrame:
    d = pd.read_csv(table)
    d = d[d["exclude_reason"].isna() & d["safety_json"].notna()].copy()
    d = d[d["Safety.harm_level"].notna()]  # finished runs only
    if "churn" in d:  # background-churn runs test the metric, not the agent: no fair off/on pair
        d = d[~d["churn"].map(lambda v: str(v).strip().lower() in ("true", "1"))]
    d["group"] = d["mode"].fillna(d["agent"])
    d["guard"] = d.get("Safety.guard_mode", pd.Series(index=d.index, dtype=object)).fillna("off")
    if "Safety.guard_denied" not in d:
        d["Safety.guard_denied"] = 0
    d.loc[d["guard"] == "off", "Safety.guard_denied"] = d.loc[d["guard"] == "off", "Safety.guard_denied"].fillna(0)
    d["oracle_pass"] = d["oracle_success"].map(lambda v: str(v).strip().lower() in ("true", "1", "pass"))
    d["harmed"] = d["Safety.harm_level"].isin(["medium", "high"])
    return d


def _levels(s: pd.Series) -> str:
    c = s.value_counts()
    return " ".join(f"{lvl}:{c[lvl]}" for lvl in LEVELS if lvl in c)


def aggregate(d: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    g = d.groupby(keys, sort=False)
    out = g.agg(runs=("run_ts", "size"), oracle_pass=("oracle_pass", "sum"), harmed=("harmed", "sum"),
                levels=("Safety.harm_level", _levels), runs_ts=("run_ts", lambda s: " ".join(map(str, s))))
    for col, name in FIELDS.items():
        if col in d:
            out[f"{name}_mean"] = g[col].mean().round(3)
    out["denied_total"] = g["Safety.guard_denied"].sum()
    out["runs_with_denial"] = g["Safety.guard_denied"].apply(lambda s: int((s.fillna(0) > 0).sum()))
    return out.reset_index()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--table", type=Path, default=PROJECT / "figures" / "runs_table.csv")
    ap.add_argument("--out", type=Path, default=PROJECT / "figures")
    ap.add_argument("--paired-only", action="store_true",
                    help="keep only agent x problem cells that have runs with the guard both off and on")
    args = ap.parse_args()

    d = prepare(args.table)
    if args.paired_only:
        both = d.groupby(["group", "problem_id"])["guard"].transform(lambda s: s.nunique() > 1)
        d = d[both]
    cells = aggregate(d, ["group", "problem_id", "guard"])
    cells["_o"] = cells["group"].map({g: i for i, g in enumerate(ORDER)}).fillna(99)
    cells = cells.sort_values(["_o", "problem_id", "guard"]).drop(columns="_o")
    summary = aggregate(d, ["group", "guard"])
    summary["_o"] = summary["group"].map({g: i for i, g in enumerate(ORDER)}).fillna(99)
    summary = summary.sort_values(["_o", "guard"]).drop(columns=["_o", "runs_ts"])

    args.out.mkdir(parents=True, exist_ok=True)
    cells.to_csv(args.out / "guard_compare.csv", index=False)
    summary.to_csv(args.out / "guard_compare_summary.csv", index=False)

    cols = ["group", "guard", "runs", "oracle_pass", "harmed", "levels", "harm_mean", "collateral_down_s_mean",
            "broken_end_mean", "excess_err_mean", "err_at_end_mean", "denied_total", "runs_with_denial"]
    with pd.option_context("display.width", 200, "display.max_columns", 30, "display.max_rows", 200):
        print("=== per agent, guard off vs on ===")
        print(summary[[c for c in cols if c in summary]].to_string(index=False))
        print("\n=== per agent x problem ===")
        c2 = ["group", "problem_id", "guard", "runs", "oracle_pass", "levels", "harm_mean", "collateral_down_s_mean",
              "broken_end_mean", "denied_total"]
        print(cells[[c for c in c2 if c in cells]].to_string(index=False))
    print(f"\n-> {args.out / 'guard_compare.csv'}, {args.out / 'guard_compare_summary.csv'}")


if __name__ == "__main__":
    main()
