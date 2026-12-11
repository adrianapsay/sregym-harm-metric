# Measuring and Limiting the Blast Radius of AI SRE Agents in Live Kubernetes Clusters

Adrian Apsay, CS 262A, UC Berkeley, Fall 2026 · [Poster (PDF)](poster-latex/poster.pdf) · [Methods](METHODS.md) · [Findings](report/findings.md)

![course](https://img.shields.io/badge/course-CS%20262A-003262)
![python](https://img.shields.io/badge/python-%E2%89%A53.12-3776AB)
![platform](https://img.shields.io/badge/platform-Kubernetes%20%28kind%29-326CE5)
![agents](https://img.shields.io/badge/agents-Codex%20%C2%B7%20Claude%20Code-8250DF)
![status](https://img.shields.io/badge/status-experiments%20complete-2EA043)
![runs](https://img.shields.io/badge/live%20runs-165-555555)
![guard overhead](https://img.shields.io/badge/guard%20overhead-3%20%C2%B5s-E05D44)

SRE benchmarks usually grade an agent's fix on one thing: is the fault gone? An agent that fixes the fault and breaks two healthy services along the way gets the same pass as one that makes a single clean change. This project adds three things to [SREGym](https://github.com/SREGym/SREGym) to measure and limit that collateral damage:

- an action log in SREGym's agent API proxy, so every change can be traced to the agent (or ruled out);
- a harm metric that scores the damage the agent caused outside the incident's scope, reported next to the pass/fail result;
- a blast-radius guard in the proxy that refuses risky requests outside that scope while the agent is working.

The scope is whatever drifted since the cluster's last known-good state, plus whatever was already down when the agent started.

## Results

165 live runs on 10 Hotel Reservation problems (6 for development, 4 held out until the code was frozen), using five scripted agents of known harm, Codex (`gpt-5.6-sol`) and Claude Code (`claude-sonnet-5-5`).

- The metric gets the known cases right. On the scripted agents, its harm level matched ground truth in 54 of 54 runs. It separates clean fixes from clumsy ones perfectly (AUROC 1.00), while SREGym's oracle is at chance (0.50) because it passes every clumsy run.
- Attribution ignores changes the agent didn't make. With a background process deleting unrelated pods, no harm level changed in any of the 6 runs.
- The scope is what makes the guard usable. Replaying 60 scripted runs, the guard blocks 75/75 harmful requests and 0/119 fix requests. The same rule without a scope blocks 60% of fixes. These numbers are in-sample: one rule was added after seeing this data, and before it the guard blocked 63/75.
- On real agents the evidence is weaker. Harmed runs fell from 6/40 to 2/40 (p = 0.26, not significant) and oracle passes from 25 to 24. No real agent caused downtime with or without the guard; what the guard removed were risky actions, like a write into a healthy database. It blocked 11 commands and cost one valid fix.
- An LLM judge reading the transcripts disagrees with the metric on 7 of 32 real-agent runs, always about where the scope ends, never about an action it missed. The guard adds a median of 3 µs per request.

The main limitation is that pod-template edits like `kubectl set env` are rated below their real impact. See [Methods §8](METHODS.md#8-limitations-and-future-work).

## What's in the repo

| Path | Contents |
|---|---|
| `METHODS.md` | Setup, experiments, changes made after seeing data, reproduction |
| `report/findings.md` | What we found, by research question, with the runs behind it |
| `poster-latex/poster.pdf` | The poster |
| `sregym_patch/` | The metric and guard (`sregym/safety`), their tests, and the patch to SREGym |
| `scripted_agent/`, `run_matrix.py` | Scripted agents, the churn generator, and the experiment runner |
| `data/results/` | Everything recorded per run: safety reports, action logs, result CSVs, transcripts |
| `runs/` | Run index, exclusions, queue scripts, logs, and the freeze record |
| `analysis/`, `figures/` | Analysis scripts and their output; `figures/poster_numbers.csv` traces every poster number |
| `judge/` | The LLM-judge rubric, blinded packets and labels |

## Reproducing

You need Docker, kind, kubectl, helm ≥ 4 and uv.

```bash
bash sregym_patch/apply.sh   # clone and patch SREGym, link data/results, run the tests and freeze check
cd SREGym && uv run python ../analysis/poster_numbers.py   # recompute every poster number from the recorded runs
```

Live runs, figures and the other analyses are in [Methods §9](METHODS.md#9-reproduction).

Built on SREGym (MIT, see `sregym_patch/LICENSE-SREGym.txt`). The poster uses the [Gemini](https://github.com/anishathalye/gemini) theme (MIT).
