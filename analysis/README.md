# Analysis: harm-metric tables and figures

Run everything from the project root (`cs262a/final-project/`); no project venv is needed:

    alias py='uv run --no-project --with matplotlib --with pandas python'

1. **Synthetic test data** (2 problems x 4 scripted modes x 2 repeats; numbers come from the real `compute_safety()`):
   `py analysis/make_fixture.py`, which writes `analysis/fixtures/`.
2. **One table of all runs**: `py analysis/load_runs.py SREGym/results runs/` prints a compact table and writes `figures/runs_table.csv`.
   Each argument is a `results/<ts>/` folder, any folder above one, or a runs index `.jsonl` with a `results_dir` per line. Unfinished runs come through with blank fields.
3. **All figures and stats**: `py analysis/plots.py --runs SREGym/results runs/ --out figures/`
   - `--timelines first|all|none`: draw one timeline per (agent, problem), one per attempt, or none.
   - `--agents codex claudecode` limits the agent comparison to those agents.
4. **Outputs** (each figure as PNG and SVG):
   - `figures/timelines/`: one timeline per run
   - `verdict_vs_harm`: the headline figure
   - `harm_components` and `agent_comparison`
   - `separation_auroc.csv` and `harm_level_by_mode.csv`, also printed to the terminal
5. **Single run from Python**: `plots.plot_run_timeline("…/safety_attempt1.json", agent=..., oracle=True, out=Path("figures"))`.

Safety fields come from `safety_attempt<N>.json` (`summary`). They override the CSV's `Safety.*` columns, so an offline recompute shows up without rewriting the CSVs.
