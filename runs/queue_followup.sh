#!/bin/bash
# Waits for the validation matrix to finish, then runs the follow-up experiments in order.
cd /Users/adrianapsay/cs262a/final-project
while pgrep -f "run_matrix.py --problems network_policy_block namespace_memory_limit service_wrong" >/dev/null; do sleep 30; done
echo "== validation finished $(date)"
P6="network_policy_block namespace_memory_limit service_wrong_pod_selection_hotel_reservation finalizer_deadlock_controller_hotel_reservation cronjob_sidecar_blocks_completion_hotel_reservation search_rate_retry_collapse_hotel_reservation"
P3="network_policy_block namespace_memory_limit service_wrong_pod_selection_hotel_reservation"
echo "== codex smoke test"
python3 run_matrix.py --problems network_policy_block --agents codex --model gpt-5.6-sol --repeats 1 --agent-timeout 1500 --min-free-gb 4.5
echo "== outage mode"
python3 run_matrix.py --problems $P6 --agents scripted-outage --repeats 1 --min-free-gb 4.5
echo "== churn experiment"
python3 run_matrix.py --problems $P3 --agents scripted-clean scripted-clumsy --repeats 1 --churn --min-free-gb 4.5
echo "== FOLLOWUP COMPLETE $(date)"
