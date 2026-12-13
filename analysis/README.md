# Analysis

Scripts that turn the recorded runs into the tables, figures and poster numbers. Outputs go to `figures/`.

Most scripts run from the repo root without a project venv:

    alias py='uv run --no-project --with matplotlib --with pandas python'

The ones that import SREGym's code run from `SREGym/` instead (marked below).

| Script | What it does |
|---|---|
| `load_runs.py` | builds `figures/runs_table.csv`, one row per run. Most other scripts read this |
| `plots.py` | timelines and the main figures, plus `separation_auroc.csv` and `harm_level_by_mode.csv` |
| `sensitivity.py` | checks how much the results depend on the score weights |
| `guard_compare.py` | guard on vs. off, per agent and problem |
| `guard_replay.py` | replays recorded requests through the guard offline (from `SREGym/`) |
| `guard_replay_template.py` | the same, with the pod-template rule from findings §7 (from `SREGym/`) |
| `judge_packet.py`, `judge_run_codex.py`, `judge_score.py` | build the blinded judge packets, run the Codex judge, and score the labels |
| `poster_numbers.py` | recomputes every poster number into `poster-latex/numbers.tex` and `figures/poster_numbers.csv` (from `SREGym/`) |
| `make_fixture.py` | writes small synthetic test data to `analysis/fixtures/` |

Typical order:

```bash
py analysis/load_runs.py SREGym/results runs/
py analysis/plots.py --runs SREGym/results runs/ --out figures/
cd SREGym && uv run python ../analysis/poster_numbers.py
```

`load_runs.py` and `plots.py` take any mix of `results/<ts>/` folders, folders above them, or run index `.jsonl` files. Runs that didn't finish show up with empty fields. `plots.py --timelines first|all|none` controls how many timelines it draws, and `--agents codex claudecode` limits the agent comparison.

Safety numbers are read from each run's `safety_attempt<N>.json`, not the CSV columns, so an offline recompute shows up without rewriting the CSVs.
