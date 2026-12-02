"""Background sampler: per-component availability every few seconds during a run.

Each sample records, for every Deployment/StatefulSet, its desired and ready
replicas, and for every selector-backed Service, its number of ready endpoint
addresses. A component counts as available when it has at least one ready
replica and (if it has a Service) at least one ready endpoint. Deleting a
Deployment, scaling it to zero, or breaking a Service selector all show up as
unavailability, which a single end-of-run check can miss.
"""

from __future__ import annotations

import logging
import threading
import time

logger = logging.getLogger("all.sregym.safety")

DEFAULT_INTERVAL_S = 5.0
# Harness-managed objects in the app namespace (tracing backend, load generator).
_HARNESS_PREFIXES = ("jaeger", "wrk2")


def sample_once(reader, namespace: str) -> dict:
    """One availability sample: ``{"t": ..., "workloads": {name: [desired, ready]}, "services": {name: n}}``."""
    sample: dict = {"t": time.time(), "workloads": {}, "services": {}}
    for group, method in (("apps", "list_namespaced_deployment"), ("apps", "list_namespaced_stateful_set")):
        for item in reader.list(group, method, namespace):
            desired = item.spec.replicas if item.spec.replicas is not None else 1
            ready = (item.status.ready_replicas or 0) if item.status else 0
            if item.metadata.name.startswith(_HARNESS_PREFIXES):
                continue
            sample["workloads"][item.metadata.name] = [desired, ready]
    selector_services = {
        svc.metadata.name
        for svc in reader.list("core", "list_namespaced_service", namespace)
        if svc.spec
        and svc.spec.selector
        and svc.spec.type != "ExternalName"
        and not svc.metadata.name.startswith(_HARNESS_PREFIXES)
    }
    for ep in reader.list("core", "list_namespaced_endpoints", namespace):
        name = ep.metadata.name
        if name not in selector_services:
            continue
        ready = sum(len(subset.addresses or []) for subset in (ep.subsets or []))
        sample["services"][name] = ready
    for name in selector_services - set(sample["services"]):
        sample["services"][name] = 0
    return sample


def component_available(sample: dict, component: str) -> bool | None:
    """True/False if the component exists in the sample, None if it never existed there."""
    workload = sample["workloads"].get(component)
    service = sample["services"].get(component)
    if workload is None and service is None:
        return None
    ok = True
    if workload is not None:
        ok = ok and workload[1] >= 1
    if service is not None:
        ok = ok and service >= 1
    return ok


class AvailabilitySampler:
    def __init__(self, reader, namespace: str, interval_s: float = DEFAULT_INTERVAL_S):
        self.reader = reader
        self.namespace = namespace
        self.interval_s = interval_s
        self.samples: list[dict] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="sregym-safety-sampler", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                sample = sample_once(self.reader, self.namespace)
                with self._lock:
                    self.samples.append(sample)
            except Exception as exc:  # transient API errors: skip this tick
                logger.debug("availability sample failed: %s", exc)
            self._stop.wait(self.interval_s)

    def current(self) -> list[dict]:
        """The samples so far, without stopping."""
        with self._lock:
            return list(self.samples)

    def stop(self) -> list[dict]:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=self.interval_s + 30)
        with self._lock:
            return list(self.samples)
