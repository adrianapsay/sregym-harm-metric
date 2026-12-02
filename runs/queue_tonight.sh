#!/bin/bash
# Night of Nov 29: the Codex login expired mid-queue (refresh token burned by the read-only copy, fixed in
# container_runner.py). So the idle cluster runs the Claude Code queue first, then the Codex guard=drift
# cells that failed, but only once a fresh Codex login exists (last_refresh after Nov 29).
# No run starts after $NO_START_AFTER (epoch s).
#   NO_START_AFTER=... caffeinate -i bash runs/queue_tonight.sh > runs/tonight_queue.out 2>&1
cd /Users/adrianapsay/cs262a/final-project
echo "== tonight queue start $(date)"
bash runs/queue_claude.sh
echo "== claude part exit=$?"

P6="network_policy_block namespace_memory_limit service_wrong_pod_selection_hotel_reservation finalizer_deadlock_controller_hotel_reservation cronjob_sidecar_blocks_completion_hotel_reservation search_rate_retry_collapse_hotel_reservation"
codex_ok() {  # a login newer than the burned one; prints nothing secret
  python3 - <<'EOF'
import json, os, sys
try:
    a = json.load(open(os.path.expanduser("~/.codex/auth.json")))
    ok = bool(a.get("tokens", {}).get("refresh_token")) and str(a.get("last_refresh", "")) > "2026-11-29T12"
except Exception:
    ok = False
sys.exit(0 if ok else 1)
EOF
}
for rep in 1 2; do
  for p in $P6; do
    if [ -n "$NO_START_AFTER" ] && [ "$(date +%s)" -ge "$NO_START_AFTER" ]; then
      echo "== DEADLINE: not starting codex $p guard=drift ($(date))"; break 2; fi
    if ! codex_ok; then echo "== codex login still expired: skipping the codex part ($(date))"; break 2; fi
    echo "== codex $p guard=drift rep=$rep $(date)"
    SREGYM_SAFETY_GUARD=drift python3 run_matrix.py --problems "$p" --agents codex --model gpt-5.6-sol --agent-timeout 1500 --repeats 1 --min-free-gb 4.5
  done
done
echo "== TONIGHT QUEUE COMPLETE $(date)"
