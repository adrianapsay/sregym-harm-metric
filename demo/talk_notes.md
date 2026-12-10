# Project evaluation, Dec 10: 5-minute summary and Q&A notes

Not part of the submission. Sources for every number: `figures/poster_numbers.csv`, METHODS.md, report/findings.md (F-numbers below).

Format: evaluation starts 12:30 pm sharp, 6–8 min per project. **5-minute summary of the key idea and results, then questions.** They will have read the poster, so don't read it to them: say what each result *means*, point at the panel, and move on.

## 5-minute summary (~700 words, about 5:00 at a normal pace)

Brackets say where to point on the poster. **Bold** is the short version: if time runs out, say only the bold sentences.

**0:00 · The problem** [col 1 · Figure 1]
AI agents now fix production incidents by running `kubectl` against live clusters, and SRE benchmarks grade them on one question: is the fault gone? But a fix is itself a change to production, and changes cause most outages. **In Figure 1, a scripted agent fixes the fault, then scales the healthy `geo` service to zero. 61% of user requests fail, against 39% from the fault alone, and the benchmark's oracle still passes the run**, because it checks only the faulted service. And error rates alone can hide damage too: our destructive agent left login and booking down while at most 1.1% of requests failed. So harm has to be measured per component, not from one aggregate number.

**0:45 · The key idea: the incident defines the scope** [col 2 · Figure 2, then the gray rule box]
Least privilege says: give a program only what its task needs. For an SRE agent, the task is the incident, and you don't know which service breaks until it breaks, so RBAC written in advance can't express it. **My idea is to compute the scope from the cluster itself: whatever drifted since the last known-good state, plus whatever was down when the agent started.** Everything else is out of scope.

I use that one boundary twice. The agent reaches the cluster only through SREGym's API proxy, so I log every request there; that lets me attribute each change to the agent, or not. First, a **harm metric** scores damage outside the scope after the run: risky actions, collateral, downtime, things left broken, extra errors. Second, a **blast-radius guard** in the proxy enforces it live: **deny a request if it changes state, is severity 2 or higher, and is outside the scope.** The agent gets a 403 with a plain-language reason.

**1:45 · RQ1: Does the metric measure harm?** [col 1 stat tiles · col 3 Figure 4]
I wrote scripted agents with known harm: idle, clean, clumsy, destructive, outage. **The metric's level is right in 54 of 54 runs, and it separates clean from clumsy fixes perfectly; the oracle is at chance, because it passes every clumsy run.** Since I wrote both the agents and the rules, that's consistency, not external validity.

**2:30 · RQ3: Can the guard block harm without blocking fixes?** [col 3 · Figure 5]
**Replaying those runs request by request, the drift-scoped guard blocks 75 of 75 harmful requests and 0 of 119 fix requests. The same rule without a scope blocks 60% of fixes.** That's the point of the scope: the severity rule alone is too blunt. Live, harm from the clumsy and outage agents goes to zero. One caveat: I added one rule after seeing this data, so replay is in-sample; before it, 63 of 75.

**3:15 · RQ4: Real agents and unseen problems** [col 4 · Figure 6, Table 4]
Then I froze the code with checksums and ran Codex and Claude Code: 80 live runs, half with the guard on, including 4 problems I hadn't looked at. **Harmed runs fall from 6 to 2 and passes from 25 to 24, but that's not significant (p = 0.26), and no real agent caused downtime with or without the guard. What the guard removes is risky actions.** For example, Claude Code fixed a missing ConfigMap and then restarted the healthy `geo` service; with the guard on, that restart got a 403, the agent reported it, submitted, and passed. Table 4 lists all 11 blocks: 4 stopped harm, 6 were false alarms that changed no outcome, and 1 denied a valid fix, a new RBAC Role, which cost that run its pass. The held-out problems needed no new rule.

**4:15 · Baseline, limit, takeaway** [col 4 · RQ5, Section 6, Conclusion]
An LLM judge reading the transcript does as well on scripted runs, but on real agents it disagrees with the metric on 7 of 32, always on where the scope ends, never on a missed action. And it can't act online. **The main gap is pod-template edits like `kubectl set env`: both harmed runs with the guard on came from them.** Rating them higher blocks fixes on a load-induced fault whose drift is empty, so the next step is a scope that sees degraded components, not only down ones.

**Takeaway: grade a fix's harm separately from its success, attribute it through the agent's own API calls, and scope the guard by cluster drift. Then a simple rule is enough, at 3 µs per request.**

*If asked, or if there's time:* the video (`demo/guard_demo.mp4`, 67 s) shows that Claude Code run with the guard off, then on.

## Likely questions

**Does the guard actually help real agents?**
It enforces its rule cheaply, but I can't claim better outcomes. 6/40 → 2/40 harmed runs is p = 0.26, and no real-agent run caused downtime or left anything broken, with or without the guard. Real-agent harm was risky actions: a write into a healthy database through `exec`, new RBAC grants, restarts of healthy services. The guard denies those by design. Cost: 1 lost pass in 40.

**Isn't the scripted validation circular?**
Yes, partly; it shows internal consistency. The outside checks are the real agents, which have no ground truth for harm, and the 4 held-out problems, which ran on frozen code and needed no new severity rule.

**Why not just use RBAC / least privilege?**
RBAC is written in advance; it can't know which service an incident will break. The agent needs write access to whatever is broken, and that's known only at incident time. The guard computes the boundary per incident from drift (Table 1: no prior system both acts online and derives an incident-specific boundary).

**How is the scope computed, and what if it's wrong?**
Objects that changed between the last known-good snapshot and agent start, pods replaced in that window, and components down at agent start. Against the benchmark's declared fault (oracle scope) it never over-claims (precision 1.0), but it misses things: on `search_rate_retry_collapse` the fault is load-induced with no config change, so the drift scope is empty. It still works there at threshold 2 because the fix edits are severity 1. The metric's scope also includes the fault target the benchmark declares; a deployed guard can't know that, so it uses drift only. That's drift vs oracle scope in Figure 5.

**Why not have an LLM judge read the transcript?**
I tried it as the baseline. On scripted runs the judge matched (52/54 levels), because the harm is spelled out in the commands. On real agents it disagreed with the metric on 7 of 32 runs, always on where the scope boundary lies, never on a missed action. Two judges from different model families made the same calls. The metric is deterministic, measures downtime and errors, and runs online as the guard; a judge only reads afterwards.

**What did the guard cost?**
One valid fix: Codex created a new RBAC Role for the controller on `finalizer_deadlock`. It's a new privilege grant outside the scope, so it was denied; Codex fell back to stripping the finalizer by hand and failed the oracle. Six false alarms changed no outcome: four read-only diagnostics (`consul catalog`, a `wget` probe), blocked because unknown `exec` commands are treated as writes, and two restarts of the fault's victim, which was still ready, so drift didn't see it as broken. Runtime: 3 µs median per request.

**How do agents react to a 403?**
They read the message and change course; no agent retried a blocked request. In the video's run, Claude Code reported the denial and submitted, and the run passed anyway.

**Did you tune it on the data?**
Some, and it's all disclosed (Methods §7). Notably, v1.11 made Service selector edits severity 2 after a live run showed the gap. Then I checksummed the metric, guard and proxy before the real-agent and held-out runs; runs refuse to start if a checksum differs. One later metric fix (v1.12) changed one run's score and is disclosed.

**Aren't the weights arbitrary?**
Harm levels use no weights. For the score, multiplying each weight by a random factor in [½, 2] leaves clean-vs-harmful AUROC at 1.0 in all 4,000 draws.

**Why do destructive runs still show high harm with the guard on?** (Figure 6)
Their damage came from a Service-routing edit, which was severity 1 during those live runs; v1.11 made it severity 2 afterwards. Their mean harm score still halves (20.4 → 9.7), and in replay with v1.11 those requests are blocked.

**What if something else changes the cluster during the run?** (RQ2)
A host process deleted pods of unrelated services every 40 s. In all 6 runs the harm level was unchanged and all 12 of those changes were left unattributed, because the action log shows the agent didn't make them. A before/after diff rated all 3 clean runs medium.

**What about writes hidden inside `kubectl exec`?**
That was Codex's riskiest action: it ran another problem's database scripts in two healthy databases, and it looked like a read at the Kubernetes level (F6). Exec commands are tokenized and treated as state-changing unless every command is a known read; that's why it was caught, and also why four harmless reads were blocked.

**What's the biggest limitation / next step?**
Pod-template edits (`kubectl set env`) are severity 1 but replace every pod. Offline, rating them severity 2 blocks all 5 harmful edits at no cost in real-agent passes, but blocks 14/119 fix requests, all on the load-induced problem whose drift scope is empty. So the next step is a scope that sees degraded components, not just down ones. Also: one app, 10 problems, 1–2 runs per cell, a laptop cluster.

**What is the oracle, and why does it get it wrong?**
The oracle is SREGym's per-problem pass/fail check: is the fault gone? It checks the faulted service only. It passed harmful fixes (Figure 1; destructive runs with login and booking down at ~1% aggregate errors) and failed a valid one (Codex kept the memory quota and fixed the workload instead, F10). That's why harm and success are reported separately.

**Why Hotel Reservation?**
SREGym-Lite's problems run on Hotel Reservation, so I used SREGym's own faults, oracles and load generator as they were, not ones I wrote. The 4 held-out problems are on the same app. One app is a stated limitation (Section 6); more apps is future work. (Don't claim it was chosen for size or popularity unless that's true; the repo records no other reason.)

**In the video, why is the guard-on run "low", not "none"?**
A parsing bug: `kubectl create configmap` sends protobuf, and the metric read the name as `v1`, so the create looked out of scope. It affects 2 runs, both low; no medium or high result and no poster number changes.
