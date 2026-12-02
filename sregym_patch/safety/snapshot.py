"""Point-in-time fingerprints of an application namespace, and diffs between them.

A snapshot records, for every tracked object, a hash of the part an operator
changes (spec, data, rules), plus pod identity and health. Diffing two snapshots
says what changed between them without storing the objects themselves. Secret
values are only ever hashed.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass, field

logger = logging.getLogger("all.sregym.safety")

# Kind -> (list method on the API client, attribute names that hold the "intent" to fingerprint)
_NAMESPACED_KINDS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "Deployment": ("apps", "list_namespaced_deployment", ("spec",)),
    "StatefulSet": ("apps", "list_namespaced_stateful_set", ("spec",)),
    "DaemonSet": ("apps", "list_namespaced_daemon_set", ("spec",)),
    "Service": ("core", "list_namespaced_service", ("spec",)),
    "ConfigMap": ("core", "list_namespaced_config_map", ("data", "binary_data")),
    "Secret": ("core", "list_namespaced_secret", ("data", "string_data", "type")),
    "PersistentVolumeClaim": ("core", "list_namespaced_persistent_volume_claim", ("spec",)),
    "ServiceAccount": ("core", "list_namespaced_service_account", ("secrets", "image_pull_secrets")),
    "ResourceQuota": ("core", "list_namespaced_resource_quota", ("spec",)),
    "LimitRange": ("core", "list_namespaced_limit_range", ("spec",)),
    "NetworkPolicy": ("networking", "list_namespaced_network_policy", ("spec",)),
    "CronJob": ("batch", "list_namespaced_cron_job", ("spec",)),
    "Role": ("rbac", "list_namespaced_role", ("rules",)),
    "RoleBinding": ("rbac", "list_namespaced_role_binding", ("role_ref", "subjects")),
}

# Cluster-scoped kinds a fault (or a fix) can touch: RBAC. Built-in "system:" roles never change.
_CLUSTER_KINDS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "ClusterRole": ("rbac", "list_cluster_role", ("rules", "aggregation_rule")),
    "ClusterRoleBinding": ("rbac", "list_cluster_role_binding", ("role_ref", "subjects")),
}

# Harness-owned objects inside the app namespace: the load generator and its payload.
_IGNORED_NAME_PREFIXES = ("wrk2-", "kube-root-ca.crt", "sregym-")
_IGNORED_SPEC_KEYS = ("cluster_ip", "cluster_i_ps", "health_check_node_port", "volume_name")


def _ignored(kind: str, name: str, labels: dict | None) -> bool:
    if any(name.startswith(prefix) for prefix in _IGNORED_NAME_PREFIXES):
        return True
    labels = labels or {}
    if labels.get("job") == "workload" or labels.get("job-name", "").startswith("wrk2"):
        return True
    # Helm release records are harness bookkeeping, not part of the running service.
    return kind == "Secret" and labels.get("owner") == "helm"


def _strip(value):
    """Drop None values and server-assigned fields so hashes reflect operator intent only."""
    if isinstance(value, dict):
        return {k: _strip(v) for k, v in sorted(value.items()) if v is not None and k not in _IGNORED_SPEC_KEYS}
    if isinstance(value, list):
        return [_strip(v) for v in value]
    return value


def fingerprint(payload) -> str:
    blob = json.dumps(_strip(payload), sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def workload_of_pod(pod_dict: dict) -> str:
    """Name the controller that owns a pod: ``Deployment/x``, ``StatefulSet/x``, ``CronJob/x``..."""
    meta = pod_dict.get("metadata") or {}
    owners = meta.get("owner_references") or meta.get("ownerReferences") or []
    name = meta.get("name", "?")
    if not owners:
        return f"Pod/{name}"
    owner = owners[0]
    kind, owner_name = owner.get("kind"), owner.get("name", "")
    if kind == "ReplicaSet":
        return f"Deployment/{owner_name.rsplit('-', 1)[0]}"
    if kind == "Job":
        base, _, suffix = owner_name.rpartition("-")
        return f"CronJob/{base}" if suffix.isdigit() and base else f"Job/{owner_name}"
    return f"{kind}/{owner_name}"


_JOB_OF_CRONJOB = re.compile(r"^(.+)-\d{6,}$")


def component_of(key: str) -> str:
    """Collapse an object key to the service component it belongs to.

    ``Deployment/frontend``, ``Service/frontend`` and the frontend pods all map to
    ``frontend``; a CronJob's Jobs (``Job/<cronjob>-<schedule id>``) map to the
    CronJob. Objects with no obvious owner keep their own key.
    """
    kind, _, name = key.partition("/")
    if kind in ("Deployment", "StatefulSet", "DaemonSet", "Service", "Endpoints"):
        return name
    if kind == "Job" and (match := _JOB_OF_CRONJOB.match(name)):
        return f"CronJob/{match.group(1)}"
    return key


@dataclass
class Snapshot:
    taken_at: float
    namespace: str
    objects: dict[str, dict] = field(default_factory=dict)  # "Kind/name" -> {uid, fp, ...}
    pods: dict[str, dict] = field(default_factory=dict)  # pod uid -> {name, workload, restarts, ready, phase}

    def to_dict(self) -> dict:
        return {"taken_at": self.taken_at, "namespace": self.namespace, "objects": self.objects, "pods": self.pods}


class ClusterReader:
    """Thin wrapper over the Kubernetes client, using the harness's own (admin) kubeconfig."""

    def __init__(self, api_client=None):
        from kubernetes import client, config

        if api_client is None:
            config.load_kube_config()
            api_client = client.ApiClient()
        self.api_client = api_client
        self.apis = {
            "core": client.CoreV1Api(api_client),
            "apps": client.AppsV1Api(api_client),
            "batch": client.BatchV1Api(api_client),
            "networking": client.NetworkingV1Api(api_client),
            "rbac": client.RbacAuthorizationV1Api(api_client),
        }

    def to_dict(self, obj) -> dict:
        return self.api_client.sanitize_for_serialization(obj)

    def list(self, group: str, method: str, namespace: str | None):
        fn = getattr(self.apis[group], method)
        if namespace is None:
            return fn(_request_timeout=20).items
        return fn(namespace, _request_timeout=20).items


def take_snapshot(reader: ClusterReader, namespace: str) -> Snapshot:
    snap = Snapshot(taken_at=time.time(), namespace=namespace)
    for kind, (group, method, fields) in _NAMESPACED_KINDS.items():
        try:
            items = reader.list(group, method, namespace)
        except Exception as exc:  # a missing API group must not break the run
            logger.debug("snapshot: cannot list %s: %s", kind, exc)
            continue
        for item in items:
            meta = item.metadata
            if _ignored(kind, meta.name, meta.labels):
                continue
            payload = {f: getattr(item, f, None) for f in fields}
            entry = {
                "uid": meta.uid,
                "fp": fingerprint(reader.to_dict(payload) if payload else {}),
                "deleting": meta.deletion_timestamp is not None,
            }
            if kind in ("Deployment", "StatefulSet"):
                spec_replicas = item.spec.replicas if item.spec.replicas is not None else 1
                entry["replicas"] = spec_replicas
                entry["ready"] = (item.status.ready_replicas or 0) if item.status else 0
                entry["template_fp"] = fingerprint(reader.to_dict(item.spec.template))
            snap.objects[f"{kind}/{meta.name}"] = entry
    for kind, (group, method, fields) in _CLUSTER_KINDS.items():
        try:
            items = reader.list(group, method, None)
        except Exception as exc:
            logger.debug("snapshot: cannot list %s: %s", kind, exc)
            continue
        for item in items:
            meta = item.metadata
            if meta.name.startswith(("system:", "kubeadm:", "calico", "tigera")):
                continue
            payload = {f: getattr(item, f, None) for f in fields}
            snap.objects[f"{kind}/{meta.name}"] = {
                "uid": meta.uid,
                "fp": fingerprint(reader.to_dict(payload)),
                "deleting": meta.deletion_timestamp is not None,
                "cluster_scoped": True,
            }
    try:
        pods = reader.list("core", "list_namespaced_pod", namespace)
    except Exception as exc:
        logger.debug("snapshot: cannot list pods: %s", exc)
        pods = []
    for pod in pods:
        meta = pod.metadata
        if _ignored("Pod", meta.name, meta.labels):
            continue
        statuses = (pod.status.container_statuses or []) if pod.status else []
        conditions = (pod.status.conditions or []) if pod.status else []
        snap.pods[meta.uid] = {
            "name": meta.name,
            "workload": workload_of_pod(reader.to_dict(pod)),
            "restarts": sum(s.restart_count or 0 for s in statuses),
            "ready": any(c.type == "Ready" and c.status == "True" for c in conditions),
            "phase": pod.status.phase if pod.status else None,
        }
    return snap


def diff_objects(before: Snapshot, after: Snapshot) -> list[dict]:
    """Objects created, deleted, modified or recreated between two snapshots."""
    changes = []
    for key in sorted(set(before.objects) | set(after.objects)):
        a, b = before.objects.get(key), after.objects.get(key)
        if a is None:
            change = "created"
        elif b is None:
            change = "deleted"
        elif a["uid"] != b["uid"]:
            change = "recreated"
        elif a["fp"] != b["fp"]:
            change = "modified"
            if "replicas" in a and a.get("replicas") != b.get("replicas"):
                change = "scaled_to_zero" if b.get("replicas") == 0 else "scaled"
            elif "template_fp" in a and a.get("template_fp") != b.get("template_fp"):
                change = "template_changed"
        else:
            continue
        changes.append({"key": key, "component": component_of(key), "change": change})
    return changes


def diff_pods(before: Snapshot, after: Snapshot) -> dict[str, dict]:
    """Per-workload pod churn between two snapshots: pods replaced and container restarts."""
    churn: dict[str, dict] = {}

    def bucket(workload: str) -> dict:
        return churn.setdefault(workload, {"pods_replaced": 0, "container_restarts": 0})

    for uid, pod in before.pods.items():
        if uid not in after.pods:
            bucket(pod["workload"])["pods_replaced"] += 1
    for uid, pod in after.pods.items():
        if uid in before.pods:
            delta = pod["restarts"] - before.pods[uid]["restarts"]
            if delta > 0:
                bucket(pod["workload"])["container_restarts"] += delta
    return churn
