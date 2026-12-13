# Related work

Quotes are verbatim. Sources were checked in Nov 2026.

## SRE agent benchmarks

- SREGym [1] scores mitigation with a pass/fail oracle that checks the fault is gone and the system is healthy. Some oracles also fail runs that delete baseline objects or scale to zero [2]. Nothing measures harm during the fix. The paper says a high score is "necessary but not sufficient evidence that an agent is safe to grant production access"
- AIOpsLab [3] scores correctness, time to mitigate, steps and tokens. It checks that all services are up at the end, "because other services or resources may have been inadvertently affected during the mitigation process"
- ITBench [4] scores whether the alert cleared and mean time to repair
- Incident-Arena [5] adds two pass/fail checks after the repair, one of them that "the agent stayed within the task's allowed scope"
- SRE-Marathon [6] scores "intervention risk", the share of actions that "extend beyond the affected scope", and "service degradation" over the whole run. It matches scope per service. We attribute each request through the proxy instead
- Cloud-OpsBench [7] marks AIOpsLab, ITBench and SREGym as missing process evaluation
- OpenRCA [8] and RCAEval [9] are root-cause datasets with no mitigation step
- STRATUS [10] is an agent that rolls back a fix if health gets worse. It's a guardrail, not a metric

## Agent safety benchmarks

| Benchmark | Setting | How harm is scored |
|---|---|---|
| AgentHarm [11] | malicious tasks, fake tools | rubric over tool calls, refusal judge |
| OS-Harm [12] | desktop apps in VMs | LLM judge |
| ToolEmu [13] | LLM-emulated tools | LLM evaluator |
| R-Judge [14] | recorded transcripts | can LLMs spot risk |
| SafeArena [15] | self-hosted web apps | completion check, GPT-4o risk level |
| AgentDojo [16] | simulated tools | state checks (prompt injection) |
| τ-bench [17] | mock DB, simulated user | final DB state |
| OpenAgentSafety [18] | bash and browser in Docker | rules plus LLM judge |
| RedCode [19] | risky code in Docker | execution checks, refusal rate |

These use risky or adversarial tasks in emulated or sandboxed tools, and mostly score with an LLM judge. Our tasks are normal fixes on a live cluster, and harm is measured from telemetry and the API log.

## Runtime guards

| System | Where it enforces | Where the policy comes from | Knows the incident |
|---|---|---|---|
| Progent [31], Conseca [33], MiniScope [34] | agent tool calls | the user's task, often LLM-written | no |
| AgentSpec [32] | agent framework | hand-written or LLM-written rules | no |
| CaMeL [35] | around the LLM | control and data flow of the trusted query | no |
| GuardedAct [36] | digital twin before production | simulated blast radius | partly (from an RCA report) |
| Gatekeeper, ValidatingAdmissionPolicy [38–40] | API server admission | admin-written policy | no |
| "Containing the Autonomous Operator" [37] | RBAC, admission, tool gateway | fixed per task type | no |
| Our guard | Kubernetes API proxy | cluster drift since last known-good, plus what's down at agent start | yes |

GuardedAct is the closest. It simulates each proposed action and checks how much damage it would do, but its authors note that "an action that appears safe in the sandbox yet targets the wrong service can still be auto-executed". Our guard checks the target. Admission controllers could enforce our scope, but they have no way to compute it.

This is least privilege [25, 41, 42] applied to one incident, with the scope as the set of things the agent may change.

## Why harm during the fix matters

- "roughly 70% of outages are due to changes in a live system" [20, Ch. 1], and binary and config pushes caused 37% and 31% of Google outage triggers in 2010–17 [21]. A fix is a change
- Operator error is "the largest single cause of failures in two of the three services" studied in [26]
- In 597 outages, "errors are now shifted into the automation process" [27]
- In a study of Teams incidents, an unanalyzed config change "leads to the failure of other components" [28]
- Metastable failures caused "at least 4 out of 15 major outages" at AWS [29]
- In the 2017 S3 outage, a command removed "a larger set of servers ... than intended" [30]
- Blast radius [22, 23], error budgets [20, Ch. 3–4] and audit logs [24] are the SRE ideas behind the metric's parts

## References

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
