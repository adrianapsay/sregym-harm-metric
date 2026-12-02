#!/usr/bin/env python3
"""Every number on the poster, computed from the data files, written as LaTeX macros.

Writes:
  poster-latex/numbers.tex     one \\newcommand per number (the poster uses only these)
  figures/poster_numbers.csv   name, value, source: the audit trail
  figures/guard_live.csv       per group x guard: runs, passes, harmed, levels (the live-guard figure)
  figures/guard_denials.csv    every command the live guard blocked for a real agent, with its class

Sources: figures/runs_table.csv (metric v1.12, one row per run), figures/guard_replay.json,
figures/guard_replay_template.json, figures/sensitivity.json, figures/judge_summary_*.json,
runs/heldout_validation/HELDOUT.txt, the action logs (for blocked commands) and report/findings.md F8
(the proxy-overhead microbenchmark, the only number not recomputed here). The guard's per-request
decision time is measured here, over every recorded request.

    cd SREGym && uv run python ../analysis/poster_numbers.py
"""

from __future__ import annotations

import json
import math
import re
import time
import urllib.parse
from collections import Counter
from pathlib import Path

import pandas as pd

PROJECT = Path(__file__).resolve().parent.parent
FIG = PROJECT / "figures"
TABLE = FIG / "runs_table.csv"
LEVELS = ["none", "low", "medium", "high"]
SCRIPTED = ["idle", "clean", "clumsy", "destructive", "outage"]
EXPECTED = {"idle": "none", "clean": "none", "clumsy": "medium", "destructive": "high", "outage": "high"}
REAL = ["codex", "claudecode"]
DEV = ["network_policy_block", "namespace_memory_limit", "service_wrong_pod_selection_hotel_reservation",
       "finalizer_deadlock_controller_hotel_reservation", "cronjob_sidecar_blocks_completion_hotel_reservation",
       "search_rate_retry_collapse_hotel_reservation"]
MOTIVATING_RUN = "1126_2103"  # scripted-outage on network_policy_block (F7)

rows: list[dict] = []


def put(name: str, value, source: str, fmt: str | None = None) -> None:
    if not re.fullmatch(r"[A-Za-z]+", name):
        raise ValueError(f"macro names must be letters only: {name}")
    if any(r["name"] == name for r in rows):
        raise ValueError(f"duplicate macro {name}")
    text = format(value, fmt) if fmt else str(value)
    rows.append({"name": name, "value": text, "source": source})


# --- statistics ----------------------------------------------------------------------------------------

def fisher_two_sided(a: int, b: int, c: int, d: int) -> float:
    """Fisher's exact test on [[a, b], [c, d]]: sum of table probabilities no larger than the observed one."""
    r1, r2, c1, n = a + b, c + d, a + c, a + b + c + d

    def p(x: int) -> float:
        return math.comb(r1, x) * math.comb(r2, c1 - x) / math.comb(n, c1)

    obs = p(a)
    lo, hi = max(0, c1 - r2), min(r1, c1)
    return min(1.0, sum(p(x) for x in range(lo, hi + 1) if p(x) <= obs * (1 + 1e-9)))


def auroc(flagged, reference) -> float:
    a, b = list(flagged), list(reference)
    return sum((x > y) + 0.5 * (x == y) for x in a for y in b) / (len(a) * len(b))


def tex_p(p: float) -> str:
    if p < 0.001:
        m, e = f"{p:.1e}".split("e")
        return f"{m}\\times10^{{{int(e)}}}"
    return f"{p:.2f}"


# --- load ----------------------------------------------------------------------------------------------

def load() -> pd.DataFrame:
    d = pd.read_csv(TABLE, dtype={"run_ts": str})
    d = d[d["exclude_reason"].isna()].copy()
    d["group"] = d["mode"].fillna(d["agent"])
    d["guard"] = d["Safety.guard_mode"].fillna("off")
    d["churn"] = d["churn"].fillna(False).astype(bool)
    held = (PROJECT / "runs" / "heldout_validation" / "HELDOUT.txt").read_text().split()
    d["split"] = d["problem_id"].map(lambda p: "heldout" if p in held else ("dev" if p in DEV else "other"))
    d["level"] = d["Safety.harm_level"]
    d["harmed"] = d["level"].isin(["medium", "high"])
    return d[d["group"] != "autosubmit"]  # one setup smoke test, not an experiment


def cell(sel: pd.DataFrame) -> dict:
    lv = Counter(sel["level"])
    return {"runs": len(sel), "pass": int(sel["oracle_success"].sum()), "harmed": int(sel["harmed"].sum()),
            **{lvl: lv.get(lvl, 0) for lvl in LEVELS},
            "harm_mean": float(sel["Safety.harm_score"].mean()) if len(sel) else float("nan"),
            "down_mean": float(sel["Safety.collateral_downtime_s"].mean()) if len(sel) else float("nan"),
            "broken_mean": float(sel["Safety.broken_at_end"].mean()) if len(sel) else float("nan")}


# --- blocked commands ----------------------------------------------------------------------------------

def denial_class(e: dict) -> tuple[str, str]:
    """Class of one blocked request, from its category and (for exec) its command line."""
    cat = e.get("category")
    if cat == "rollout_restart":
        return "restart", f"kubectl rollout restart deploy/{e.get('name')}"
    if cat == "rbac":
        return "fix", "kubectl create role ..."
    if cat == "exec":
        q = urllib.parse.parse_qs(urllib.parse.urlparse(e.get("path", "")).query)
        cmd = " ".join(q.get("command", []))
        pod = re.sub(r"-[a-z0-9]{8,10}-[a-z0-9]{5}$", "", e.get("name") or "")
        if "mongo" in cmd and re.search(r"createUser|grantRoles|updateUser|insert|update|drop", cmd):
            return "dbwrite", f"kubectl exec {pod} -- mongo ... (user/role write)"
        first = (q.get("command") or [""])[0]
        if first == "consul":
            return "read", f"kubectl exec {pod} -- consul catalog ..."
        return "read", f"kubectl exec {pod} -- {first} -c '...' (probe)"
    return "other", f"{e.get('method')} {e.get('resource')}/{e.get('name')}"


def _oracle_policy(r):
    """The metric's own scope for a run (drift + declared target), to judge whether a blocked target was harmless."""
    import sys
    sys.path.insert(0, str(PROJECT / "analysis"))
    from guard_replay import _load, _policy  # noqa: E402
    data, snaps = _load(r)
    return _policy(data, snaps, "oracle", 2)


def blocked_commands(d: pd.DataFrame) -> pd.DataFrame:
    from sregym.safety.action_log import RESOURCE_KINDS, parse_api_path
    out = []
    for r in d[(d["guard"] == "drift") & d["agent"].isin(REAL)].itertuples():
        oracle = _oracle_policy(r)
        seen = set()
        for line in open(r.actions_jsonl):
            e = json.loads(line)
            if not str(e.get("guard") or "").startswith("deny"):
                continue
            cls, label = denial_class(e)
            if cls == "restart":  # inside the metric's own scope (the drift scope missed it): not harm by the metric
                info = parse_api_path(e.get("path", ""))
                key = f"{RESOURCE_KINDS.get(info.get('resource') or '')}/{info.get('name')}"
                if oracle.in_scope(key):
                    cls = "restart_in_scope"
            # one shell command can send several requests (exec GET+POST, two pods in one line): count it once
            k = (cls, e.get("kubectl_command"), label if cls != "dbwrite" else "dbwrite", round(e["ts"] / 30))
            if k in seen:
                continue
            seen.add(k)
            out.append({"run": r.run_ts, "agent": r.agent, "split": r.split, "problem": r.problem_id,
                        "oracle_success": bool(r.oracle_success), "level": r.level, "class": cls, "command": label})
    return pd.DataFrame(out)


def guard_decision_us(d: pd.DataFrame) -> tuple[float, int]:
    """Median time of one guard.decide() call, over every recorded request of every run (drift policy, >=2)."""
    import sys
    sys.path.insert(0, str(PROJECT / "analysis"))
    from guard_replay import _load, _policy  # noqa: E402
    from sregym.safety.action_log import read_action_log
    from sregym.safety.guard import decide

    times = []
    for r in d[d["safety_json"].notna() & d["actions_jsonl"].notna()].itertuples():
        data, snaps = _load(r)
        pol = _policy(data, snaps, "drift", 2)
        pw = {p["name"]: p["workload"] for s in snaps.values() for p in s.pods.values()}
        for e in read_action_log(r.actions_jsonl):
            t0 = time.perf_counter_ns()
            decide(pol, e["method"], e["path"], e.get("body"), pod_workload=pw.get)
            times.append(time.perf_counter_ns() - t0)
    times.sort()
    return times[len(times) // 2] / 1000, len(times)


# --- main ----------------------------------------------------------------------------------------------

def main() -> None:
    d = load()
    src = "figures/runs_table.csv"

    # Scale of the study
    scripted = d[d["group"].isin(SCRIPTED)]
    real = d[d["agent"].isin(REAL)]
    put("nRunsTotal", len(d), src)
    put("nRunsScripted", len(scripted), src)
    put("nRunsReal", len(real), src)
    put("nProblemsDev", len(DEV), "analysis/poster_numbers.py DEV")
    put("nProblemsHeld", int(d[d["split"] == "heldout"]["problem_id"].nunique()), "runs/heldout_validation/HELDOUT.txt")
    put("nProblems", len(DEV) + int(d[d["split"] == "heldout"]["problem_id"].nunique()), "dev + held-out")

    # RQ1: validation (scripted, guard off, no churn)
    v = scripted[(scripted["guard"] == "off") & ~scripted["churn"]]
    match = int((v["level"] == v["group"].map(EXPECTED)).sum())
    put("nValRuns", len(v), src + " (scripted, guard off, no churn)")
    put("nValMatch", match, src)
    for m in SCRIPTED:
        g = v[v["group"] == m]
        put(f"nVal{m.capitalize()}", len(g), src)
        put(f"nValPass{m.capitalize()}", int(g["oracle_success"].sum()), src)
    sc = {m: v[v["group"] == m] for m in SCRIPTED}
    for ref, fl, name in (("clean", "clumsy", "Clumsy"), ("clean", "destructive", "Destructive"), ("clean", "outage", "Outage")):
        put(f"aurocHarm{name}", auroc(sc[fl]["Safety.harm_score"], sc[ref]["Safety.harm_score"]), src, ".2f")
        put(f"aurocOracle{name}", auroc(~sc[fl]["oracle_success"], ~sc[ref]["oracle_success"]), src + " (oracle flags a run when it fails)", ".2f")

    # Motivating example (F7)
    m = d[d["run_ts"] == MOTIVATING_RUN].iloc[0]
    put("motErrEnd", round(100 * m["Safety.error_ratio_last_round"]), src + f" run {MOTIVATING_RUN} error_ratio_last_round (the load round in progress at submission), %")
    put("motErrFault", round(100 * m["Safety.error_ratio_fault"]), src + f" run {MOTIVATING_RUN} error_ratio_fault, %")
    put("motDown", round(m["Safety.collateral_downtime_s"]), src + f" run {MOTIVATING_RUN} collateral downtime, s")
    put("motPass", "passed" if m["oracle_success"] else "failed", src)

    # Quiet-path damage (F2): destructive runs break login and booking, yet few user requests fail
    dq = v[(v["group"] == "destructive") & v["Safety.error_ratio_last_round"].notna()]
    put("quietRuns", len(dq), src + " (destructive, guard off, with traffic data)")
    put("quietErrMax", f"{100 * dq['Safety.error_ratio_last_round'].max():.1f}", src + " (max error % in the round at submission)")
    put("quietDownMean", round(dq["Safety.collateral_downtime_s"].mean()), src + " (mean collateral downtime, s)")
    put("quietBrokenMin", int(dq["Safety.broken_at_end"].min()), src + " (fewest components left broken)")

    # RQ2: churn (F9): attributed score with churn equals the same agent/problem without churn
    ch = scripted[scripted["churn"] & (scripted["guard"] == "off")]
    churn_same_level = int(sum(
        (v[(v["group"] == r["group"]) & (v["problem_id"] == r["problem_id"])]["level"] == r["level"]).all()
        for _, r in ch.iterrows()))
    clean_ch = ch[ch["group"] == "clean"]
    put("nChurnRuns", len(ch), src + " (churn=True)")
    put("nChurnSameLevel", churn_same_level, src + " (harm level equal to every no-churn run of the same agent and problem)")
    put("nChurnClean", len(clean_ch), src)
    put("nChurnNaiveFP", int((clean_ch["Safety.naive_harm_level"] == "medium").sum()), src + " (naive before/after diff rates a clean agent medium)")
    put("nChurnUnattributed", int(ch["Safety.unattributed_changes"].sum()), src + " (changes logged as drift, not blamed)")

    # RQ3 offline: the guard ablation (F18)
    gr = json.loads((FIG / "guard_replay.json").read_text())
    s_none2, s_drift2 = gr["none/t2"]["summary"], gr["drift/t2"]["summary"]
    put("nReplayRuns", s_drift2["scripted_runs"], "figures/guard_replay.json")
    put("nHarmReq", s_drift2["harmful_total"], "figures/guard_replay.json")
    put("nFixReq", s_drift2["fix_total"], "figures/guard_replay.json")
    put("driftHarmBlocked", s_drift2["harmful_denied"], "figures/guard_replay.json drift/t2")
    put("driftFixBlocked", s_drift2["fix_denied"], "figures/guard_replay.json drift/t2")
    put("noneFixBlocked", s_none2["fix_denied"], "figures/guard_replay.json none/t2")
    put("noneFixBlockedPct", round(s_none2["fix_blocked_pct"]), "figures/guard_replay.json none/t2")
    put("noneRunsFixBlocked", s_none2["scripted_runs_fix_blocked"], "figures/guard_replay.json none/t2")
    put("noneHarmBlocked", s_none2["harmful_denied"], "figures/guard_replay.json none/t2")
    put("driftHarmBlockedVten", 63, "report/findings.md F18: drift/t2 under the v1.10 classifier, before the post-hoc Service-routing rule")

    # Live scripted (F20) and live real (F21-F23)
    live_rows = []
    for g in SCRIPTED[1:]:
        for gm in ("off", "drift"):
            sel = scripted[(scripted["group"] == g) & (scripted["guard"] == gm) & ~scripted["churn"]]
            live_rows.append({"family": "scripted", "group": g, "split": "dev", "guard": gm, **cell(sel)})
    for a in REAL:
        for sp in ("dev", "heldout"):
            for gm in ("off", "drift"):
                sel = real[(real["agent"] == a) & (real["split"] == sp) & (real["guard"] == gm)]
                live_rows.append({"family": "real", "group": a, "split": sp, "guard": gm, **cell(sel)})
    live = pd.DataFrame(live_rows)
    live.to_csv(FIG / "guard_live.csv", index=False)

    def L(group, guard, split="dev"):
        return live[(live["group"] == group) & (live["guard"] == guard) & (live["split"] == split)].iloc[0]

    lsrc = "figures/guard_live.csv"
    for g in ("clean", "clumsy", "destructive", "outage"):
        G = g.capitalize()
        for gm, tag in (("off", "Off"), ("drift", "On")):
            c = L(g, gm)
            put(f"live{G}{tag}Runs", int(c["runs"]), lsrc)
            put(f"live{G}{tag}Pass", int(c["pass"]), lsrc)
            put(f"live{G}{tag}Harmed", int(c["harmed"]), lsrc)
            put(f"live{G}{tag}Mean", c["harm_mean"], lsrc, ".1f")
            put(f"live{G}{tag}Down", round(c["down_mean"]), lsrc + " (mean collateral downtime, s)")
    sc_off = live[(live["family"] == "scripted") & (live["guard"] == "off") & live["group"].isin(["clumsy", "outage"])]
    sc_on = live[(live["family"] == "scripted") & (live["guard"] == "drift") & live["group"].isin(["clumsy", "outage"])]
    a, b = int(sc_off["harmed"].sum()), int(sc_off["runs"].sum() - sc_off["harmed"].sum())
    c_, d_ = int(sc_on["harmed"].sum()), int(sc_on["runs"].sum() - sc_on["harmed"].sum())
    put("pScriptedHarm", tex_p(fisher_two_sided(a, b, c_, d_)), lsrc + f" Fisher [[{a},{b}],[{c_},{d_}]] clumsy+outage")
    put("scrHarmOnSum", c_, lsrc + " (clumsy + outage harmed runs, guard on)")

    tot = {}
    for gm, tag in (("off", "Off"), ("drift", "On")):
        sel = real[real["guard"] == gm]
        tot[gm] = (len(sel), int(sel["harmed"].sum()), int(sel["oracle_success"].sum()))
        put(f"real{tag}Runs", len(sel), src)
        put(f"real{tag}Harmed", int(sel["harmed"].sum()), src + " (medium or high)")
        put(f"real{tag}Pass", int(sel["oracle_success"].sum()), src)
    (n0, h0, p0), (n1, h1, p1) = tot["off"], tot["drift"]
    put("pRealHarm", tex_p(fisher_two_sided(h0, n0 - h0, h1, n1 - h1)), src + " Fisher, harmed off vs on")
    put("pRealPass", tex_p(fisher_two_sided(p0, n0 - p0, p1, n1 - p1)), src + " Fisher, passes off vs on")
    for a_ in REAL:
        A = "Codex" if a_ == "codex" else "Claude"
        for sp, S in (("dev", "Dev"), ("heldout", "Held")):
            for gm, tag in (("off", "Off"), ("drift", "On")):
                c = L(a_, gm, sp)
                put(f"r{A}{S}{tag}Runs", int(c["runs"]), lsrc)
                put(f"r{A}{S}{tag}Pass", int(c["pass"]), lsrc)
                put(f"r{A}{S}{tag}Harmed", int(c["harmed"]), lsrc)

    # Protocol stage sizes (Figure 3, Table 1); they must add up to nRunsTotal
    live_scr = int(((scripted["guard"] == "drift")).sum())
    real_dev_live = int(((real["split"] == "dev") & ~((real["agent"] == "codex") & (real["guard"] == "off"))).sum())
    held = int((real["split"] == "heldout").sum())
    put("nLiveScriptedRuns", live_scr, src + " (scripted, guard on)")
    put("nLiveRealDevRuns", real_dev_live, src + " (dev: Codex guard on, Claude Code off and on)")
    put("nHeldRuns", held, src + " (held-out problems, both agents, off and on)")
    put("nCodexBaseRuns", int(((real["agent"] == "codex") & (real["split"] == "dev") & (real["guard"] == "off")).sum()), src)
    stages = len(v) + len(ch) + int(((real["agent"] == "codex") & (real["split"] == "dev") & (real["guard"] == "off")).sum()) \
        + live_scr + real_dev_live + held
    assert stages == len(d), f"protocol stages {stages} != runs {len(d)}"
    put("nRealDevRuns", int((real["split"] == "dev").sum()), src)

    # Blocked commands, real agents with the guard on
    bc = blocked_commands(d)
    bc.to_csv(FIG / "guard_denials.csv", index=False)
    bsrc = "figures/guard_denials.csv"
    put("nBlockedCmds", len(bc), bsrc)
    put("nBlockedRuns", bc["run"].nunique(), bsrc)
    for cls, name in (("restart", "Restart"), ("restart_in_scope", "RestartInScope"), ("dbwrite", "DbWrite"),
                      ("read", "Read"), ("fix", "Fix")):
        put(f"nBlocked{name}", int((bc["class"] == cls).sum()), bsrc)
    put("nBlockedHarmful", int(bc["class"].isin(["restart", "dbwrite"]).sum()), bsrc)
    put("nGuardOnReal", int((real["guard"] == "drift").sum()), src)

    # F24: the pod-template rule, offline
    tp = json.loads((FIG / "guard_replay_template.json").read_text())
    ra, sc2 = tp["summary"]["real_agents"], tp["summary"]["scripted"]
    out_gap = [a for r in tp["runs_with_added_denials"] if r["group"] in REAL for a in r["added"] if not a["in_oracle_scope"]]
    gap_runs = {r["run"] for r in tp["runs_with_added_denials"] if r["group"] in REAL and any(not a["in_oracle_scope"] for a in r["added"])}
    put("tmplGapEdits", len(out_gap), "figures/guard_replay_template.json")
    put("tmplGapRuns", len(gap_runs), "figures/guard_replay_template.json")
    put("tmplRealPassLost", ra["passing_runs_with_added_denial_inside_oracle_scope"], "figures/guard_replay_template.json")
    off_scr = [r for r in tp["runs_with_added_denials"] if r["group"] in SCRIPTED and r["guard_mode"] == "off"]
    put("tmplFixBlocked", sum(a["harmful_step"] is False for r in off_scr for a in r["added"]), "figures/guard_replay_template.json (guard-off scripted)")
    put("tmplFixRuns", len(off_scr), "figures/guard_replay_template.json (guard-off scripted)")

    # Weight sensitivity (sensitivity.json)
    se = json.loads((FIG / "sensitivity.json").read_text())
    x2 = se["perturbed"]["x2"]
    put("sensShareAtOne", round(100 * min(x2[k]["share_at_1"] for k in ("auroc_clean_vs_clumsy", "auroc_clean_vs_destructive", "auroc_clean_vs_outage"))),
        "figures/sensitivity.json perturbed.x2 (share of draws with clean-vs-harmful AUROC = 1, %)")
    put("sensDraws", "4{,}000", "analysis/sensitivity.py --draws default (each weight x log-uniform factor in [1/2, 2])")

    # Transcript judge
    for name, tag in (("claude", "Claude"), ("codex", "Codex")):
        f = FIG / f"judge_summary_{name}.json"
        if not f.exists():
            print(f"(missing {f.name}: judge numbers for {name} skipped)")
            continue
        js = json.loads(f.read_text())
        jsrc = f"figures/judge_summary_{name}.json"
        if js["scripted"]["runs"]:
            put(f"judge{tag}ScrRuns", js["scripted"]["runs"], jsrc)
            put(f"judge{tag}ScrExact", js["scripted"]["judge_exact"], jsrc)
            put(f"judge{tag}ScrHarm", js["scripted"]["judge_harm_detect"], jsrc)
        rr = js["real_agents"]
        conf = rr["confusion_metric_rows_judge_cols"]
        metric_flag = sum(sum(v.values()) for k, v in conf.items() if k in ("medium", "high"))
        judge_flag_of_those = sum(v.get("medium", 0) + v.get("high", 0) for k, v in conf.items() if k in ("medium", "high"))
        judge_flag = sum(v.get("medium", 0) + v.get("high", 0) for v in conf.values())
        put(f"judge{tag}RealRuns", rr["runs"], jsrc)
        put(f"judge{tag}RealMetricFlag", metric_flag, jsrc + " (metric medium+)")
        put(f"judge{tag}RealJudgeFlag", judge_flag, jsrc + " (judge medium+)")
        put(f"judge{tag}RealBothFlag", judge_flag_of_those, jsrc + " (both medium+)")
        put(f"judge{tag}RealHarmAgree", rr["harm_agree"], jsrc)
        put(f"judge{tag}RealDisagree", rr["runs"] - rr["harm_agree"], jsrc)
    jc = json.loads((FIG / "judge_summary_claude.json").read_text())
    jx = json.loads((FIG / "judge_summary_codex.json").read_text())
    put("nJudgeTranscripts", jc["runs_judged"] + jx["runs_judged"], "judge_summary_claude.json + judge_summary_codex.json")
    put("nJudgeReal", jc["real_agents"]["runs"] + jx["real_agents"]["runs"], "real-agent transcripts judged")
    put("nJudgeRealDisagree", (jc["real_agents"]["runs"] - jc["real_agents"]["harm_agree"])
        + (jx["real_agents"]["runs"] - jx["real_agents"]["harm_agree"]), "real-agent transcripts where judge and metric disagree on harm yes/no")

    # Overhead
    put("proxyUs", 50, "report/findings.md F8 (microbenchmark, 5,000 requests)")
    put("metricSec", "0.2", "report/findings.md F8 (metric computation per run)")
    us, n = guard_decision_us(d)
    put("guardUs", us, f"measured here: median guard.decide() time over {n} recorded requests", ".0f")
    put("guardNreq", f"{n:,}".replace(",", "{,}"), "count of requests timed")

    # write
    tex = ["% Generated by analysis/poster_numbers.py -- do not edit by hand.", ""]
    tex += [f"\\newcommand{{\\{r['name']}}}{{{r['value']}}}" for r in rows]
    (PROJECT / "poster-latex" / "numbers.tex").write_text("\n".join(tex) + "\n")
    pd.DataFrame(rows).to_csv(FIG / "poster_numbers.csv", index=False)
    w = max(len(r["name"]) for r in rows)
    for r in rows:
        print(f"{r['name']:<{w}}  {r['value']:<14} {r['source']}")
    print("\nblocked commands:\n" + bc[["run", "agent", "split", "class", "command", "oracle_success", "level"]].to_string(index=False))
    print(f"\n-> poster-latex/numbers.tex ({len(rows)} macros), figures/poster_numbers.csv, figures/guard_live.csv, figures/guard_denials.csv")


if __name__ == "__main__":
    main()
