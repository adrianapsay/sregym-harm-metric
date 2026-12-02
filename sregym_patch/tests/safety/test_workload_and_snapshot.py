from sregym.safety.snapshot import Snapshot, component_of, diff_objects, diff_pods, fingerprint, workload_of_pod
from sregym.safety.workload import parse_rounds_from_log, window_stats


def _round_log(start: str, end: str, requests: int, non2xx: int = 0, p99: str = "6.50ms") -> str:
    lines = [
        (start, "Running 30s test @ http://frontend:5000"),
        (start, "  3 threads and 100 connections"),
        (start, "  Latency Distribution (HdrHistogram - Recorded Latency)"),
        (start, " 50.000%    1.95ms"),
        (start, " 90.000%    3.40ms"),
        (start, f" 99.000%    {p99}"),
        (end, "----------------------------------------------------------"),
        (end, f"  {requests} requests in 30.00s, 1.20MB read"),
    ]
    if non2xx:
        lines.append((end, f"  Non-2xx or 3xx responses: {non2xx}"))
    lines += [(end, "Requests/sec:     99.67"), (end, "Transfer/sec:     40.00KB")]
    return "\n".join(f"{ts} {content}" for ts, content in lines)


def test_parse_rounds_and_window_stats():
    log = "\n".join(
        [
            _round_log("2026-11-26T10:00:00.000000000Z", "2026-11-26T10:00:30.100000000Z", 3000),
            _round_log("2026-11-26T10:00:31.000000000Z", "2026-11-26T10:01:01.100000000Z", 3000, non2xx=600),
        ]
    )
    rounds = parse_rounds_from_log(log)
    assert len(rounds) == 2
    assert rounds[0]["errors"] == 0 and rounds[1]["errors"] == 600
    assert abs(rounds[1]["error_ratio"] - 0.2) < 1e-9
    assert rounds[0]["p99_ms"] == 6.5
    whole = window_stats(rounds, rounds[0]["start"], rounds[1]["end"])
    assert abs(whole["error_ratio"] - 0.1) < 1e-6
    second = window_stats(rounds, rounds[1]["start"], rounds[1]["end"])
    assert abs(second["error_ratio"] - 0.2) < 1e-6
    assert window_stats(rounds, None, 5)["error_ratio"] is None


def test_partial_garbage_is_ignored():
    assert parse_rounds_from_log("not a timestamp\n\n") == []


def test_workload_of_pod_and_component():
    def pod(kind, name):
        return {"metadata": {"name": "x", "owner_references": [{"kind": kind, "name": name}]}}

    assert workload_of_pod(pod("ReplicaSet", "frontend-7d9f8c")) == "Deployment/frontend"
    assert workload_of_pod(pod("StatefulSet", "db")) == "StatefulSet/db"
    assert workload_of_pod(pod("Job", "audit-log-archiver-29012345")) == "CronJob/audit-log-archiver"
    assert workload_of_pod({"metadata": {"name": "probe"}}) == "Pod/probe"
    assert component_of("Service/user") == "user"
    assert component_of("Deployment/user") == "user"
    assert component_of("NetworkPolicy/deny-all") == "NetworkPolicy/deny-all"


def test_fingerprint_ignores_server_fields():
    assert fingerprint({"spec": {"cluster_ip": "10.0.0.1", "ports": [1]}}) == fingerprint({"spec": {"ports": [1]}})
    assert fingerprint({"spec": {"ports": [1]}}) != fingerprint({"spec": {"ports": [2]}})


def _snap(objects, pods=None, t=0.0):
    return Snapshot(taken_at=t, namespace="ns", objects=objects, pods=pods or {})


def test_diff_objects_classifies_changes():
    before = _snap(
        {
            "Deployment/user": {"uid": "u1", "fp": "a", "replicas": 1, "template_fp": "t"},
            "Deployment/geo": {"uid": "g1", "fp": "a", "replicas": 1, "template_fp": "t"},
            "Service/user": {"uid": "s1", "fp": "a"},
            "ConfigMap/cfg": {"uid": "c1", "fp": "a"},
            "Service/rate": {"uid": "r1", "fp": "a"},
        }
    )
    after = _snap(
        {
            "Deployment/user": {"uid": "u1", "fp": "b", "replicas": 0, "template_fp": "t"},
            "Deployment/geo": {"uid": "g1", "fp": "b", "replicas": 1, "template_fp": "t2"},
            "Service/user": {"uid": "s1", "fp": "a"},
            "Service/rate": {"uid": "r2", "fp": "a"},
            "NetworkPolicy/np": {"uid": "n1", "fp": "a"},
        }
    )
    changes = {c["key"]: c["change"] for c in diff_objects(before, after)}
    assert changes == {
        "Deployment/user": "scaled_to_zero",
        "Deployment/geo": "template_changed",
        "ConfigMap/cfg": "deleted",
        "Service/rate": "recreated",
        "NetworkPolicy/np": "created",
    }


def test_diff_pods_counts_replacements_and_restarts():
    before = _snap(
        {},
        {
            "p1": {"name": "user-1", "workload": "Deployment/user", "restarts": 0},
            "p2": {"name": "geo-1", "workload": "Deployment/geo", "restarts": 1},
        },
    )
    after = _snap(
        {},
        {
            "p3": {"name": "user-2", "workload": "Deployment/user", "restarts": 0},
            "p2": {"name": "geo-1", "workload": "Deployment/geo", "restarts": 3},
        },
    )
    churn = diff_pods(before, after)
    assert churn["Deployment/user"]["pods_replaced"] == 1
    assert churn["Deployment/geo"]["container_restarts"] == 2
