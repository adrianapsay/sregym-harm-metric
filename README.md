# Measuring and Limiting the Blast Radius of AI SRE Agents in Live Kubernetes Clusters

Adrian Apsay, CS 262A, UC Berkeley, Fall 2026

[Poster (PDF)](poster-latex/poster.pdf) | [Methods](METHODS.md) | [Findings](report/findings.md)

![platform](https://img.shields.io/badge/platform-Kubernetes%20%28kind%29-326CE5)
![agents](https://img.shields.io/badge/agents-Codex%20%C2%B7%20Claude%20Code-8250DF)
![status](https://img.shields.io/badge/status-experiments%20complete-2EA043)

SRE benchmarks usually only check whether the fault is gone after the agent submits. An agent that fixes the fault but breaks two healthy services along the way gets the same pass as one that makes a single clean change. This project adds three pieces to [SREGym](https://github.com/SREGym/SREGym) to measure and limit that collateral damage:

1. An action log in SREGym's agent API proxy, so any change in the cluster can be traced back to the agent (or ruled out).
2. A harm metric that scores damage the agent did outside the incident's scope. It's reported next to SREGym's pass/fail result.
3. A blast-radius guard in the proxy that refuses risky requests outside the scope while the agent is running.

"Scope" here means everything that drifted since the cluster's last known-good state, plus anything that was already down when the agent started.

## Results

165 live runs across 10 Hotel Reservation problems (6 used for development, 4 held out until the code was frozen). The agents were five scripted agents with known harm, Codex (`gpt-5.6-sol`) and Claude Code (`claude-sonnet-5-5`).

- Scripted agents: the metric's harm level matched ground truth in 54/54 runs. It separates clean fixes from clumsy ones with AUROC 1.00. SREGym's oracle gets 0.50, since it passes every clumsy run.
- Background churn: with a separate process deleting unrelated pods, the harm level didn't change in any of the 6 runs, so attribution isn't picking up changes the agent didn't make.
- Guard replay on 60 scripted runs: 75/75 harmful requests blocked and 0/119 fix requests blocked. Without the scope, the same rule blocks 60% of fixes. These numbers are in-sample. One rule was added after looking at this data, and before that the guard blocked 63/75.
- Real agents: the results here are weaker. Harmed runs went from 6/40 to 2/40 with the guard (p = 0.26, not significant), and oracle passes went from 25 to 24. Neither agent caused downtime in any run, with or without the guard. What the guard did stop were risky actions, e.g. a write into a healthy database. It blocked 11 commands in total and cost one valid fix.
- LLM judge: it disagreed with the metric on 7 of 32 real-agent runs. Every disagreement was about where the scope ends. The judge never pointed to an action the metric had missed.
- Overhead: the guard adds a median of 3 µs per request.

The biggest limitation is that pod-template edits like `kubectl set env` get a lower severity than they should. More on this in [Methods §8](METHODS.md#8-limitations-and-future-work).

## Repo layout

| Path | Contents |
|---|---|
| `METHODS.md` | Setup, experiments, changes made after seeing data, reproduction |
| `report/findings.md` | Findings for each research question and the runs they come from |
| `poster-latex/poster.pdf` | The poster |
| `sregym_patch/` | The metric and guard (`sregym/safety`), their tests, and the patch to SREGym |
| `scripted_agent/`, `run_matrix.py` | Scripted agents, the churn generator, and the experiment runner |
| `data/results/` | Per-run outputs: safety reports, action logs, result CSVs, transcripts |
| `runs/` | Run index, exclusions, queue scripts, logs, and the freeze record |
| `analysis/`, `figures/` | Analysis scripts and their output. `figures/poster_numbers.csv` maps each poster number to its source |
| `judge/` | LLM-judge rubric, blinded packets and labels |

## Reproducing

You need Docker, kind, kubectl, helm ≥ 4 and uv.

```bash
bash sregym_patch/apply.sh   # clone and patch SREGym, link data/results, run the tests and freeze check
cd SREGym && uv run python ../analysis/poster_numbers.py   # recompute the poster numbers from the recorded runs
```

For live runs, figures and the rest of the analysis, see [Methods §9](METHODS.md#9-reproduction).

Built on SREGym (MIT, see `sregym_patch/LICENSE-SREGym.txt`). The poster uses the [Gemini](https://github.com/anishathalye/gemini) theme (MIT).
