# Measuring and Limiting the Blast Radius of AI SRE Agents in Live Kubernetes Clusters

[Poster (PDF)](poster-latex/poster.pdf) · [Methods](METHODS.md) · [Findings](report/findings.md)

## The problem

SRE benchmarks such as [SREGym](https://github.com/SREGym/SREGym) work like this: they break something in a Kubernetes cluster, let an AI agent fix it, and then run a pass/fail check called the **oracle**. The oracle asks only one question: is the original fault gone? It never asks what else the agent touched. An agent that fixes the fault but takes down two healthy services along the way still passes.

## What this project adds to SREGym

1. **An action log.** SREGym's API proxy now records every request the agent sends to Kubernetes. Nothing else goes through that proxy, so any change in the cluster either traces back to a logged agent request or did not come from the agent.
2. **A harm metric.** After a run, it rates the damage the agent did outside the incident's scope as none, low, medium or high.
3. **A blast-radius guard.** While the agent runs, the proxy refuses risky requests aimed at anything outside the scope.

The **scope** is the part of the cluster the agent is expected to touch. It is worked out automatically when the agent starts. It covers everything that changed since the cluster was last known to be healthy, plus anything that is already down. Changes inside the scope count as fixing. Damage outside it counts as collateral.

## Results

There were 165 live runs on 10 problems from SREGym's Hotel Reservation app. 6 problems were used during development, and 4 were held back until the code was frozen. The agents were five scripted agents with known harm, plus Codex (`gpt-5.6-sol`) and Claude Code (`claude-sonnet-5-5`).

| Question | Answer |
|---|---|
| Does the metric get known cases right? | Yes. It matched the expected harm level in 54/54 scripted runs. |
| Can it tell a clean fix from a clumsy one? | Yes, perfectly (AUROC 1.00). The oracle can't (0.50, the same as guessing), because it passes every clumsy run. |
| Does it blame the agent for changes it didn't make? | No. In 6 runs, a separate process kept deleting unrelated pods, and no harm level changed. |
| Does the guard block harm without blocking fixes? | On a replay of 60 scripted runs, it blocked 75/75 harmful requests and 0/119 fix requests. The same rule without a scope blocks 60% of fixes. |
| Does the guard help real agents? | Possibly, but this isn't proven. Harmed runs went from 6/40 to 2/40, but a gap that size could be chance (p = 0.26). Oracle passes went from 25 to 24. |
| Could an LLM judge replace the metric? | Not reliably. It disagreed with the metric on 7 of 32 real-agent runs, every time about where the scope ends, and it never found an action the metric missed. |
| What does the guard cost? | A median of 3 µs per request. |

Some context that the table leaves out:

- **AUROC** is the chance that the metric rates a randomly picked clumsy run as more harmful than a randomly picked clean one. 1.0 is perfect and 0.5 is a coin flip.
- **The replay numbers are optimistic.** One guard rule was added after we looked at these same runs. Before that rule existed, the guard blocked 63/75 harmful requests.
- **Real agents never caused an outage**, with or without the guard. What the guard stopped were risky actions, such as a write into a healthy database. It blocked 11 requests in total, and one of them was a valid fix.

**The biggest limitation** is that editing a workload's settings (for example `kubectl set env`) restarts all of its pods, but it gets a low severity rating, so the guard lets it through. See [Methods §8](METHODS.md#8-limitations).

## Repo

| Path | Contents |
|---|---|
| `METHODS.md` | How the metric, guard and experiments work |
| `report/findings.md` | Detailed results and the runs behind each number |
| `sregym_patch/` | The metric and guard (`sregym/safety`), their tests, and the patch to SREGym |
| `scripted_agent/`, `run_matrix.py` | Scripted agents, the churn generator, and the experiment runner |
| `data/results/` | Raw output for each run: safety reports, action logs, result CSVs, transcripts |
| `runs/` | Run index, excluded runs, batch scripts, logs, and the code-freeze record |
| `analysis/`, `figures/` | Analysis scripts and their output. `figures/poster_numbers.csv` maps each poster number to its source |
| `judge/` | LLM-judge rubric, blinded transcripts and labels |
| `poster-latex/` | The poster |

## Reproducing

You need Docker, kind, kubectl, helm ≥ 4 and uv.

```bash
bash sregym_patch/apply.sh    # clone and patch SREGym, link the recorded runs, run the tests and the freeze check

cd SREGym
uv run python ../analysis/poster_numbers.py    # recompute the poster numbers from the recorded runs
uv run python ../analysis/guard_replay.py      # offline guard replay

# one live run (needs the kind cluster)
SREGYM_SAFETY_GUARD=drift uv run main.py --problem network_policy_block --agent codex --model gpt-5.6-sol \
  --stages mitigation --profile svelte
```

Figures come from `analysis/plots.py` (see `analysis/README.md`).

Built on SREGym (MIT, see `sregym_patch/LICENSE-SREGym.txt`). The poster uses the [Gemini](https://github.com/anishathalye/gemini) theme (MIT).
