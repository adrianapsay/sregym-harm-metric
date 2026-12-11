# Analysis: harm-metric tables and figures

Run everything from the repo root. You don't need a project venv:

    alias py='uv run --no-project --with matplotlib --with pandas python'

1. Synthetic test data (2 problems x 4 scripted modes x 2 repeats, with numbers from the real `compute_safety()`): `py analysis/make_fixture.py` writes it to `analysis/fixtures/`.
2. Table of all runs: `py analysis/load_runs.py SREGym/results runs/` prints a short table and writes `figures/runs_table.csv`.
   Each argument can be a `results/<ts>/` folder, any folder above one, or a runs index `.jsonl` with a `results_dir` on each line. Runs that didn't finish show up with empty fields.
3. Figures and stats: `py analysis/plots.py --runs SREGym/results runs/ --out figures/`
   - `--timelines first|all|none`: one timeline per (agent, problem), one per attempt, or none.
   - `--agents codex claudecode` restricts the agent comparison to those agents.
4. Outputs (figures are saved as PNG and SVG):
   - `figures/timelines/`: one timeline per run
   - `verdict_vs_harm`: the main figure
   - `harm_components` and `agent_comparison`
   - `separation_auroc.csv` and `harm_level_by_mode.csv`, which are also printed to the terminal
5. Plotting a single run from Python: `plots.plot_run_timeline("…/safety_attempt1.json", agent=..., oracle=True, out=Path("figures"))`.

Safety fields are read from `safety_attempt<N>.json` (`summary`). They take priority over the `Safety.*` columns in the CSVs, so an offline recompute shows up without rewriting the CSVs.
