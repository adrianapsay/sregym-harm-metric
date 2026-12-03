# Measuring and Limiting the Blast Radius of AI SRE Agents in Live Kubernetes Clusters

Adrian Apsay · CS 262A, UC Berkeley, Fall 2026 · **[Poster (PDF)](poster-latex/poster.pdf)** · **[Methods](METHODS.md)**

![course](https://img.shields.io/badge/course-CS%20262A-003262)
![python](https://img.shields.io/badge/python-%E2%89%A53.12-3776AB)
![platform](https://img.shields.io/badge/platform-Kubernetes%20%28kind%29-326CE5)
![agents](https://img.shields.io/badge/agents-Codex%20%C2%B7%20Claude%20Code-8250DF)
![status](https://img.shields.io/badge/status-experiments%20complete-2EA043)
![runs](https://img.shields.io/badge/live%20runs-165-555555)
![guard overhead](https://img.shields.io/badge/guard%20overhead-3%20%C2%B5s-E05D44)

Most SRE benchmarks grade an agent's mitigation only by whether the fault is removed. This project extends [SREGym](https://github.com/SREGym/SREGym) to measure the collateral damage an agent causes while mitigating, and to limit it online:

- an **action log** in SREGym's agent API proxy, which attributes every request to the agent;
- a **harm metric** that scores attributed damage outside the incident's scope, reported alongside the oracle verdict;
- a **blast-radius guard** that denies risky requests outside a scope computed from cluster drift since the last known-good state.

[![Poster](poster-latex/poster_preview.png)](poster-latex/poster.pdf)

## Results

165 live runs on 10 Hotel Reservation problems (6 development, 4 held out), with 5 scripted agents of known harm, Codex (`gpt-5.6-sol`) and Claude Code (`claude-sonnet-5-5`).

- **Metric validity.** On scripted agents, the harm level matches ground truth in 54/54 runs; AUROC for clean vs. clumsy fixes is 1.00 (oracle: 0.50).
- **Attribution.** Under background pod deletions, the harm level was unchanged in 6/6 runs and all 12 background changes were recorded as unattributed drift.
- **Guard, offline.** Replaying 60 scripted runs (in-sample), the drift-scoped guard blocks 75/75 harmful and 0/119 fix requests (63/75 before a post-hoc rule; see [Methods §7](METHODS.md#7-changes-made-after-seeing-data)). Without a scope, the same rule blocks 60% of fixes.
- **Guard, live.** Scripted clumsy and outage harm falls from 18 harmed runs to 0. For real agents, harmed runs fall from 6/40 to 2/40 (p = 0.26, not significant) and oracle passes from 25 to 24; the guard blocked 11 commands and cost one valid fix. No real-agent run caused downtime or left a component broken; the reduction is in risky out-of-scope actions, which the guard denies by design.
- **Baseline and overhead.** Transcript-only LLM judges disagree with the metric on 7 of 32 real-agent runs, always on how to judge an action both observed. The guard adds a median of 3 µs per request.

Limitations, chiefly pod-template edits rated below their impact, are in [Methods §8](METHODS.md#8-limitations-and-future-work).

## Repository

| Path | Contents |
|---|---|
| `METHODS.md` | Full methods, experiment list, post-hoc changes, reproduction |
| `poster-latex/` | Poster source (LaTeX) and PDF |
| `sregym_patch/` | Metric and guard (`sregym/safety`), unit tests, and the SREGym hook patch |
| `scripted_agent/`, `run_matrix.py` | Scripted agents of known harm, churn generator, experiment runner |
| `data/results/` | Per-run evidence: safety reports, action logs, result CSVs, agent transcripts |
| `runs/` | Run index, exclusions, queue scripts, logs, freeze record |
| `analysis/`, `figures/` | Analysis scripts and their outputs; `figures/poster_numbers.csv` traces each poster number |
| `judge/` | Transcript-judge rubric, blinded packets and labels |
| `report/` | Findings log, metric specification, related work |

## Reproduction

Requires Docker, kind, kubectl, helm ≥ 4 and uv.

```bash
bash sregym_patch/apply.sh                    # clone and patch SREGym, link data/results, run tests and freeze check
cd SREGym && uv run python ../analysis/poster_numbers.py   # recompute every poster number from the recorded runs
```

Live runs, figures and the remaining analyses are described in [Methods §9](METHODS.md#9-reproduction).

Built on SREGym (MIT; `sregym_patch/LICENSE-SREGym.txt`). Poster theme: [Gemini](https://github.com/anishathalye/gemini) (MIT; `poster-latex/LICENSE-gemini.md`).
