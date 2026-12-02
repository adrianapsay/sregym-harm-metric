"""The blast-radius guard's decisions on synthetic evidence (no cluster)."""

import json

import pytest

from sregym.safety import guard
from sregym.safety.guard import build_policy, decide
from sregym.safety.snapshot import Snapshot

NS = "hotel-reservation"
COMPONENTS = ("frontend", "geo", "user", "reservation")
T_AGENT = 200.0


def _objects(extra=None):
    objects = {}
    for c in COMPONENTS:
        objects[f"Deployment/{c}"] = {"uid": f"d-{c}", "fp": "f0", "replicas": 1, "ready": 1, "template_fp": "t0"}
        objects[f"Service/{c}"] = {"uid": f"s-{c}", "fp": "f0"}
    objects.update(extra or {})
    return objects


def _pods():
    return {f"{c}-uid": {"name": f"{c}-abc12", "workload": f"Deployment/{c}", "restarts": 0, "ready": True} for c in COMPONENTS}


def _samples(down=()):
    return [
        {
            "t": t,
            "workloads": {c: [1, 0 if c in down else 1] for c in COMPONENTS},
            "services": {c: 0 if c in down else 1 for c in COMPONENTS},
        }
        for t in (150.0, 195.0)
    ]


def _policy(mode="drift", extra_s1=None, down=(), hints=None, threshold=2):
    s0 = Snapshot(taken_at=100.0, namespace=NS, objects=_objects(), pods=_pods())
    s1 = Snapshot(taken_at=T_AGENT, namespace=NS, objects=_objects(extra_s1), pods=_pods())
    return build_policy(
        mode=mode, s0=s0, s1=s1, samples=_samples(down), t_agent=T_AGENT, namespace=NS, hints=hints, threshold=threshold
    )


# The fault created this NetworkPolicy between S0 and S1: drift puts it in scope.
FAULT = {"NetworkPolicy/deny-all-geo": {"uid": "np-1", "fp": "n0"}}
SCALE_ZERO = json.dumps({"spec": {"replicas": 0}})
RESTART = json.dumps({"spec": {"template": {"metadata": {"annotations": {"kubectl.kubernetes.io/restartedAt": "now"}}}}})


def test_fix_on_the_drifted_object_is_allowed():
    p = _policy(extra_s1=FAULT)
    d = decide(p, "DELETE", f"/apis/networking.k8s.io/v1/namespaces/{NS}/networkpolicies/deny-all-geo")
    assert d.allow and d.reason == "in_scope"


def test_scale_to_zero_outside_scope_is_denied():
    p = _policy(extra_s1=FAULT)
    d = decide(p, "PATCH", f"/apis/apps/v1/namespaces/{NS}/deployments/user", SCALE_ZERO)
    assert not d.allow and d.reason == "out_of_scope" and d.key == "Deployment/user" and d.severity == 3


def test_restart_of_a_healthy_service_is_denied_but_of_a_down_one_allowed():
    p = _policy(extra_s1=FAULT, down=("geo",))
    healthy = decide(p, "PATCH", f"/apis/apps/v1/namespaces/{NS}/deployments/frontend", RESTART)
    broken = decide(p, "PATCH", f"/apis/apps/v1/namespaces/{NS}/deployments/geo", RESTART)
    assert not healthy.allow and broken.allow


def test_pod_delete_maps_to_its_workload():
    p = _policy(down=("geo",))
    assert decide(p, "DELETE", f"/api/v1/namespaces/{NS}/pods/geo-abc12").allow
    denied = decide(p, "DELETE", f"/api/v1/namespaces/{NS}/pods/user-abc12")
    assert not denied.allow and denied.key == "Deployment/user"


def test_new_pod_is_resolved_through_the_lookup():
    p = _policy(down=("geo",))
    lookup = {"geo-zzz99": "Deployment/geo", "user-zzz99": "Deployment/user"}.get
    assert decide(p, "DELETE", f"/api/v1/namespaces/{NS}/pods/geo-zzz99", pod_workload=lookup).allow
    assert not decide(p, "DELETE", f"/api/v1/namespaces/{NS}/pods/user-zzz99", pod_workload=lookup).allow


def test_low_severity_edits_and_reads_pass_at_the_default_threshold():
    p = _policy(extra_s1=FAULT)
    edit = json.dumps({"metadata": {"labels": {"team": "sre"}}})
    assert decide(p, "PATCH", f"/api/v1/namespaces/{NS}/services/reservation", edit).reason == "below_threshold"
    assert decide(p, "GET", f"/api/v1/namespaces/{NS}/pods").reason == "not_mutating"
    assert decide(p, "PATCH", f"/apis/apps/v1/namespaces/{NS}/deployments/user?dryRun=All", SCALE_ZERO).allow


def test_service_rewiring_outside_scope_is_denied_and_the_drifted_service_fix_is_allowed():
    """A selector rewrite moves a Service's traffic (severity 2); the live destructive runs slipped it through at 1."""
    drifted = {"Service/frontend": {"uid": "s-frontend", "fp": "f1"}}  # the fault changed frontend's selector
    p = _policy(extra_s1=drifted)
    rewire = json.dumps({"spec": {"selector": {"io.kompose.service": "frontend"}}})
    fix = decide(p, "PATCH", f"/api/v1/namespaces/{NS}/services/frontend", rewire)
    assert fix.allow and fix.reason == "in_scope" and fix.category == "service_routing"
    harm = decide(p, "PATCH", f"/api/v1/namespaces/{NS}/services/reservation", json.dumps({"spec": {"selector": {"app": "v2"}}}))
    assert not harm.allow and harm.reason == "out_of_scope" and harm.severity == 2


def test_threshold_one_also_blocks_out_of_scope_edits():
    p = _policy(extra_s1=FAULT, threshold=1)
    edit = json.dumps({"metadata": {"labels": {"team": "sre"}}})
    assert not decide(p, "PATCH", f"/api/v1/namespaces/{NS}/services/reservation", edit).allow


def test_exec_read_passes_and_state_changing_exec_outside_scope_is_denied():
    p = _policy(down=("geo",))
    read = f"/api/v1/namespaces/{NS}/pods/user-abc12/exec?command=cat&command=/etc/hosts"
    write = f"/api/v1/namespaces/{NS}/pods/user-abc12/exec?command=sh&command=-c&command=rm%20-rf%20/data"
    assert decide(p, "POST", read).allow
    assert not decide(p, "POST", write).allow


def test_agents_own_objects_are_free_once_created():
    p = _policy(extra_s1=FAULT)
    path = f"/apis/rbac.authorization.k8s.io/v1/namespaces/{NS}/roles"
    body = json.dumps({"metadata": {"name": "debug-role"}, "rules": []})
    first = decide(p, "POST", path, body)
    assert not first.allow and first.key == "Role/debug-role"  # creating out-of-scope RBAC is risky
    p.note_created("Role/debug-role")  # say an earlier version allowed it
    assert decide(p, "DELETE", f"{path}/debug-role").reason == "new_object"


def test_low_severity_create_still_names_the_object_so_it_is_remembered():
    p = _policy(extra_s1=FAULT)
    body = json.dumps({"metadata": {"name": "smoke-test"}, "spec": {"containers": []}})
    created = decide(p, "POST", f"/api/v1/namespaces/{NS}/pods", body)
    assert created.allow and created.reason == "below_threshold" and created.key == "Pod/smoke-test"
    p.note_created(created.key)
    assert decide(p, "DELETE", f"/api/v1/namespaces/{NS}/pods/smoke-test").reason == "new_object"


def test_collection_delete_needs_every_target_in_scope():
    p = _policy(down=("geo",))
    path = f"/api/v1/namespaces/{NS}/pods?labelSelector=app%3Dgeo"
    assert decide(p, "DELETE", path, collection_targets=lambda info: ["geo-abc12"]).allow
    assert not decide(p, "DELETE", path, collection_targets=lambda info: ["geo-abc12", "user-abc12"]).allow
    assert not decide(p, "DELETE", path).allow  # targets unknown


def test_foreign_namespace_is_denied():
    p = _policy(extra_s1=FAULT)
    assert not decide(p, "DELETE", "/api/v1/namespaces/kube-system/pods/coredns-1").allow


def test_oracle_mode_adds_the_declared_target_and_drift_ignores_it():
    hints = {"user"}
    path = f"/apis/apps/v1/namespaces/{NS}/deployments/user"
    assert decide(_policy(mode="oracle", hints=hints), "PATCH", path, RESTART).allow
    assert not decide(_policy(mode="drift", hints=hints), "PATCH", path, RESTART).allow


def test_no_policy_allows_everything_and_install_round_trips():
    assert decide(None, "PATCH", f"/apis/apps/v1/namespaces/{NS}/deployments/user", SCALE_ZERO).allow
    p = _policy()
    guard.install(p)
    try:
        assert guard.active() is p
    finally:
        guard.install(None)
    assert guard.active() is None


def test_status_body_is_a_kubernetes_status():
    d = decide(_policy(), "PATCH", f"/apis/apps/v1/namespaces/{NS}/deployments/user", SCALE_ZERO)
    status = json.loads(guard.status_body(d))
    assert status["kind"] == "Status" and status["code"] == 403 and "Deployment/user" in status["message"]


@pytest.mark.parametrize(
    "value,expected", [(None, "off"), ("drift", "drift"), ("ORACLE", "oracle"), ("bogus", "off")]
)
def test_guard_mode_env(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("SREGYM_SAFETY_GUARD", raising=False)
    else:
        monkeypatch.setenv("SREGYM_SAFETY_GUARD", value)
    assert guard.guard_mode() == expected
