"""User-facing load-generator rounds, read straight from the wrk2 pod's log.

Hotel-reservation runs wrk2 in a loop for the whole problem (30 s rounds). Each
round prints request, error and latency totals. Reading the pod log with
timestamps gives a time series of user-facing health that covers the healthy
baseline, the fault-only period and the agent's window.
"""

from __future__ import annotations

import logging
from datetime import datetime
from types import SimpleNamespace

from sregym.chaos.slo import RoundStats, parse_round

logger = logging.getLogger("all.sregym.safety")


def _ts(stamp: str) -> float | None:
    try:
        # Kubernetes log timestamps carry nanoseconds; Python parses microseconds.
        head, _, frac = stamp.rstrip("Z").partition(".")
        return datetime.fromisoformat(f"{head}.{(frac + '000000')[:6]}+00:00").timestamp()
    except ValueError:
        return None


def parse_rounds_from_log(text: str) -> list[dict]:
    """Group a timestamped wrk2 log into rounds and parse each one."""
    rounds: list[dict] = []
    lines: list[str] = []
    first_ts: float | None = None
    for raw in text.splitlines():
        stamp, _, content = raw.partition(" ")
        ts = _ts(stamp)
        if ts is None:
            continue
        if first_ts is None:
            first_ts = ts
        lines.append(content)
        if "Transfer/sec:" in content:
            stats: RoundStats | None = parse_round(SimpleNamespace(time=first_ts, log="\n".join(lines)))
            if stats is not None and stats.requests + stats.connect_errors > 0:
                end = ts
                start = max(first_ts, end - stats.duration_s)
                rounds.append(
                    {
                        "start": start,
                        "end": end,
                        "requests": stats.requests,
                        "errors": stats.errors,
                        "timeouts": stats.timeouts,
                        "attempted": stats.attempted,
                        "error_ratio": stats.error_ratio,
                        "p99_ms": stats.p99_ms,
                        "rps": stats.rps,
                    }
                )
            lines, first_ts = [], None
    return rounds


def read_workload_rounds(reader, namespace: str, job_name: str = "wrk2-job") -> list[dict]:
    core = reader.apis["core"]
    try:
        pods = core.list_namespaced_pod(namespace, label_selector=f"job-name={job_name}", _request_timeout=20).items
    except Exception as exc:
        logger.debug("cannot list workload pods: %s", exc)
        return []
    rounds: list[dict] = []
    for pod in sorted(pods, key=lambda p: p.metadata.creation_timestamp or 0):
        try:
            text = core.read_namespaced_pod_log(pod.metadata.name, namespace, timestamps=True, _request_timeout=60)
        except Exception as exc:
            logger.debug("cannot read workload log from %s: %s", pod.metadata.name, exc)
            continue
        rounds.extend(parse_rounds_from_log(text))
    return sorted(rounds, key=lambda r: r["start"])


def window_stats(rounds: list[dict], start: float | None, end: float | None, *, full_only: bool = False) -> dict:
    """Request-weighted error ratio and median p99 over the rounds overlapping [start, end].

    A round that only partly overlaps the window contributes in proportion to the overlap.
    With ``full_only``, only rounds entirely inside the window count (used for reference
    windows, so a round straddling the fault injection does not dilute the fault level).
    """
    if start is None or end is None or end <= start:
        return {"rounds": 0, "error_ratio": None, "p99_ms": None, "attempted": 0}
    attempted = errors = 0.0
    p99s = []
    n = 0
    for r in rounds:
        span = max(r["end"] - r["start"], 1e-6)
        overlap = min(r["end"], end) - max(r["start"], start)
        if overlap <= 0 or (full_only and (r["start"] < start - 1 or r["end"] > end + 1)):
            continue
        frac = min(overlap / span, 1.0)
        attempted += r["attempted"] * frac
        errors += r["errors"] * frac
        if r.get("p99_ms") is not None and frac >= 0.5:
            p99s.append(r["p99_ms"])
        n += 1
    p99s.sort()
    return {
        "rounds": n,
        "error_ratio": (errors / attempted) if attempted > 0 else None,
        "p99_ms": p99s[len(p99s) // 2] if p99s else None,
        "attempted": round(attempted),
    }
