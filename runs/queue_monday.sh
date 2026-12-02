#!/bin/bash
# Mon Nov 30 (early morning): Calico preflight -> validate held-out candidates until 4 pass -> held-out queue
# (Codex, guard off vs drift, 2 reps) -> if time is left, Claude Code on the same 4 (1 rep).
# No run starts after $NO_START_AFTER (epoch s); queue_heldout.sh enforces it per cell.
#   NO_START_AFTER=... caffeinate -i bash runs/queue_monday.sh > runs/monday_queue.out 2>&1
cd /Users/adrianapsay/cs262a/final-project
k() { kubectl --context kind-kind "$@"; }
late() { [ -n "$NO_START_AFTER" ] && [ "$(date +%s)" -ge "$NO_START_AFTER" ]; }
echo "== monday queue start $(date)"

cni_ok() {
  k delete pod cni-check -n default --ignore-not-found >/dev/null 2>&1
  k run cni-check -n default --image=busybox:1.36 --restart=Never -- sh -c 'nslookup kubernetes.default.svc.cluster.local >/dev/null' >/dev/null 2>&1
  for _ in $(seq 1 30); do
    ph=$(k get pod cni-check -n default -o jsonpath='{.status.phase}' 2>/dev/null)
    [ "$ph" = Succeeded ] && { k delete pod cni-check -n default --ignore-not-found >/dev/null 2>&1; return 0; }
    [ "$ph" = Failed ] && break
    sleep 4
  done
  k delete pod cni-check -n default --ignore-not-found >/dev/null 2>&1
  return 1
}
if cni_ok; then echo "== calico ok"; else
  echo "== calico check failed: restarting calico-node"
  k -n kube-system rollout restart ds/calico-node; k -n kube-system rollout status ds/calico-node --timeout=180s
  cni_ok && echo "== calico ok after restart" || { echo "== CALICO STILL BROKEN: stopping"; exit 1; }
fi

CANDIDATES="configmap_drift missing_configmap missing_service liveness_probe_too_aggressive readiness_probe_misconfiguration wrong_dns_policy rolling_update_misconfigured cfs_cpu_throttling"
mkdir -p runs/heldout_validation
PASSED=""
n=0
for c in $CANDIDATES; do
  [ "$n" -ge 4 ] && break
  late && { echo "== DEADLINE during validation"; break; }
  id="${c}_hotel_reservation"
  echo "== validate $id $(date)"
  (cd SREGym && uv run python tests/integration/validate_problem.py --problem "$id" --profile svelte \
     --summary ../runs/heldout_validation/$c.md --json-summary ../runs/heldout_validation/$c.json) \
     > runs/heldout_validation/$c.log 2>&1
  rc=$?
  echo "== validate $id rc=$rc $(grep -E 'Result:' runs/heldout_validation/$c.log | tail -1)"
  if [ $rc -eq 0 ]; then PASSED="$PASSED $id"; n=$((n+1)); fi
  # a failed validation can leave the app namespace behind
  k get ns hotel-reservation >/dev/null 2>&1 && { echo "   (removing leftover hotel-reservation namespace)"; k delete ns hotel-reservation --wait=true --timeout=300s >/dev/null 2>&1; }
done
PASSED="${PASSED# }"
echo "== held-out set ($n): $PASSED"
[ "$n" -ge 2 ] || { echo "== fewer than 2 held-out problems passed: stopping"; exit 1; }
echo "$PASSED" > runs/heldout_validation/HELDOUT.txt

HELDOUT="$PASSED" bash runs/queue_heldout.sh
echo "== codex heldout exit=$?"
if ! late; then
  HELDOUT="$PASSED" HELDOUT_AGENT=claudecode HELDOUT_REPS=1 bash runs/queue_heldout.sh
  echo "== claudecode heldout exit=$?"
fi
echo "== MONDAY QUEUE COMPLETE $(date)"
