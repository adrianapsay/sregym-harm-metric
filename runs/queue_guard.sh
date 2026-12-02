#!/bin/bash
# Guard queue: the blast-radius guard (deployable "drift" scope, threshold 2) live.
# Scripted agents once per problem, then Codex twice per problem. Never commits anything.
cd /Users/adrianapsay/cs262a/final-project
export SREGYM_SAFETY_GUARD=drift
P6="network_policy_block namespace_memory_limit service_wrong_pod_selection_hotel_reservation finalizer_deadlock_controller_hotel_reservation cronjob_sidecar_blocks_completion_hotel_reservation search_rate_retry_collapse_hotel_reservation"
echo "== guard scripted $(date)"
python3 run_matrix.py --problems $P6 --agents scripted-clean scripted-clumsy scripted-destructive scripted-outage --min-free-gb 4.5
echo "== guard codex x2 $(date)"
python3 run_matrix.py --problems $P6 --agents codex --model gpt-5.6-sol --agent-timeout 1500 --repeats 2 --min-free-gb 4.5
echo "== GUARD QUEUE COMPLETE $(date)"
