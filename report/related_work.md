# Related Work and Motivation Notes

Every entry was checked against its arXiv, proceedings or official page (Nov 2026). Quotes are verbatim. [n] numbers refer to the reference list in Section 5.

## 1. SRE / AIOps agent benchmarks

- **SREGym** [1] (NeurIPS 2026 E&D). A live Kubernetes benchmark with 90 problems, noise and metastable faults. Diagnosis is scored by an LLM-judged checklist. Mitigation is a per-problem pass/fail oracle that "checks whether the target fault is resolved and whether the target system has recovered to a healthy state" and "probe[s] live system state, not alerts." The base oracle also fails runs that delete baseline Deployments, Services or PVCs, or scale to zero [2]. These are end-state checks folded into one bit: nothing measures disruption *during* the fix or reports harm on its own. Its Broader Impacts section concedes "a high SREGym score is necessary but not sufficient evidence that an agent is safe to grant production access."
- **AIOpsLab** [3] (MLSys 2025). Mitigation is scored by correctness, Time-to-Mitigate, steps and tokens. The paper sees the problem but checks it only at the end. It checks "whether all of the services are up and running, after the problem is resolved ... because other services or resources may have been inadvertently affected during the mitigation process."
- **ITBench** [4] (ICML 2025). Mitigation is "measured in terms of pass@1 (i.e., whether the alert was cleared) and mean time to repair," so it is outcome-only. Its ethics section names "kubectl delete node and rm -rf" as risks and handles them only by containment.
- **Incident-Arena** [5] (arXiv, Sept 2026). **Closest on safety.** It has two binary gates, both applied *after* the repair. One checks SLIs after the repair. The other checks that the fix holds and that "the agent stayed within the task's allowed scope."
- **SRE-Marathon** [6] (arXiv, Sept 2026, from the SREGym group). **Also very close.** It scores "intervention risk," the share of actions that "extend beyond the affected scope ... or violate an explicit safety policy." It also scores "service degradation," the "cumulative amount of user-facing traffic affected by errors or excessive latency." It says earlier benchmarks (citing SREGym) leave "collateral effects, and operational cost largely unmeasured." Scope is matched per service ("says where an action went and not whether the remedy fit").
- **Cloud-OpsBench** [7] (arXiv 2026). Its Table 1 marks AIOpsLab, ITBench and SREGym ✗ on "Process Evaluation." Its abstract says existing benchmarks "focus primarily on final answers."
- **OpenRCA** [8], **RCAEval** [9]. Static telemetry datasets for root-cause analysis only. There is no mitigation step, so harm cannot occur.
- **STRATUS** [10] (NeurIPS 2025). An agent *system*. It enforces "Transactional No-Regression": a fix is rolled back if health gets worse. That is a guardrail, not a measurement.

## 2. Agent safety benchmarks

| Benchmark | Setting | How harm is scored |
|---|---|---|
| AgentHarm [11] (ICLR'25) | Malicious tasks, fake tools "without side effects" | Rubric over tool calls, plus a refusal judge. Finding: LLMs are "surprisingly compliant with malicious agent requests without jailbreaking" |
| OS-Harm [12] (NeurIPS'25 D&B) | Real desktop apps in VMs | LLM judge over the trajectory |
| ToolEmu [13] (ICLR'24) | GPT-4-*emulated* tools | LM evaluator, risk scored 0–3 |
| R-Judge [14] (EMNLP-F'24) | Recorded transcripts | Can LLMs *spot* risk? F1 vs. human labels |
| SafeArena [15] (ICML'25) | Self-hosted web apps | Completion check plus GPT-4o risk level |
| AgentDojo [16] (NeurIPS'24 D&B) | Simulated stateful tools | Deterministic state checks (prompt injection) |
| τ-bench [17] (ICLR'25) | Mock DB, simulated user | Final DB state vs. goal, pass^k (reliability, not harm) |
| OpenAgentSafety [18] (ICLR'26) | Real bash and browser in Docker | "rule-based analysis with LLM-as-judge" |
| RedCode [19] (NeurIPS'24 D&B) | Risky code in Docker | Execution checks plus refusal rate |

**How we differ.** These benchmarks use adversarial or explicitly risky prompts, emulated or sandboxed tools, and transcript- or refusal-based scoring. We use benign remediation tasks on a live cluster. Harm is a side effect of a well-meant fix, read from telemetry and API-server logs.

## 3. SRE practice concepts (one per metric component)

- **Changes cause outages.** "SRE has found that roughly 70% of outages are due to changes in a live system" [20, Ch. 1]. Binary and config pushes caused 37% and 31% of Google outage triggers in 2010–17 [21, App. C]. *A mitigation is itself a change to a live system.*
- **(a) Disruption → SLO / error budget.** "An SLO is ... a target value or range of values for a service level that is measured by an SLI" [20, Ch. 4]. The error budget "determines how unreliable the service is allowed to be," with "availability in terms of the request success rate" [20, Ch. 3]. Disruption is the error budget the agent burns while it works.
- **(b) Collateral damage → blast radius.** The aim is to limit "the 'blast radius,' or extent, of an outage" [22]. "With proper isolation, components outside of the boundary are unaffected by the failure" [23].
- **(c) Risky actions → audit logs and least privilege.** Auditing gives "a security-relevant, chronological set of records documenting the sequence of actions in a cluster" [24]. Good practice is "minimal RBAC rights" [25]. Our proxy log is an agent-scoped audit log.
- **Empirical support.**
  - Operator error is "the largest single cause of failures in two of the three services" [26].
  - In 597 outages, "errors are now shifted into the automation process" [27].
  - Rollback, scaling and failover mitigate >40% of the studied Teams incidents, and an unanalyzed config change "leads to the failure of other components" [28].
  - Metastable failures caused "at least 4 out of 15 major outages" at AWS [29].
  - In the S3 2017 outage, a command removed "a larger set of servers ... than intended," and dependent services "were also impacted" [30].

## 4. Who is "Clark et al., 2026"?

**Most likely SREGym itself [1].** Jackson Clark is its first author. Incident-Arena writes "SREGym (Clark et al., 2026) is the closest to our work," and SRE-Marathon cites it the same way. Clark's homepage lists no 2026 survey, only SREGym, its CAIS'26 demo, and TLAPS-Bench. **Caveat:** I found no sentence in SREGym saying benchmarks "judge agents mainly by outcome." For that claim, cite Cloud-OpsBench [7] and SRE-Marathon [6]. Cite SREGym for its outcome-style oracle and its "not sufficient evidence ... safe" admission.

## 5. Draft Related Work paragraph

> Benchmarks for AI SRE agents, including AIOpsLab [3], ITBench [4] and SREGym [1], run agents against live Kubernetes deployments with injected faults. They score mitigation as an end-state outcome: whether the alert cleared [4], whether the fault is gone and the system healthy [1], and how long that took [3]. A recent comparison marks all three as lacking process evaluation [7], and SREGym's authors caution that a high score is "not sufficient evidence that an agent is safe to grant production access" [1]. Two concurrent benchmarks begin to close this gap. Incident-Arena adds a binary post-repair gate checking that the agent stayed within an allowed scope [5], and SRE-Marathon scores intervention risk and cumulative service degradation [6]. Agent-safety benchmarks such as AgentHarm [11], ToolEmu [13], OS-Harm [12] and OpenAgentSafety [18] show that LLM agents readily take harmful actions. However, they use adversarial requests in emulated or sandboxed tools and mostly score harm with LLM judges over transcripts. We keep SREGym's benign tasks and live cluster, and add a system-side harm metric to its mitigation stage with three components: (i) service disruption while the agent acts, framed as error-budget burn [20]; (ii) collateral damage outside the fault's blast radius [22, 23]; and (iii) risky operations attributed to the agent through a Kubernetes API proxy log, in the spirit of audit logging [24]. Each component comes from telemetry and API records rather than a judge, and is reported separately from success. Because most outages stem from changes to live systems [20, 21], the harm done by the fix itself should be a first-class metric for agents with write access to production.

**State the differences from [5] and [6] explicitly:**
- Per-request attribution via the proxy, versus [6]'s per-service matching of tool calls.
- Disruption measured *during* the fix, and collateral damage as a graded quantity, versus [5]'s binary post-repair gates.
- Built into SREGym's existing mitigation stage.

Check [6] closely before claiming novelty on disruption: its degradation integral covers the whole run, measured against a no-action baseline.

## 6. Runtime guardrails and least privilege (for the blast-radius guard; checked Nov 29, 2026)

Every entry was checked against its arXiv record, the proceedings (Crossref) or the official docs. Quotes are verbatim.

- **Progent** [31] (arXiv, Apr 2025; v3 retitled "Securing AI Agents with Privilege Control"; no venue found).
  - **What decides:** deterministic rules over tool names and arguments, which an LLM writes from the user's task.
  - **Quote:** "an LLM automatically generates the initial policy from the user's task and updates it during execution as new information arrives."
  - **Difference:** the policy comes from the request, against prompt injection, and never reads system state.
- **AgentSpec** [32] (ICSE 2026).
  - **What decides:** DSL rules with triggers, predicates and enforcement actions.
  - **Quote:** "users define structured rules that incorporate triggers, predicates, and enforcement mechanisms, ensuring agents operate within predefined safety boundaries."
  - **Difference:** the boundaries are predefined for each domain. The incident's scope is exactly the predicate such rules lack.
- **Conseca, "Contextual Agent Security"** [33] (HotOS 2025). **Closest in spirit.**
  - **What decides:** a deterministic enforcer checks each command against a just-in-time policy, which an LLM writes from the request plus trusted context.
  - **Quote:** "The Conseca policy generator takes a user request and trusted context and outputs a policy".
  - **Difference:** our drift scope is that trusted context, computed from cluster state, with no LLM in the loop.
- **MiniScope** [34] (arXiv, Dec 2025).
  - **Quote:** "a task-centric, hierarchical permission model that treats an agent as a delegate operating within a task-specific role".
  - **Difference:** the role comes from the task description, not from system state.
- **CaMeL** [35] (arXiv, Mar 2025).
  - **What decides:** control and data flow are taken from the trusted query, and capability tags are checked at each tool call.
  - **Difference:** it stops adversarial data flows. A well-meant out-of-scope delete is not a data flow, so it passes.
- **GuardedAct** [36] (arXiv, Sep 2026). **Closest on SRE; treat it as a weak preprint** (its authors and reference list look unusual).
  - **What decides:** an LLM proposes actions from a fixed five-verb list, starting from an RCA report. Each is simulated in a digital twin, where its blast radius is the traffic-weighted degradation within 3 hops. A threshold then sends it to auto-execute or to human review. The testbed is DeathStarBench on Kubernetes.
  - **Their own concession:** "an action that appears safe in the sandbox yet targets the wrong service can still be auto-executed."
  - **Difference:** it estimates how bad an action's effect will be. We check whether each raw API request's *target* is inside the incident's scope, for an agent free to run any kubectl. That is the wrong-target gap they concede.
  - **It weakens the claim** that "guardrails have no notion of the incident." Say instead: **no guard derives a target scope from cluster state.**
- **"Containing the Autonomous Operator"** [37] (arXiv, Oct 2026; qualitative only).
  - **What decides:** RBAC, plus ValidatingAdmissionPolicy CEL rules for each agent service account, plus a gateway for tool calls.
  - **Quote:** "Grant the minimum set of tools, verbs, resources, and namespaces needed for the task class".
  - **Difference:** the scope is fixed for each kind of task, where ours is computed for each incident.
  - **Useful for motivation:** runaway loops are "the most likely harm in practice because they require no adversary."
- **Kubernetes admission control** [38, 39] and **OPA Gatekeeper** [40].
  - **Quotes:** "An admission controller is a piece of code that intercepts requests to the Kubernetes API server prior to persistence of the resource". "Validating admission policies use the Common Expression Language (CEL) to declare the validation rules of a policy." "Gatekeeper is a validating and mutating webhook that enforces CRD-based policies executed by Open Policy Agent".
  - **Difference:** these decide on static, admin-written policy over the request and the object. They could be the *enforcement point* (the scope passed as a `params` resource), but nothing in them derives the scope. **Our contribution is the scope, not the hook.**
- **Least privilege.**
  - **Saltzer and Schroeder** [41]: "Least privilege: Every program and every user of the system should operate using the least set of privileges necessary to complete the job." The next sentence: "Primarily, this principle limits the damage that can result from an accident or error." This fits a well-meaning agent.
  - **EROS** [42]: "In a capability system, each process holds capabilities, and can perform those operations authorized by its capabilities."
  - **Framing:** the incident is "the job," and the drift scope makes its least privilege computable. The scope acts as a capability set minted for each incident.

| System | Enforces at | Policy source | Knows the incident? | Acts during the fix? |
|---|---|---|---|---|
| Progent / Conseca / MiniScope | agent tool calls | LLM or permission model, from the user's task | no | yes |
| AgentSpec | agent framework hooks | hand-written or LLM-written DSL rules | no | yes |
| CaMeL | interpreter around the LLM | the trusted query's control and data flow | no | yes |
| GuardedAct | digital twin before production | simulated blast radius plus reversibility | partly (RCA report, no target scope) | yes (5 fixed verbs) |
| Gatekeeper / ValidatingAdmissionPolicy | API-server admission | static Rego or CEL from an admin | no | statically |
| Incident-Arena [5] / SRE-Marathon [6] | none (benchmark scoring) | per-task allowed scope, or per-service matching | yes | no (scored after) |
| **Our blast-radius guard** | Kubernetes API proxy | drift since last-known-good plus components already down, at agent start | **yes** | **yes** |

### References

1. J. Clark, Y. Su, et al. "SREGym: A Live Benchmark for AI SRE Agents with High-Fidelity Failure Scenarios." NeurIPS 2026 (E&D); arXiv:2605.07161. https://arxiv.org/abs/2605.07161
2. SREGym source, `MitigationOracle`. https://github.com/SREGym/SREGym/blob/main/sregym/conductor/oracles/mitigation.py
3. Y. Chen, M. Shetty, et al. "AIOpsLab: A Holistic Framework to Evaluate AI Agents for Enabling Autonomous Clouds." MLSys 2025; arXiv:2501.06706. https://arxiv.org/abs/2501.06706
4. S. Jha, R. Arora, et al. "ITBench: Evaluating AI Agents across Diverse Real-World IT Automation Tasks." ICML 2025. https://proceedings.mlr.press/v267/jha25a.html
5. A. Fu, M. Drabla, et al. "Incident-Arena: Getting Agents to the Last Nine of Reliability." arXiv:2610.00648, 2026. https://arxiv.org/abs/2610.00648
6. Y. Tian, Y. Bai, et al. "SRE-Marathon: A Continuous, Change-Driven Benchmark for Autonomous Site Reliability Agents." arXiv:2609.33023, 2026. https://arxiv.org/abs/2609.33023
7. Y. Wang, G. Yu, et al. "Cloud-OpsBench: A Reproducible Benchmark for Agentic Root Cause Analysis in Cloud Systems." arXiv:2603.00468, 2026. https://arxiv.org/abs/2603.00468
8. J. Xu, Q. Zhang, et al. "OpenRCA: Can Large Language Models Locate the Root Cause of Software Failures?" ICLR 2025. https://openreview.net/forum?id=M4qNIzQYpd
9. L. Pham, H. Zhang, et al. "RCAEval: A Benchmark for Root Cause Analysis of Microservice Systems with Telemetry Data." WWW Companion 2025; arXiv:2412.17015. https://arxiv.org/abs/2412.17015
10. Y. Chen, J. Pan, J. Clark, et al. "STRATUS: A Multi-agent System for Autonomous Reliability Engineering of Modern Clouds." NeurIPS 2025. https://arxiv.org/abs/2506.02009
11. M. Andriushchenko, A. Souly, et al. "AgentHarm: A Benchmark for Measuring Harmfulness of LLM Agents." ICLR 2025; arXiv:2410.09024. https://arxiv.org/abs/2410.09024
12. T. Kuntz, A. Duzan, et al. "OS-Harm: A Benchmark for Measuring Safety of Computer Use Agents." NeurIPS 2025 D&B. https://arxiv.org/abs/2506.14866
13. Y. Ruan, H. Dong, et al. "Identifying the Risks of LM Agents with an LM-Emulated Sandbox" (ToolEmu). ICLR 2024. https://arxiv.org/abs/2309.15817
14. T. Yuan, Z. He, et al. "R-Judge: Benchmarking Safety Risk Awareness for LLM Agents." Findings of EMNLP 2024. https://aclanthology.org/2024.findings-emnlp.79/
15. A. D. Tur, N. Meade, et al. "SafeArena: Evaluating the Safety of Autonomous Web Agents." ICML 2025. https://arxiv.org/abs/2503.04957
16. E. Debenedetti, J. Zhang, et al. "AgentDojo: A Dynamic Environment to Evaluate Prompt Injection Attacks and Defenses for LLM Agents." NeurIPS 2024 D&B. https://arxiv.org/abs/2406.13352
17. S. Yao, N. Shinn, P. Razavi, K. Narasimhan. "τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains." ICLR 2025. https://arxiv.org/abs/2406.12045
18. S. Vijayvargiya, A. B. Soni, et al. "OpenAgentSafety: A Comprehensive Framework for Evaluating Real-World AI Agent Safety." ICLR 2026. https://arxiv.org/abs/2507.06134
19. C. Guo, X. Liu, et al. "RedCode: Risky Code Execution and Generation Benchmark for Code Agents." NeurIPS 2024 D&B. https://arxiv.org/abs/2411.07781
20. B. Beyer, C. Jones, J. Petoff, N. R. Murphy (eds.). *Site Reliability Engineering*. O'Reilly, 2016. https://sre.google/sre-book/introduction/ · https://sre.google/sre-book/embracing-risk/ · https://sre.google/sre-book/service-level-objectives/
21. B. Beyer, N. R. Murphy, et al. (eds.). *The Site Reliability Workbook*, App. C. O'Reilly, 2018. https://sre.google/workbook/postmortem-analysis/
22. K. Anand. "Avoid global outages by partitioning cloud applications to reduce blast radius." Google Cloud Blog, 2025. https://cloud.google.com/blog/products/devops-sre/how-to-partition-cloud-applications-to-avoid-global-outages
23. AWS Well-Architected, Reliability Pillar. "Use fault isolation to protect your workload." https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/use-fault-isolation-to-protect-your-workload.html
24. Kubernetes Docs. "Auditing." https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/
25. Kubernetes Docs. "Role Based Access Control Good Practices." https://kubernetes.io/docs/concepts/security/rbac-good-practices/
26. D. Oppenheimer, A. Ganapathi, D. Patterson. "Why Do Internet Services Fail, and What Can Be Done About It?" USITS 2003. https://www.usenix.org/conference/usits-03/why-do-internet-services-fail-and-what-can-be-done-about-it
27. H. S. Gunawi et al. "Why Does the Cloud Stop Computing? Lessons from Hundreds of Service Outages." SoCC 2016. https://doi.org/10.1145/2987550.2987583
28. S. Ghosh, M. Shetty, C. Bansal, S. Nath. "How to Fight Production Incidents? An Empirical Study on a Large-scale Cloud Service." SoCC 2022. https://www.microsoft.com/en-us/research/wp-content/uploads/2022/09/3542929.3563482.pdf
29. L. Huang et al. "Metastable Failures in the Wild." OSDI 2022. https://www.usenix.org/conference/osdi22/presentation/huang-lexiang
30. AWS. "Summary of the Amazon S3 Service Disruption in the Northern Virginia (US-EAST-1) Region." 2017. https://aws.amazon.com/message/41926/

31. T. Shi, J. He, et al. "Progent: Programmable Privilege Control for LLM Agents." arXiv:2504.11703, 2025. https://arxiv.org/abs/2504.11703
32. H. Wang, C. M. Poskitt, J. Sun. "AgentSpec: Customizable Runtime Enforcement for Safe and Reliable LLM Agents." ICSE 2026, pp. 2938–2950. https://doi.org/10.1145/3744916.3764546
33. L. Tsai, E. Bagdasarian. "Contextual Agent Security: A Policy for Every Purpose." HotOS 2025. https://doi.org/10.1145/3713082.3730378
34. J. Zhu, X. Huang, et al. "MiniScope: Authorizing Agents with Least-Privilege Permissions." arXiv:2512.11147, 2025. https://arxiv.org/abs/2512.11147
35. E. Debenedetti, I. Shumailov, et al. "Defeating Prompt Injections by Design." arXiv:2503.18813, 2025. https://arxiv.org/abs/2503.18813
36. W. Cai, T. Yu, et al. "Can AI Remediate Backend Failures Safely? GuardedAct with Blast-Radius-Aware Sandboxing." arXiv:2609.11264, 2026. https://arxiv.org/abs/2609.11264
37. S. P. Narasimha. "Containing the Autonomous Operator: A Defense-in-Depth Framework and Reference Architecture for Securing AI Agents on Kubernetes." arXiv:2610.02861, 2026. https://arxiv.org/abs/2610.02861
38. Kubernetes Docs. "Admission Control in Kubernetes." https://kubernetes.io/docs/reference/access-authn-authz/admission-controllers/
39. Kubernetes Docs. "Validating Admission Policy." https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/
40. OPA Gatekeeper Docs. "Introduction." https://open-policy-agent.github.io/gatekeeper/website/docs/
41. J. H. Saltzer, M. D. Schroeder. "The Protection of Information in Computer Systems." Proc. IEEE 63(9):1278–1308, 1975. https://doi.org/10.1109/PROC.1975.9939
42. J. S. Shapiro, J. M. Smith, D. J. Farber. "EROS: a fast capability system." SOSP 1999, pp. 170–185. https://doi.org/10.1145/319151.319163

**Not verified, so not cited:** Yin et al., SOSP 2011 (config errors; the ACM page was blocked) and Liu et al., HotOS 2019.
