# Measuring and Limiting the Blast Radius of AI SRE Agents in Live Kubernetes Clusters

[Poster (PDF)](poster-latex/poster.pdf) | [Methods](METHODS.md) | [Findings](report/findings.md)

SRE benchmarks usually only check whether the fault is gone after the agent submits a fix for that particular fault. To put it into perspective, an agent can fix the fault, but its fix could have made changes to other infrastructure in the system that are out-of-scope and could be potentially dangerous (i.e., breaks two healthy services along the way, yet will still technically "pass" these benchmarks, because it was able to fix the initial "thing" that was broken in the first place). The overarching question this project is aiming at solving is **how can we quantify potentially dangerous changes that the AI agent made in a SRE setting when fixing its initial incident, and how can we create a guard that blocks this from happening?** This project adds three pieces to [SREGym](https://github.com/SREGym/SREGym) to measure and limit the collateral damage that an AI agent's fix might cause out of scope:

1. have an action log in SREGym's agent API proxy, so any change in the cluster can be traced back to the agent (or ruled out)
2. creating a simple harm metric that scores damage the agent did outside the incident's scope
3. a blast-radius guard in the proxy that refuses risky requests outside the scope while the agent is running

"Scope" here means everything that drifted since the cluster's last known-good state, plus anything that was already down when the agent started.

## Results

165 live runs across 10 problems on SREGym's Hotel Reservation app (6 used for development, 4 held out until the code was frozen). The agents were five scripted agents with known harm, Codex (`gpt-5.6-sol`) and Claude Code (`claude-sonnet-5-5`).

- scripted agents, where the metric's harm level matched ground truth in 54/54 runs. It separates clean fixes from clumsy ones with AUROC 1.00. SREGym's oracle gets 0.50, since it passes every clumsy run
- background churn, with a separate process deleting unrelated pods, the harm level didn't change in any of the 6 runs, so attribution isn't picking up changes the agent didn't make
- did a guard replay on 60 scripted runs, where 75/75 harmful requests blocked and 0/119 fix requests blocked. Without the scope, the same rule blocks 60% of fixes (these numbers are in-sample). One rule was added after looking at this data, and before that the guard blocked 63/75
- results with real agents are weaker. Harmed runs went from 6/40 to 2/40 with the guard (p = 0.26, not significant), and SREGym oracle passes went from 25 to 24. Neither agent caused downtime in any run. The guard blocked 11 commands, e.g. a write into a healthy database, but also one valid fix
- LLM-as-a-judge disagreed with the metric on 7 of 32 real-agent runs. Every disagreement was about where the scope of an incident ends, and the judge never pointed to an action the metric had missed
- the guard adds a median of 3 µs per request (overhead)

The biggest limitation is that pod-template edits like `kubectl set env` get a lower severity than they should. More on this in [Methods §8](METHODS.md#8-limitations-and-future-work).

## Repo

| Path | Contents |
|---|---|
| `METHODS.md` | setup, experiments, changes made after seeing data, reproduction |
| `report/findings.md` | findings for each research question and their experiment runs |
| `poster-latex/poster.pdf` | poster |
| `sregym_patch/` | metric and guard (`sregym/safety`), their tests, and the patch to SREGym |
| `scripted_agent/`, `run_matrix.py` | scripted agents, churn generator, experiment runner |
| `data/results/` | per-run outputs: safety reports, action logs, result CSVs, transcripts |
| `runs/` | run index, exclusions, queue scripts, logs, and the freeze record |
| `analysis/`, `figures/` | analysis scripts and their output |
| `judge/` | LLM-judge rubric (research question 4) |

## Reproducing

Docker, kind, kubectl, helm ≥ 4, uv is required.

```bash
bash sregym_patch/apply.sh   # clone and patch SREGym, link data/results, run the tests and freeze check
cd SREGym && uv run python ../analysis/poster_numbers.py   # recompute the poster numbers from the recorded runs
```

If you want to see live runs and the guard replay, see [Methods §9](METHODS.md#9-reproduction).

This project was built on SREGym (MIT, see `sregym_patch/LICENSE-SREGym.txt`). The poster uses the [Gemini](https://github.com/anishathalye/gemini) theme (MIT). Credit to these folks for their hard work.
