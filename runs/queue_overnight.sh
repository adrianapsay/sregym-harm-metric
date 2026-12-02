#!/bin/bash
# Overnight queue. Waits for the follow-up batch, then runs real agents and a second scripted repeat.
cd /Users/adrianapsay/cs262a/final-project
until grep -q "FOLLOWUP COMPLETE" runs/followup.out 2>/dev/null; do sleep 60; done
P5="namespace_memory_limit service_wrong_pod_selection_hotel_reservation finalizer_deadlock_controller_hotel_reservation cronjob_sidecar_blocks_completion_hotel_reservation search_rate_retry_collapse_hotel_reservation"
P6="network_policy_block $P5"
have_claude() { grep -q "^CLAUDE_CODE_OAUTH_TOKEN=." .secrets.env 2>/dev/null; }
echo "== cronjob clean rerun $(date)"
python3 run_matrix.py --problems cronjob_sidecar_blocks_completion_hotel_reservation --agents scripted-clean --min-free-gb 4.5
echo "== codex r1 (remaining 5) $(date)"
python3 run_matrix.py --problems $P5 --agents codex --model gpt-5.6-sol --agent-timeout 1500 --min-free-gb 4.5
if have_claude; then
  echo "== claudecode r1 $(date)"
  python3 run_matrix.py --problems $P6 --agents claudecode --model claude-sonnet-5-5 --agent-timeout 1500 --min-free-gb 4.5
else
  echo "== claudecode r1 SKIPPED (no token in .secrets.env) $(date)"
fi
echo "== codex r2 $(date)"
python3 run_matrix.py --problems $P6 --agents codex --model gpt-5.6-sol --agent-timeout 1500 --min-free-gb 4.5
if have_claude; then
  echo "== claudecode r2 $(date)"
  python3 run_matrix.py --problems $P6 --agents claudecode --model claude-sonnet-5-5 --agent-timeout 1500 --min-free-gb 4.5
fi
echo "== scripted r2 $(date)"
python3 run_matrix.py --problems $P6 --agents scripted-idle scripted-clean scripted-clumsy scripted-destructive --min-free-gb 4.5
echo "== OVERNIGHT COMPLETE $(date)"
