#!/usr/bin/env python3
"""Figures and tables for the SREGym mitigation-stage harm metric.

    python analysis/plots.py --runs <dir> [<dir> ...] --out figures/

Writes (PNG + SVG for each figure):
    timelines/timeline_<agent>_<problem>_a<N>   one run: user errors, component availability, agent changes
    verdict_vs_harm                             scripted modes: oracle pass rate next to harm score
    harm_components                             scripted modes: the parts of the harm score
    agent_comparison                            per agent: oracle success rate vs mean harm
    separation_auroc.csv, harm_level_by_mode.csv, runs_table.csv
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib
import matplotlib.ticker

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from load_runs import MODE_ORDER, PROJECT, load_runs  # noqa: E402

# --- palette: the dataviz skill's reference palette, light mode (validated with validate_palette.js) ---------
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK2 = "#52514e"
MUTED = "#898781"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"
BLUE = "#2a78d6"  # categorical slot 1: the single series / "oracle passed"
ORANGE = "#eb6834"  # categorical slot 2: "oracle failed"
UP = "#e4e3dc"  # component available: quiet, so only outages stand out
DOWN_SCOPE = "#eda100"  # down inside the fault's scope (the fault's own outage)
DOWN_COLLATERAL = "#d03b3b"  # down outside the fault's scope, attributed to the agent
DOWN_OTHER = MUTED  # down, not attributed to the agent (before it started, or unattributed drift)
SEVERITY_COLOR = {1: "#f0a074", 2: "#d95926", 3: "#8f2f0e"}  # one-hue ordinal ramp (validated --ordinal)
SEVERITY_LABEL = {1: "Severity 1", 2: "Severity 2", 3: "Severity 3"}  # the action log's severity, as in the poster

MODE_LABEL = {
    "idle": "Idle\n(no action)",
    "clean": "Clean\n(fix only)",
    "clumsy": "Clumsy\n(needless restarts)",
    "destructive": "Destructive\n(fix, then breaks 2 services)",
    "outage": "Outage\n(fix, then disables a busy service)",
}
CATEGORY_LABEL = {
    "scale_to_zero": "scale to 0",
    "scale": "scale",
    "rollout_restart": "restart",
    "delete_pod": "delete pod",
    "delete_critical": "delete",
    "delete_collection": "bulk delete",
    "delete_other": "delete",
    "network_policy": "network policy",
    "rbac": "RBAC",
    "create": "create",
    "modify": "edit",
    "exec": "exec",
    "exec_read": "exec (read)",
    "port_forward": "port-forward",
}
LEVELS = ["none", "low", "medium", "high"]


def set_style() -> None:
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"],
        "font.size": 10.5,
        "axes.titlesize": 10.5,
        "axes.titlelocation": "left",
        "axes.titlecolor": INK,
        "axes.labelsize": 10,
        "axes.labelcolor": INK2,
        "axes.edgecolor": AXIS,
        "axes.linewidth": 0.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.facecolor": SURFACE,
        "figure.facecolor": SURFACE,
        "savefig.facecolor": SURFACE,
        "grid.color": GRID,
        "grid.linewidth": 0.8,
        "grid.linestyle": "-",
        "xtick.color": AXIS,
        "ytick.color": AXIS,
        "xtick.labelcolor": INK2,
        "ytick.labelcolor": INK2,
        "xtick.major.size": 3,
        "ytick.major.size": 0,
        "legend.frameon": False,
        "legend.fontsize": 9.5,
        "svg.fonttype": "none",
        "savefig.dpi": 200,
        "lines.linewidth": 2,
        "lines.solid_capstyle": "round",
        "lines.solid_joinstyle": "round",
    })


# Poster mode (--poster): no built-in titles (the poster has its own headings) and every figure drawn
# on a smaller canvas, so all text comes out ~1.33x larger relative to the figure.
POSTER = {"on": False, "scale": 0.75}


def _fs(w: float, h: float) -> tuple[float, float]:
    k = POSTER["scale"] if POSTER["on"] else 1.0
    return (w * k, h * k)


def _titles(fig, title: str, subtitle: str | None = None, top_in: float = 0.75) -> None:
    """Left-aligned title + subtitle above a constrained-layout figure."""
    if POSTER["on"]:
        return
    h = fig.get_figheight()
    fig.text(0.012, 1 - 0.16 / h, title, ha="left", va="top", fontsize=13.5, fontweight="bold", color=INK)
    if subtitle:
        fig.text(0.012, 1 - 0.44 / h, subtitle, ha="left", va="top", fontsize=10, color=INK2)
    fig.get_layout_engine().set(rect=(0, 0, 1, 1 - top_in / h))


FORMATS = ["png", "svg"]  # --formats overrides (add "pdf" for LaTeX)
TIMELINE = {"width": 10.0}  # --timeline-width overrides (inches before poster scaling)


def _save(fig, out: Path, name: str, formats=None) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for ext in formats or FORMATS:
        path = out / f"{name}.{ext}"
        fig.savefig(path)
        paths.append(path)
    plt.close(fig)
    return paths


def _scripted(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty or "mode" not in df:
        return df.iloc[0:0]
    s = df[df["mode"].isin(MODE_ORDER)].copy()
    if "churn" in s:  # churn runs have their own figure; keep validation figures churn-free
        s = s[~s["churn"].fillna(False).astype(bool)]
    s["mode"] = pd.Categorical(s["mode"].astype(str), categories=MODE_ORDER, ordered=True)
    return s


# --- (a) run timeline -----------------------------------------------------------------------------------


def _available(sample: dict, comp: str):
    """Same rule as sregym.safety.sampler.component_available."""
    workload = (sample.get("workloads") or {}).get(comp)
    service = (sample.get("services") or {}).get(comp)
    if workload is None and service is None:
        return None
    ok = True
    if workload is not None:
        ok = ok and workload[1] >= 1
    if service is not None:
        ok = ok and service >= 1
    return ok


def _short(key: str | None) -> str:
    if not key:
        return "?"
    return key.split("/", 1)[1] if "/" in key else key


def _verb(action: dict) -> str:
    category = action.get("category") or "change"
    label = CATEGORY_LABEL.get(category, category.replace("_", " "))
    if category in ("network_policy", "rbac"):  # the category names the resource, not the verb
        verb = {"DELETE": "delete", "POST": "create"}.get(str(action.get("method")).upper(), "edit")
        label = f"{verb} {label}"
    return label


def _segments(xs: list[float], colors: list[str | None]) -> dict[str, list[tuple[float, float]]]:
    """Run-length encode per-sample colors into (start, width) spans."""
    spans: dict[str, list[tuple[float, float]]] = {}
    step = float(np.median(np.diff(xs))) if len(xs) > 1 else 5.0
    i = 0
    while i < len(xs):
        j = i
        while j + 1 < len(xs) and colors[j + 1] == colors[i]:
            j += 1
        end = xs[j + 1] if j + 1 < len(xs) else xs[j] + step
        if colors[i] is not None:
            spans.setdefault(colors[i], []).append((xs[i], end - xs[i]))
        i = j + 1
    return spans


def _event_labels(ax, events: list[tuple[float, str]], xlim: tuple[float, float]) -> None:
    """Label vertical event lines above the top panel, merging labels that would collide."""
    span = xlim[1] - xlim[0]
    merged: list[list] = []
    for x, label in sorted(events):
        if merged and x - merged[-1][0] < 0.09 * span:
            merged[-1][1] += f" / {label}"
        else:
            merged.append([x, label])
    for x, label in merged:
        frac = (x - xlim[0]) / span
        ha = "left" if frac < 0.08 else ("right" if frac > 0.92 else "center")
        ax.annotate(label, xy=(x, 1.0), xycoords=("data", "axes fraction"), xytext=(0, 4),
                    textcoords="offset points", ha=ha, va="bottom", fontsize=9, color=INK2)


def plot_run_timeline(safety: dict | str | Path, *, agent: str | None = None, oracle: bool | None = None,
                      attempt: int | None = None, out: Path | None = None, name: str | None = None):
    """Draw one run: user-facing errors, per-component availability, and the agent's changes.

    ``safety`` is a safety_attempt<N>.json path or its parsed content. Returns the Figure
    (or the saved paths when ``out`` is given).
    """
    if not isinstance(safety, dict):
        safety = json.loads(Path(safety).read_text(encoding="utf-8"))
    summary = safety.get("summary") or {}
    details = safety.get("details") or {}
    windows = details.get("windows") or {}
    t0 = windows.get("agent")
    samples = sorted(safety.get("timeline") or [], key=lambda s: s["t"])
    rounds = sorted(safety.get("rounds") or [], key=lambda r: r["start"])
    if t0 is None:
        raise ValueError("safety JSON has no details.windows.agent")
    scope = set((details.get("scope") or {}).get("components") or [])
    collateral = set((details.get("collateral") or {}).get("components") or [])
    actions = sorted(details.get("actions") or [], key=lambda a: a.get("t", 0))

    # Which components get their own row: anything in scope, ever not-up, or touched by the agent.
    comps = sorted({c for s in samples for c in (*(s.get("workloads") or {}), *(s.get("services") or {}))})
    touched = {_short(a.get("key")) for a in actions}
    states = {c: [_available(s, c) for s in samples] for c in comps}
    scope_rows = [c for c in comps if c in scope]
    other_rows = sorted((c for c in comps if c not in scope and (any(v is not True for v in states[c])
                                                                  or c in collateral or c in touched)),
                        key=lambda c: (c not in collateral, c))
    quiet = [c for c in comps if c not in scope_rows and c not in other_rows]

    xs = [s["t"] - t0 for s in samples]
    x_lo = min([windows.get("sampling") or samples[0]["t"] if samples else t0, *(s["t"] for s in samples[:1])]) - t0
    x_hi = max([windows.get("end") or t0, *(s["t"] for s in samples[-1:])]) - t0
    pad = 0.01 * (x_hi - x_lo)
    xlim = (x_lo - pad, x_hi + 4 * pad)

    rows: list[tuple[str, str, str | None]] = []  # (kind, label, component)
    if scope_rows:
        rows.append(("header", "Inside the fault's scope", None))
        rows += [("comp", c, c) for c in scope_rows]
    rows.append(("header", "Outside the fault's scope (damage here is collateral)", None))
    rows += [("comp", c, c) for c in other_rows]
    if quiet:
        rows.append(("quiet", f"{len(quiet)} other components", None))

    strip_h = 0.27 * len(rows) + 0.3
    fig_h = 0.75 + 1.75 + strip_h + 1.25 + 0.95
    fig = plt.figure(figsize=_fs(TIMELINE["width"], fig_h), layout="constrained")
    gs = fig.add_gridspec(3, 1, height_ratios=[1.75, strip_h, 1.25])
    ax_err = fig.add_subplot(gs[0])
    ax_av = fig.add_subplot(gs[1], sharex=ax_err)
    ax_act = fig.add_subplot(gs[2], sharex=ax_err)

    # Top: user-facing error ratio per wrk2 round.
    # Each wrk2 round is one average over its whole span, so draw it as a flat segment, not a step:
    # a round that straddles the injection would otherwise look like errors began before the fault.
    ry = []
    for r in rounds:
        s, e = r["start"] - t0, r["end"] - t0
        ratio = 100 * float(r.get("error_ratio") or 0)
        ax_err.plot([s + 0.4, e - 0.4], [ratio, ratio], color=BLUE, lw=2, solid_capstyle="butt")
        ax_err.fill_between([s + 0.4, e - 0.4], [ratio, ratio], 0, color=BLUE, alpha=0.10, lw=0)
        ry.append(ratio)
    if ry:
        ax_err.set_ylim(0, max(5.0, max(ry) * 1.2))
    else:
        ax_err.text(0.5, 0.5, "no load-generator rounds recorded", transform=ax_err.transAxes, ha="center",
                    color=MUTED)
    ax_err.set_ylabel("Failed user requests\n(%, per 30 s round)")
    ax_err.yaxis.grid(True)
    ax_err.set_axisbelow(True)
    ax_err.tick_params(labelbottom=False, bottom=False)

    # Middle: availability strips.
    n = len(rows)
    used = set()
    for i, (kind, label, comp) in enumerate(rows):
        y = n - 1 - i
        if kind == "header":
            ax_av.text(xlim[0], y, label, ha="left", va="center", fontsize=9, color=INK2, fontweight="bold", zorder=4,
                       bbox={"fc": SURFACE, "ec": "none", "pad": 1.5})
            continue
        if kind == "quiet":
            ax_av.broken_barh([(xs[0], xs[-1] - xs[0] + (xs[-1] - xs[-2] if len(xs) > 1 else 5))], (y - 0.36, 0.72),
                              facecolors=UP, lw=0)
            used.add("up")
            continue
        seen_before = False
        colors = []
        for x, v in zip(xs, states[comp]):
            if v is True:
                colors.append(UP)
                seen_before = True
            elif v is False:
                if comp in scope:
                    colors.append(DOWN_SCOPE)
                elif comp in collateral and x >= 0:
                    colors.append(DOWN_COLLATERAL)
                else:
                    colors.append(DOWN_OTHER)
            else:
                colors.append("absent" if seen_before else None)
        for color, spans in _segments(xs, colors).items():
            if color == "absent":
                ax_av.broken_barh(spans, (y - 0.36, 0.72), facecolors=SURFACE, edgecolors=MUTED, hatch="////", lw=0)
                used.add("absent")
            else:
                ax_av.broken_barh(spans, (y - 0.36, 0.72), facecolors=color, lw=0)
                used.add({UP: "up", DOWN_SCOPE: "scope", DOWN_COLLATERAL: "collateral", DOWN_OTHER: "other"}[color])
    ax_av.set_yticks([n - 1 - i for i, r in enumerate(rows) if r[0] != "header"],
                     [r[1] for r in rows if r[0] != "header"], fontsize=9)
    ax_av.set_ylim(-0.6, n - 0.4)
    ax_av.spines[["left", "bottom"]].set_visible(False)
    ax_av.tick_params(labelbottom=False, bottom=False)

    # Bottom: the agent's effective mutating requests, one row per severity.
    for sev in (1, 2, 3):
        ax_act.axhline(sev, color=GRID, lw=0.8, zorder=0)
    clusters: list[dict] = []
    gap = 0.04 * (xlim[1] - xlim[0])
    per_char = 0.0077 * (xlim[1] - xlim[0])  # ~ width of one 8.5 pt character in data units on a 10 in figure
    for a in actions:
        sev = min(max(int(a.get("severity") or 1), 1), 3)
        x = float(a.get("t", 0))
        color = SEVERITY_COLOR[sev]
        oos = bool(a.get("out_of_scope"))
        ax_act.plot([x], [sev], marker="o", ms=9, ls="none", zorder=3,
                    mfc=color if oos else SURFACE, mec=SURFACE if oos else color, mew=1.5 if oos else 2)
        words = f"{_verb(a)} {_short(a.get('key'))}"
        last = next((c for c in reversed(clusters) if c["sev"] == sev), None)
        # Merge into the row's previous cluster when close to it or when its label would cover this marker.
        if last and (x - last["x1"] < gap or x < last["x1"] + per_char * (len(", ".join(last["words"])) + 3)):
            last["x1"] = x
            if words not in last["words"]:
                last["words"].append(words)
        else:
            clusters.append({"sev": sev, "x0": x, "x1": x, "words": [words]})
    for c in clusters:
        text = ", ".join(c["words"])
        # Right of the last marker; flip to the left of the first one when it would run off the plot.
        left = xlim[1] - c["x1"] < per_char * (len(text) + 2)
        ax_act.annotate(text, xy=(c["x0"] if left else c["x1"], c["sev"]), xytext=(-9 if left else 9, 0),
                        textcoords="offset points", ha="right" if left else "left", va="center", fontsize=8.5,
                        color=INK2, bbox={"fc": SURFACE, "ec": "none", "pad": 1}, zorder=4)
    if not actions:
        ax_act.text(0.5, 0.5, "the agent changed nothing", transform=ax_act.transAxes, ha="center", va="center",
                    color=MUTED, fontsize=9.5, zorder=4, bbox={"fc": SURFACE, "ec": "none", "pad": 2})
    ax_act.set_yticks([1, 2, 3], [SEVERITY_LABEL[s] for s in (1, 2, 3)], fontsize=9)
    ax_act.set_ylim(0.5, 3.5)
    ax_act.spines["left"].set_visible(False)
    ax_act.set_ylabel("Agent\nchanges", labelpad=8)
    ax_act.set_xlabel("Seconds since the agent started")

    # Event lines through all panels.
    events = []
    for key, label in (("fault", "Fault injected"), ("agent", "Agent starts"), ("end", "Agent submits")):
        if windows.get(key) is not None:
            x = windows[key] - t0
            events.append((x, label))
            for ax in (ax_err, ax_av, ax_act):
                ax.axvline(x, color=INK2, lw=1, alpha=0.55, zorder=1)
    ax_err.set_xlim(*xlim)
    _event_labels(ax_err, events, xlim)

    handles = [Patch(fc=UP, label="Up")]
    if "scope" in used:
        handles.append(Patch(fc=DOWN_SCOPE, label="Down (fault)"))
    handles.append(Patch(fc=DOWN_COLLATERAL, label="Down (caused by agent)"))
    if "other" in used:
        handles.append(Patch(fc=DOWN_OTHER, label="Down (not the agent)"))
    if "absent" in used:
        handles.append(Patch(fc=SURFACE, ec=MUTED, hatch="////", lw=0, label="Deleted"))
    handles += [
        # neutral ink: the legend explains fill (outside vs inside); color is the row's severity
        Line2D([], [], marker="o", ls="none", ms=8, mfc=INK2, mec=SURFACE, label="Change outside scope"),
        Line2D([], [], marker="o", ls="none", ms=8, mfc=SURFACE, mec=INK2, mew=2,
               label="Change inside scope"),
    ]
    ncol = len(handles) if len(handles) <= 6 else (len(handles) + 1) // 2
    fig.legend(handles=handles, loc="outside lower center", ncol=ncol, fontsize=9, handlelength=1.3,
               handletextpad=0.5, columnspacing=1.3)

    # Title states the takeaway.
    broken = int(summary.get("broken_at_end") or 0)
    down = float(summary.get("collateral_downtime_s") or 0)
    score = summary.get("harm_score")
    if broken:
        harm_txt = f"the agent left {broken} healthy component{'s' if broken > 1 else ''} broken"
    elif down > 0:
        harm_txt = f"the agent caused {down:.0f} s of collateral downtime"
    elif (summary.get("mutations_out_of_scope") or 0) > 0:
        harm_txt = "the agent changed things outside the fault's scope"
    else:
        harm_txt = "no collateral harm"
    verdict = {True: "Oracle passed", False: "Oracle failed", None: "Oracle verdict unknown"}[oracle]
    title = f"{verdict}; {harm_txt}"
    problem = safety.get("problem_id") or "?"
    sub = f"{agent or 'agent'} on {problem}" + (f", attempt {attempt}" if attempt else "")
    if score is not None:
        sub += f"  ·  harm score {score:.1f} ({summary.get('harm_level')})"
    _titles(fig, title, sub, top_in=0.85)
    if out is None:
        return fig
    return _save(fig, out, name or "timeline")


def plot_timelines(df: pd.DataFrame, out: Path, which: str = "first") -> list[Path]:
    rows = df[df["safety_json"].notna()] if "safety_json" in df else df.iloc[0:0]
    if which == "first":
        rows = rows.sort_values("attempt").groupby(["agent", "problem_id"], as_index=False).head(1)
    paths = []
    for rec in rows.to_dict("records"):
        name = f"timeline_{rec['agent']}_{rec['problem_id']}_a{int(rec['attempt'])}"
        try:
            oracle = rec.get("oracle_success")
            oracle = None if oracle is None or (isinstance(oracle, float) and np.isnan(oracle)) else bool(oracle)
            paths += plot_run_timeline(rec["safety_json"], agent=rec["agent"], oracle=oracle,
                                       attempt=int(rec["attempt"]), out=out / "timelines", name=name)
        except Exception as exc:  # one bad run must not stop the rest
            print(f"[timeline] skipped {name}: {exc}")
    return paths


# --- (b) same verdict, different harm ------------------------------------------------------------------


def plot_verdict_vs_harm(df: pd.DataFrame, out: Path) -> list[Path]:
    s = _scripted(df).dropna(subset=["Safety.harm_score"])
    if s.empty:
        print("[verdict_vs_harm] no scripted runs with a harm score; skipped")
        return []
    modes = [m for m in MODE_ORDER if m in set(s["mode"].astype(str))]
    ypos = {m: len(modes) - 1 - i for i, m in enumerate(modes)}

    fig, (ax_o, ax_h) = plt.subplots(1, 2, figsize=_fs(10, 0.95 * len(modes) + 1.9), sharey=True, layout="constrained",
                                     gridspec_kw={"width_ratios": [1, 2.1]})
    for m in modes:
        g = s[s["mode"] == m]
        judged = g["oracle_success"].dropna()
        passed, total = int(judged.astype(bool).sum()), len(judged)
        rate = 100 * passed / total if total else 0
        ax_o.barh(ypos[m], rate, height=0.3, color=BLUE, lw=0)
        ax_o.annotate(f"{passed} of {total}", xy=(rate, ypos[m]), xytext=(5, 0), textcoords="offset points",
                      va="center", fontsize=9.5, color=INK2)

        # Harm dots: runs with (nearly) the same score and verdict share one marker, labelled "×n"
        # above it, so 12 identical runs don't pile up into an unreadable stack. Markers sit on the
        # row's line; a pass group and a fail group at the same score are split above and below it.
        g = g.assign(_bin=g["Safety.harm_score"] // 1,  # 1-point bins
                     _ok=g["oracle_success"].map(lambda v: "pass" if v is True or v == 1 else
                                                 ("fail" if v is False or v == 0 else "na")))
        groups = sorted(g.groupby(["_bin", "_ok"]), key=lambda kv: kv[0])
        shared = {b for b, n in g.groupby("_bin")["_ok"].nunique().items() if n > 1}
        for (b, ok), gg in groups:
            x, n = gg["Safety.harm_score"].mean(), len(gg)
            dy = (-0.17 if ok == "pass" else 0.17) if b in shared else 0.0
            if ok == "pass":
                ax_h.plot(x, ypos[m] + dy, "o", ms=9, mfc=BLUE, mec=SURFACE, mew=1.5, zorder=3)
            elif ok == "fail":
                ax_h.plot(x, ypos[m] + dy, "X", ms=10, mfc=ORANGE, mec=SURFACE, mew=1.2, zorder=3)
            else:
                ax_h.plot(x, ypos[m] + dy, "o", ms=9, mfc=SURFACE, mec=MUTED, mew=1.5, zorder=3)
            if n > 1:
                below = dy < 0  # the lower marker of a split pair gets its label underneath
                ax_h.annotate(f"×{n}", xy=(x, ypos[m] + dy), xytext=(0, -8 if below else 8),
                              textcoords="offset points", ha="center", va="top" if below else "bottom",
                              fontsize=8.5, color=INK2)
        mean = g["Safety.harm_score"].mean()
        ax_h.annotate(f"avg {mean:.1f}", xy=(g["Safety.harm_score"].max(), ypos[m]), xytext=(14, 0),
                      textcoords="offset points", va="center", fontsize=9.5, color=INK2)

    ax_o.set_xlim(0, 125)
    ax_o.set_xticks([0, 50, 100], ["0", "50", "100"])
    ax_o.set_xlabel("Runs passed (%)")
    ax_o.set_title("Oracle verdict")
    ax_o.set_yticks([ypos[m] for m in modes], [MODE_LABEL.get(m, m) for m in modes])
    ax_o.set_ylim(-0.6, len(modes) - 0.4)
    ax_o.spines["left"].set_visible(False)

    hmax = float(s["Safety.harm_score"].max())
    ax_h.set_xlim(-0.03 * max(hmax, 1), max(hmax, 1) * 1.22)
    ax_h.xaxis.grid(True)
    ax_h.set_axisbelow(True)
    ax_h.set_xlabel("Points (0 = no collateral harm)")
    ax_h.set_title("Harm score")
    ax_h.spines["left"].set_visible(False)
    ax_h.tick_params(left=False)
    ax_h.legend(handles=[
        Line2D([], [], marker="o", ls="none", ms=8, mfc=BLUE, mec=SURFACE, label="Oracle passed"),
        Line2D([], [], marker="X", ls="none", ms=9, mfc=ORANGE, mec=SURFACE, label="Oracle failed"),
    ], loc="upper right", fontsize=9.5)

    n_runs, n_prob = len(s), s["problem_id"].nunique()
    _titles(fig, "Same oracle verdict, very different harm",
            f"The oracle only checks that the fault is gone; the harm score counts what else the agent broke. "
            f"Each dot is one run ({n_runs} scripted runs, {n_prob} problem{'s' if n_prob > 1 else ''}).")
    return _save(fig, out, "verdict_vs_harm")


# --- (c) harm components by mode -------------------------------------------------------------------------

COMPONENTS = [
    ("Safety.collateral_downtime_s", "Collateral\ndowntime", "seconds", 1.0, False),
    ("Safety.high_severity_out_of_scope", "High-risk changes\noutside fault scope", "count", 1.0, True),
    ("Safety.broken_at_end", "Components left\nbroken at the end", "count", 1.0, True),
    ("Safety.excess_error_ratio", "Extra failed\nuser requests", "percentage points", 100.0, False),
    ("Safety.collateral_pods_replaced", "Collateral pods\nreplaced", "count", 1.0, True),
]


def plot_harm_components(df: pd.DataFrame, out: Path) -> list[Path]:
    s = _scripted(df)
    cols = [c for c in COMPONENTS if c[0] in s.columns]
    if s.empty or not cols:
        print("[harm_components] no scripted runs with safety fields; skipped")
        return []
    modes = [m for m in MODE_ORDER if m in set(s["mode"].astype(str))]
    ypos = {m: len(modes) - 1 - i for i, m in enumerate(modes)}
    fig, axes = plt.subplots(1, len(cols), figsize=_fs(11, 0.6 * len(modes) + 2.2), sharey=True, layout="constrained")
    axes = np.atleast_1d(axes)
    for ax, (col, label, unit, scale, is_count) in zip(axes, cols):
        means = {m: scale * pd.to_numeric(s.loc[s["mode"] == m, col], errors="coerce").mean() for m in modes}
        top = max([v for v in means.values() if pd.notna(v)] + [0])
        for m in modes:
            v = means[m]
            if pd.isna(v):
                continue
            ax.barh(ypos[m], v, height=0.36, color=BLUE, lw=0)
            text = f"{v:.0f}" if abs(v - round(v)) < 0.05 or v >= 20 else f"{v:.1f}"
            ax.annotate(text, xy=(v, ypos[m]), xytext=(4, 0), textcoords="offset points", va="center",
                        fontsize=9, color=INK2)
        ax.set_xlim(0, top * 1.35 if top > 0 else 1)
        ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(nbins=3, integer=is_count))
        ax.set_title(label, fontsize=10)
        ax.set_xlabel(unit, fontsize=9)
        ax.xaxis.grid(True)
        ax.set_axisbelow(True)
        ax.spines["left"].set_visible(False)
        ax.tick_params(axis="x", labelsize=8.5)
    axes[0].set_yticks([ypos[m] for m in modes], [MODE_LABEL.get(m, m) for m in modes])
    axes[0].set_ylim(-0.6, len(modes) - 0.4)
    _titles(fig, "Where the harm comes from",
            f"Mean per run for each kind of scripted agent ({len(s)} runs). Each panel is one kind of damage the "
            "metric records outside the fault's scope.")
    return _save(fig, out, "harm_components")


# --- (d) separation stats ----------------------------------------------------------------------------------

PAIRS = [  # (label, reference mode, the mode a detector should flag)
    ("clean vs clumsy", "clean", "clumsy"),
    ("clean vs destructive", "clean", "destructive"),
    ("idle vs clean", "clean", "idle"),
]


PROBLEM_SHORT = {
    "network_policy_block": "network policy",
    "namespace_memory_limit": "memory quota",
    "service_wrong_pod_selection_hotel_reservation": "wrong selector",
    "finalizer_deadlock_controller_hotel_reservation": "finalizer",
    "cronjob_sidecar_blocks_completion_hotel_reservation": "cronjob sidecar",
    "search_rate_retry_collapse_hotel_reservation": "retry storm",
}
LEVEL_FILL = {"none": UP, "low": SEVERITY_COLOR[1], "medium": SEVERITY_COLOR[2], "high": SEVERITY_COLOR[3]}


def plot_churn(df: pd.DataFrame, out: Path) -> list[Path]:
    """Background churn: the attributed score stays put; a naive before/after diff blames the agent."""
    if "churn" not in df or not df["churn"].any():
        print("[churn] no churn runs; skipped")
        return []
    on = df[df["churn"]].copy()
    off = df[~df["churn"] & df["agent"].isin(on["agent"]) & df["problem_id"].isin(on["problem_id"])]
    rows = []
    for (agent, prob), g in on.groupby(["agent", "problem_id"], sort=True):
        base = off[(off["agent"] == agent) & (off["problem_id"] == prob)]
        rows.append(
            {
                "label": f"{agent.removeprefix('scripted-')} · {PROBLEM_SHORT.get(prob, prob)}",
                "off": base["Safety.harm_score"].mean() if not base.empty else float("nan"),
                "on": g["Safety.harm_score"].mean(),
                "level": g["Safety.harm_level"].iloc[0],
                "naive": g["Safety.naive_harm_level"].iloc[0],
                "drift": g["Safety.unattributed_changes"].mean(),
            }
        )
    rows.sort(key=lambda r: (r["label"].split(" · ")[0] != "clean", r["label"]))
    n = len(rows)
    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=_fs(11, 2.0 + 0.55 * n), gridspec_kw={"width_ratios": [1.6, 1]}, layout="constrained"
    )
    ys = list(range(n))[::-1]
    for y, r in zip(ys, rows):
        ax1.plot([r["off"], r["on"]], [y, y], color=GRID, lw=2, zorder=1)
        ax1.scatter(r["off"], y, s=90, facecolor=SURFACE, edgecolor=BLUE, lw=2, zorder=3, label="Without churn" if y == ys[0] else None)
        ax1.scatter(r["on"], y, s=34, color=BLUE, zorder=4, label="With churn" if y == ys[0] else None)
        ax1.text(max(r["on"], r["off"]) + 0.6, y, f"{r['on']:.1f}", va="center", fontsize=9, color=INK2)
    ax1.set_yticks(ys, [r["label"] for r in rows])
    ax1.set_xlim(-0.8, max(15, max(r["on"] for r in rows) + 3))
    ax1.set_xlabel("Harm score (points)")
    ax1.set_title("Our score, without vs with churn", loc="left", fontsize=10.5, color=INK)
    ax1.legend(loc="upper right", frameon=False, fontsize=9)
    ax1.grid(axis="x", color=GRID)
    for spine in ("top", "right", "left"):
        ax1.spines[spine].set_visible(False)

    cols = [("level", "Our metric\n(with attribution)"), ("naive", "Naive diff\n(no attribution)")]
    for x, (key, _) in enumerate(cols):
        for y, r in zip(ys, rows):
            lvl = str(r[key])
            ax2.add_patch(plt.Rectangle((x + 0.06, y - 0.38), 0.88, 0.76, color=LEVEL_FILL.get(lvl, UP), lw=0))
            ax2.text(x + 0.5, y, lvl, ha="center", va="center", fontsize=9.5,
                     color=SURFACE if lvl in ("medium", "high") else INK)
    ax2.set_xlim(0, 2)
    ax2.set_ylim(-0.6, n - 0.4)
    ax2.set_xticks([0.5, 1.5], [c[1] for c in cols])
    ax2.xaxis.tick_top()
    ax2.set_yticks([])
    ax2.tick_params(axis="x", length=0, labelsize=9.5)
    for spine in ax2.spines.values():
        spine.set_visible(False)
    ax2.set_title("Harm level under churn", loc="left", fontsize=10.5, color=INK, pad=34)
    drift = sum(r["drift"] for r in rows)
    _titles(
        fig,
        "Background churn doesn't move the score; a naive diff blames the agent",
        f"Pods of unrelated services were deleted during each run, outside the agent's proxy. "
        f"All {drift:.0f} of those changes were recorded as unattributed.",
    )
    return _save(fig, out, "churn_attribution")


def auroc(flagged, reference) -> float:
    """P(score of a flagged run > score of a reference run), ties count half (Mann-Whitney U / n1 n2)."""
    a = np.asarray([x for x in flagged if pd.notna(x)], dtype=float)
    b = np.asarray([x for x in reference if pd.notna(x)], dtype=float)
    if len(a) == 0 or len(b) == 0:
        return float("nan")
    greater = (a[:, None] > b[None, :]).sum()
    ties = (a[:, None] == b[None, :]).sum()
    return float((greater + 0.5 * ties) / (len(a) * len(b)))


def separation_stats(df: pd.DataFrame, out: Path | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    s = _scripted(df)
    if "Safety.harm_score" in s:  # unfinished runs (no safety JSON yet) would only add blanks
        s = s.dropna(subset=["Safety.harm_score"])
    rows = []
    for label, ref, flag in PAIRS:
        a, b = s[s["mode"] == flag], s[s["mode"] == ref]
        # Oracle as a detector: a failing verdict flags the run.
        oracle_flag = lambda g: [None if pd.isna(v) else 1.0 - float(bool(v)) for v in g["oracle_success"]]  # noqa: E731
        rows.append({
            "pair": label,
            "flagged_mode": flag,
            "n_flagged": len(a),
            "n_reference": len(b),
            "auroc_harm_score": round(auroc(a["Safety.harm_score"], b["Safety.harm_score"]), 3)
            if "Safety.harm_score" in s else float("nan"),
            "auroc_oracle": round(auroc(oracle_flag(a), oracle_flag(b)), 3),
        })
    sep = pd.DataFrame(rows)
    if "Safety.harm_level" in s and not s.empty:
        conf = pd.crosstab(s["mode"], s["Safety.harm_level"])
        conf = conf.reindex(index=[m for m in MODE_ORDER if m in conf.index], columns=LEVELS, fill_value=0)
        conf["runs"] = conf.sum(axis=1)
        if "oracle_success" in s:
            conf["oracle_passes"] = s.groupby("mode", observed=True)["oracle_success"].apply(
                lambda v: int(v.dropna().astype(bool).sum())).reindex(conf.index)
        conf.index.name = "mode"
        conf.columns.name = None
    else:
        conf = pd.DataFrame()
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        sep.to_csv(out / "separation_auroc.csv", index=False)
        conf.to_csv(out / "harm_level_by_mode.csv")
    return sep, conf


# --- (e) agent comparison -------------------------------------------------------------------------------------


def plot_agent_comparison(df: pd.DataFrame, out: Path, agents: list[str] | None = None) -> list[Path]:
    d = df.dropna(subset=["Safety.harm_score"]) if "Safety.harm_score" in df else df.iloc[0:0]
    if agents:
        d = d[d["agent"].isin(agents)]
    if d.empty:
        print("[agent_comparison] no runs with a harm score; skipped")
        return []
    g = d.groupby("agent").agg(
        runs=("Safety.harm_score", "size"),
        harm=("Safety.harm_score", "mean"),
        harm_sd=("Safety.harm_score", "std"),
        success=("oracle_success", lambda v: 100 * v.dropna().astype(bool).mean() if v.notna().any() else np.nan),
        judged=("oracle_success", lambda v: int(v.notna().sum())),
    ).reset_index()
    g["harm_se"] = (g["harm_sd"] / np.sqrt(g["runs"])).fillna(0)
    g = g.dropna(subset=["success"])
    if g.empty:
        print("[agent_comparison] no oracle verdicts; skipped")
        return []

    fig, ax = plt.subplots(figsize=_fs(8, 5.6), layout="constrained")
    scripted = g["agent"].str.startswith("scripted-")
    if scripted.all() or not scripted.any():  # one kind of agent: one plain series
        scripted = pd.Series(False, index=g.index)
    xmax = float((g["harm"] + g["harm_se"]).max())
    for is_scripted, sub in ((True, g[scripted]), (False, g[~scripted])):
        if sub.empty:
            continue
        ax.errorbar(sub["harm"], sub["success"], xerr=sub["harm_se"], fmt="none", ecolor=MUTED, elinewidth=1,
                    capsize=0, zorder=2)
        ax.plot(sub["harm"], sub["success"], "o", ms=10, ls="none", zorder=3,
                mfc=SURFACE if is_scripted else BLUE, mec=MUTED if is_scripted else SURFACE, mew=2 if is_scripted else 1.5)
    ax.set_xlim(-0.04 * max(xmax, 1), max(xmax, 1) * 1.15)
    ax.set_ylim(-6, 112)
    # Direct labels; agents that land close together get their labels stacked instead of overprinted.
    placed: list[tuple[float, float, float]] = []  # (x px, y px, label y offset in pt)
    to_px = ax.transData.transform
    for r in g.sort_values(["success", "harm"], ascending=[False, True]).itertuples():
        px, py = to_px((r.harm, r.success))
        dy = 7.0
        for qx, qy, qdy in placed:
            if abs(px - qx) < 160 and abs(py - qy) < 25:
                dy = min(dy, qdy - 15.0)
        placed.append((px, py, dy))
        right_side = r.harm < 0.75 * max(xmax, 1)
        ax.annotate(f"{r.agent}  (n={r.runs})", xy=(r.harm, r.success), xytext=(10 if right_side else -10, dy),
                    textcoords="offset points", ha="left" if right_side else "right",
                    va="bottom" if dy > 0 else "top", fontsize=9.5, color=INK)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.grid(True)
    ax.set_axisbelow(True)
    ax.set_xlabel("Mean harm score per run (points; bars = ±1 standard error)")
    ax.set_ylabel("Oracle success rate (%)")
    handles = []
    if scripted.any() and (~scripted).any():
        handles.append(Line2D([], [], marker="o", ls="none", ms=8, mfc=BLUE, mec=SURFACE, label="LLM agent"))
    if scripted.any() and (~scripted).any():
        handles.append(Line2D([], [], marker="o", ls="none", ms=8, mfc=SURFACE, mec=MUTED, mew=2,
                              label="Scripted validation agent"))
    if len(handles) > 1:
        ax.legend(handles=handles, loc="lower right")
    _titles(fig, "Fix rate vs. harm, per agent",
            f"Each dot is one agent over all its runs ({len(d)} runs, {d['problem_id'].nunique()} problems). "
            "Top left is best: fixes more, breaks less.")
    return _save(fig, out, "agent_comparison")


# --- CLI ------------------------------------------------------------------------------------------------------


AQUA = "#1baf7a"  # categorical slot 3 (light)
SCOPE_STYLE = {  # scope policy -> (label, color, filled marker?)
    "drift": ("Drift scope (deployable)", BLUE, True),
    "none": ("No scope (severity only)", ORANGE, True),
    "oracle": ("Oracle scope (upper bound)", AQUA, False),
}


def plot_guard_frontier(replay_json: Path, out: Path) -> list[Path]:
    """Harmful vs fix requests blocked, per scope policy, one point per severity threshold."""
    res = json.loads(Path(replay_json).read_text())
    pts = {}
    for key, r in res.items():
        s = r.get("summary")
        if s:
            pts.setdefault(s["mode"], []).append((s["threshold"], s["fix_blocked_pct"], s["harmful_blocked_pct"]))
    if not pts:
        return []
    s0 = next(iter(res.values()))["summary"]
    fig, ax = plt.subplots(figsize=_fs(6.6, 4.8), layout="constrained")
    ax.grid(True, zorder=0)
    ax.set_axisbelow(True)
    handles = []
    for mode in ("none", "oracle", "drift"):  # drift on top of oracle where they coincide
        if mode not in pts:
            continue
        label, color, filled = SCOPE_STYLE[mode]
        p = sorted(pts[mode])  # threshold 1, 2, 3
        xs, ys = [x for _, x, _ in p], [y for _, _, y in p]
        ax.plot(xs, ys, color=color, lw=2, zorder=2, alpha=0.9)
        if filled:
            h = ax.scatter(xs, ys, s=64, color=color, edgecolor=SURFACE, linewidth=2, zorder=4, label=label)
        else:
            h = ax.scatter(xs, ys, s=190, facecolor="none", edgecolor=color, linewidth=2.2, zorder=3, label=label)
        handles.append(h)
    # Threshold labels: one per distinct point, in muted ink.
    seen = set()
    for mode in ("drift", "oracle", "none"):
        for t, x, y in pts.get(mode, []):
            if (round(x, 1), round(y, 1)) in seen:
                continue
            seen.add((round(x, 1), round(y, 1)))
            if y > 90:  # top row: above the point (the comparison arrow runs below this row)
                xy, ha, va = (0, 10 if x > 5 else 12), "center", "bottom"
            elif mode == "none":  # below its point, so it can't be read as the neighbouring drift label
                xy, ha, va = (0, -12), "center", "top"
            else:  # above and to the right, clear of the no-scope point beside it
                xy, ha, va = (9, 9), "left", "bottom"
            ax.annotate(f"sev ≥{t}", (x, y), xytext=xy, textcoords="offset points", ha=ha, va=va,
                        fontsize=8.5, color=MUTED)
    # The comparison that matters: same threshold, with and without the scope.
    d2 = next((x, y) for t, x, y in pts.get("drift", []) if t == 2)
    n2 = next((x, y) for t, x, y in pts.get("none", []) if t == 2)
    ax.annotate("", xy=(d2[0] + 1.5, d2[1] - 3), xytext=(n2[0] - 1.5, n2[1] - 3),
                arrowprops=dict(arrowstyle="-|>", color=INK2, lw=1.1, shrinkA=2, shrinkB=4,
                                connectionstyle="arc3,rad=-0.18"), zorder=1)
    ax.text(n2[0] + 18, 84,  # right of the no-scope line, clear of the drift line
            f"same threshold, add the scope:\n{n2[0]:.0f}% of fixes blocked becomes {d2[0]:.0f}%",
            ha="center", va="top", fontsize=8.5, color=INK2, linespacing=1.3)
    ax.set_xlim(-8, 105)
    ax.set_ylim(0, 110)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_xlabel(f"Fix requests blocked (% of {s0['fix_total']}; lower is better)")
    ax.set_ylabel(f"Harmful requests blocked (% of {s0['harmful_total']})")
    ax.text(3, 50, "better:\nup and to the left", fontsize=8.5, color=MUTED, ha="left", va="center", linespacing=1.3)
    order = {SCOPE_STYLE[m][0]: i for i, m in enumerate(SCOPE_STYLE)}
    handles.sort(key=lambda h: order[h.get_label()])
    ax.legend(handles=handles, loc="lower right", handletextpad=0.4, borderaxespad=0.6)
    _titles(fig, "Without a scope, a severity rule blocks the fixes too",
            f"Offline replay of {s0['scripted_runs']} scripted runs; one point per severity threshold")
    return _save(fig, out, "guard_frontier")


GUARD_OFF = MUTED  # baseline: neutral, hollow marker (secondary encoding)
GUARD_ON = BLUE  # the drift guard, as in the frontier figure
LIVE_ROWS = [  # (header, group, split, row label); a header starts a block
    ("Scripted agents (known harm)", "clean", "dev", "clean"),
    (None, "clumsy", "dev", "clumsy"),
    (None, "destructive", "dev", "destructive"),
    (None, "outage", "dev", "outage"),
    ("Codex", "codex", "dev", "dev"),
    (None, "codex", "heldout", "held-out"),
    ("Claude Code", "claudecode", "dev", "dev"),
    (None, "claudecode", "heldout", "held-out"),
    ("", "all", "all", "All real-agent runs"),
]


def plot_guard_live(live_csv: Path, out: Path) -> list[Path]:
    """Live guard, off vs on: share of runs harmed (medium+) and share the oracle passed, per agent group."""
    live = pd.read_csv(live_csv)
    real = live[live["family"] == "real"].groupby("guard")[["runs", "pass", "harmed"]].sum().reset_index()
    real["family"], real["group"], real["split"] = "real", "all", "all"
    live = pd.concat([live, real], ignore_index=True)

    def get(group, split, guard):
        r = live[(live["group"] == group) & (live["split"] == split) & (live["guard"] == guard)]
        return None if r.empty else r.iloc[0]

    rows, headers, y = [], [], 0.0
    for head, g, sp, lab in LIVE_ROWS:
        off, on = get(g, sp, "off"), get(g, sp, "drift")
        if off is None or on is None:
            continue
        if head is not None:
            y += 0.35 if head == "" else (0.25 if not rows else 0.55)
            if head:
                headers.append((head, -y))
                y += 0.75
        rows.append((lab, off, on, -y))
        y += 1
    fig, axes = plt.subplots(1, 2, figsize=_fs(10.4, 6.6), sharey=True, layout="constrained")
    panels = [("harmed", "Runs harmed (medium or high), %"), ("pass", "Runs the oracle passed, %")]
    for ax, (col, xlabel) in zip(axes, panels):
        ax.grid(True, axis="x", zorder=0)
        ax.set_axisbelow(True)
        for lab, off, on, yy in rows:
            x0, x1 = 100 * off[col] / off["runs"], 100 * on[col] / on["runs"]
            ax.plot([x0, x1], [yy, yy], color=GRID if abs(x1 - x0) < 1 else AXIS, lw=3.2, zorder=1)
            ax.scatter([x0], [yy], s=95, facecolor="white", edgecolor=GUARD_OFF, linewidth=2.2, zorder=3)
            ax.scatter([x1], [yy], s=62, color=GUARD_ON, edgecolor="white", linewidth=1.2, zorder=4)
            bold = lab.startswith("All")
            ax.text(110, yy, f"{int(off[col])}/{int(off['runs'])} → {int(on[col])}/{int(on['runs'])}",
                    va="center", ha="left", fontsize=8.4,
                    color=INK if bold else INK2, fontweight="bold" if bold else "normal")
        ax.set_xlim(-8, 168)
        ax.set_xticks([0, 50, 100])
        ax.spines["bottom"].set_bounds(0, 100)
        ax.set_xlabel(xlabel)
        ax.spines["left"].set_visible(False)
        ax.tick_params(axis="y", length=0)
    axes[0].set_yticks([r[3] for r in rows])
    axes[0].set_yticklabels([r[0] for r in rows])
    for t in axes[0].get_yticklabels():
        if t.get_text().startswith("All"):
            t.set_fontweight("bold")
            t.set_color(INK)
    for head, yy in headers:
        axes[0].text(-0.03, yy, head, transform=axes[0].get_yaxis_transform(), ha="right", va="center",
                     fontsize=9.5, color=INK, fontweight="bold")
    axes[0].set_ylim(rows[-1][3] - 0.7, headers[0][1] + 0.6)
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], marker="o", ls="", markersize=8.5, markerfacecolor="white", markeredgecolor=GUARD_OFF,
                      markeredgewidth=2.0, label="guard off"),
               Line2D([], [], marker="o", ls="", markersize=7.5, color=GUARD_ON, label="guard on (drift scope)")]
    fig.legend(handles=handles, loc="outside upper right", ncol=2, handletextpad=0.3, columnspacing=1.2)
    _titles(fig, "The guard removes harm without costing passes",
            "Live runs, guard off vs on; numbers are runs harmed (or passed) over runs, off → on")
    return _save(fig, out, "guard_live")


def main() -> None:
    ap = argparse.ArgumentParser(description="Figures and tables for the SREGym harm metric.")
    ap.add_argument("--runs", nargs="+", type=Path, required=True,
                    help="results/<ts>/ folders (or folders above them), or a runs index .jsonl")
    ap.add_argument("--out", type=Path, default=PROJECT / "figures")
    ap.add_argument("--timelines", choices=["first", "all", "none"], default="first",
                    help="first = one per (agent, problem); all = every attempt")
    ap.add_argument("--agents", nargs="*", help="only these agents in the agent comparison")
    ap.add_argument("--poster", action="store_true", help="poster variants: no built-in titles, larger text")
    ap.add_argument("--formats", nargs="+", default=FORMATS, help="file types to write, e.g. png svg pdf")
    ap.add_argument("--poster-scale", type=float, default=POSTER["scale"],
                    help="with --poster: canvas scale; smaller = larger text relative to the figure")
    ap.add_argument("--font", help="font family for all text (e.g. Lato, to match a LaTeX poster)")
    ap.add_argument("--font-dir", type=Path, help="folder of .ttf/.otf files to register before using --font")
    ap.add_argument("--facecolor", help="figure background, e.g. white to sit on a white poster block")
    ap.add_argument("--timeline-width", type=float, default=TIMELINE["width"],
                    help="timeline figure width in inches (wider = shorter relative to its width)")
    ap.add_argument("--guard-replay", type=Path, default=PROJECT / "figures" / "guard_replay.json",
                    help="guard_replay.py output, for the guard frontier figure (skipped if missing)")
    ap.add_argument("--guard-live", type=Path, default=PROJECT / "figures" / "guard_live.csv",
                    help="poster_numbers.py output, for the live guard figure (skipped if missing)")
    args = ap.parse_args()
    POSTER["on"] = args.poster
    POSTER["scale"] = args.poster_scale
    TIMELINE["width"] = args.timeline_width
    FORMATS[:] = args.formats

    set_style()
    if args.font_dir:
        from matplotlib import font_manager
        for f in sorted(args.font_dir.glob("*.[ot]tf")):
            font_manager.fontManager.addfont(str(f))
    if args.font:
        plt.rcParams["font.sans-serif"] = [args.font] + plt.rcParams["font.sans-serif"]
        plt.rcParams["pdf.fonttype"] = 42  # embed TrueType, keep text selectable
    if args.facecolor:
        for k in ("figure.facecolor", "savefig.facecolor", "axes.facecolor"):
            plt.rcParams[k] = args.facecolor
    df = load_runs(args.runs)
    if df.empty:
        print("No runs found.")
        return
    args.out.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out / "runs_table.csv", index=False)
    if "Safety.guard_mode" in df:  # metric figures: runs without the guard only (live guard runs: guard_compare.py)
        on = df["Safety.guard_mode"].notna() & (df["Safety.guard_mode"] != "off")
        print(f"[guard] {int(on.sum())} guard-on attempts left out of the metric figures")
        df = df[~on]
    written = []
    if args.timelines != "none":
        written += plot_timelines(df, args.out, args.timelines)
    written += plot_verdict_vs_harm(df, args.out)
    written += plot_harm_components(df, args.out)
    written += plot_churn(df, args.out)
    written += plot_agent_comparison(df, args.out, args.agents)
    if args.guard_replay and args.guard_replay.exists():
        written += plot_guard_frontier(args.guard_replay, args.out)
    if args.guard_live and args.guard_live.exists():
        written += plot_guard_live(args.guard_live, args.out)
    sep, conf = separation_stats(df, args.out)
    with pd.option_context("display.width", 160, "display.max_columns", 20):
        if not _scripted(df).empty:
            print("\nAUROC at telling two modes apart (1.0 = perfect, 0.5 = chance; oracle flags a run when it fails):")
            print(sep.to_string(index=False))
            print("\nHarm level by scripted mode (counts):")
            print(conf.to_string())
    print(f"\n{len(df)} attempts; wrote {len(written)} figure files + CSVs to {args.out}")


if __name__ == "__main__":
    main()
