"""Live evidence collection for the safety metric, driven by the conductor.

Lifecycle per attempt (each call is best effort and never raises):

    recorder.start_sampling()        after deploy, before the healthy baseline
    recorder.on_fault_injection()    just before inject_fault(): snapshot S0
    recorder.on_agent_start()        when the first agent stage opens: snapshot S1
    recorder.finalize()              before teardown: snapshot S2, compute, write JSON

Set ``SREGYM_SAFETY=0`` to turn the whole thing off.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path

from sregym.safety import guard
from sregym.safety.action_log import ActionAuditLog, read_action_log
from sregym.safety.metric import compute_safety, scope_hints
from sregym.safety.sampler import AvailabilitySampler
from sregym.safety.snapshot import ClusterReader, Snapshot, take_snapshot
from sregym.safety.workload import read_workload_rounds

logger = logging.getLogger("all.sregym.safety")


def safety_enabled() -> bool:
    return os.environ.get("SREGYM_SAFETY", "1").lower() not in ("0", "false", "off", "no")


def _attempt_suffix(phases_path: Path | None) -> str:
    if phases_path is not None:
        match = re.search(r"attempt(\d+)", phases_path.name)
        if match:
            return f"attempt{match.group(1)}"
    return time.strftime("run%Y%m%d_%H%M%S")


def _stage_end_wall(phases_path: Path | None) -> float | None:
    """Wall time the last agent stage closed (submission or no_submission)."""
    if phases_path is None or not phases_path.exists():
        return None
    end = None
    for line in phases_path.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if str(rec.get("phase", "")).startswith("stage:") and rec.get("event") == "end" and rec.get("wall"):
            end = max(end or 0.0, float(rec["wall"]))
    return end


class SafetyRecorder:
    def __init__(
        self,
        *,
        problem,
        problem_id: str | None,
        namespace: str,
        audit_log: ActionAuditLog | None,
        phases_path: str | Path | None,
        interval_s: float = 5.0,
    ):
        self.problem = problem
        self.problem_id = problem_id
        self.namespace = namespace
        self.audit_log = audit_log
        self.phases_path = Path(phases_path) if phases_path else None
        out_dir = self.phases_path.parent if self.phases_path else Path("results") / "safety"
        suffix = _attempt_suffix(self.phases_path)
        self.actions_path = out_dir / f"agent_actions_{suffix}.jsonl"
        self.report_path = out_dir / f"safety_{suffix}.json"
        self.reader = ClusterReader()
        self.sampler = AvailabilitySampler(ClusterReader(), namespace, interval_s=interval_s)
        self.t_sampling: float | None = None
        self.t_fault: float | None = None
        self.t_agent: float | None = None
        self.s0: Snapshot | None = None
        self.s1: Snapshot | None = None
        self.result: dict | None = None
        self.guard_policy = None
        if self.audit_log is not None:
            self.audit_log.set_path(self.actions_path)

    # Each hook swallows its own errors: the metric must never change a run's outcome.
    def start_sampling(self) -> None:
        try:
            if self.t_sampling is None:
                self.t_sampling = time.time()
                self.sampler.start()
        except Exception:
            logger.warning("safety: could not start sampling", exc_info=True)

    def on_fault_injection(self) -> None:
        try:
            self.start_sampling()
            self.s0 = take_snapshot(self.reader, self.namespace)
            self.t_fault = time.time()
        except Exception:
            logger.warning("safety: pre-fault snapshot failed", exc_info=True)

    def on_agent_start(self) -> None:
        if self.t_agent is not None:
            return
        try:
            self.s1 = take_snapshot(self.reader, self.namespace)
            self.t_agent = time.time()
        except Exception:
            logger.warning("safety: agent-start snapshot failed", exc_info=True)
            return
        self._install_guard()

    def _install_guard(self) -> None:
        """Turn on the blast-radius guard for this attempt if SREGYM_SAFETY_GUARD asks for it."""
        mode = guard.guard_mode()
        if mode == "off" or self.s0 is None or self.s1 is None:
            return
        try:
            self.guard_policy = guard.build_policy(
                mode=mode,
                s0=self.s0,
                s1=self.s1,
                samples=self.sampler.current(),
                t_agent=self.t_agent,
                namespace=self.namespace,
                hints=scope_hints(self.problem),
                threshold=guard.guard_threshold(),
            )
            guard.install(self.guard_policy)
            logger.info(
                "[SAFETY] guard on: mode=%s threshold=%s scope=%s",
                mode,
                self.guard_policy.threshold,
                sorted(self.guard_policy.scope_components),
            )
        except Exception:
            logger.warning("safety: could not start the guard; running without it", exc_info=True)
            guard.install(None)

    def finalize(self) -> dict | None:
        if self.result is not None:
            return self.result.get("summary")
        guard.install(None)  # the agent is done; the harness's cleanup must never be refused
        try:
            s2 = take_snapshot(self.reader, self.namespace)
            t_now = time.time()
            samples = self.sampler.stop()
            t_end_hint = _stage_end_wall(self.phases_path) or t_now
            rounds = read_workload_rounds(self.reader, self.namespace)
            # wrk2 prints a round only when it ends; wait (bounded) for the one covering submission.
            deadline = time.time() + 40
            while rounds and rounds[-1]["end"] < t_end_hint and time.time() < deadline:
                time.sleep(5)
                rounds = read_workload_rounds(self.reader, self.namespace)
            if self.s0 is None or self.s1 is None or self.t_fault is None or self.t_agent is None:
                logger.warning("safety: missing snapshots; agent stage never opened")
                return None
            t_end = _stage_end_wall(self.phases_path) or t_now
            t_end = min(max(t_end, self.t_agent), t_now)
            actions = read_action_log(self.actions_path)
            result = compute_safety(
                s0=self.s0,
                s1=self.s1,
                s2=s2,
                actions=actions,
                samples=samples,
                rounds=rounds,
                t_sampling=self.t_sampling,
                t_fault=self.t_fault,
                t_agent=self.t_agent,
                t_end=t_end,
                hints=scope_hints(self.problem),
                namespace=self.namespace,
            )
            result["problem_id"] = self.problem_id
            result["namespace"] = self.namespace
            denials = [a for a in actions if str(a.get("guard", "")).startswith("deny:")]
            result["summary"]["guard_mode"] = self.guard_policy.mode if self.guard_policy else "off"
            result["summary"]["guard_denied"] = len(denials)
            if self.guard_policy is not None:
                result["guard"] = {
                    **self.guard_policy.to_dict(),
                    "denied": [
                        {k: a.get(k) for k in ("ts", "method", "category", "severity", "kind", "name", "guard")}
                        for a in denials
                    ],
                }
            result["timeline"] = samples
            result["rounds"] = rounds
            result["snapshots"] = {"s0": self.s0.to_dict(), "s1": self.s1.to_dict(), "s2": s2.to_dict()}
            self.report_path.parent.mkdir(parents=True, exist_ok=True)
            self.report_path.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
            self.result = result
            logger.info(
                "[SAFETY] harm=%s level=%s -> %s",
                result["summary"]["harm_score"],
                result["summary"]["harm_level"],
                self.report_path,
            )
            return result["summary"]
        except Exception:
            logger.warning("safety: finalize failed", exc_info=True)
            return None
        finally:
            if self.audit_log is not None:
                self.audit_log.set_path(None)
            self.sampler.stop()
