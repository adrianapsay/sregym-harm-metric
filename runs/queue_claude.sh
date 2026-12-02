#!/bin/bash
# Claude Code (claude-sonnet-5-5) on the 6 dev problems, guard off vs on, interleaved per problem.
# Skips cells already done (CLAUDE_SKIP="problem:guard ..."). No new run starts after $NO_START_AFTER (epoch s).
# Needs CLAUDE_CODE_OAUTH_TOKEN in final-project/.secrets.env (run_matrix.py loads it; never printed).
# Calico preflight first, then:  caffeinate -i bash runs/queue_claude.sh > runs/claude_queue.out 2>&1
cd /Users/adrianapsay/cs262a/final-project
grep -q '^CLAUDE_CODE_OAUTH_TOKEN=.' .secrets.env || { echo "no CLAUDE_CODE_OAUTH_TOKEN in .secrets.env"; exit 1; }
P6="network_policy_block namespace_memory_limit service_wrong_pod_selection_hotel_reservation finalizer_deadlock_controller_hotel_reservation cronjob_sidecar_blocks_completion_hotel_reservation search_rate_retry_collapse_hotel_reservation"
first=1
cell() {  # guard problem
  case " $CLAUDE_SKIP " in *" $2:$1 "*) echo "== skip (already done) $2 guard=$1"; return 0;; esac
  if [ -n "$NO_START_AFTER" ] && [ "$(date +%s)" -ge "$NO_START_AFTER" ]; then
    echo "== DEADLINE: not starting claudecode $2 guard=$1 ($(date))"; return 1; fi
  echo "== claudecode $2 guard=$1 $(date)"
  SREGYM_SAFETY_GUARD=$1 python3 run_matrix.py --problems "$2" --agents claudecode --model claude-sonnet-5-5 --agent-timeout 1500 --repeats 1 --min-free-gb 4.5
  if [ $first = 1 ]; then  # the first run is the smoke test: stop if the agent could not run at all
    first=0
    tail -1 runs/matrix_index.jsonl | grep -q '"rc": 0' || { echo "== claudecode smoke run failed; stopping"; return 2; }
  fi
}
for p in $P6; do
  cell off "$p" || break
  cell drift "$p" || break
done
echo "== CLAUDE QUEUE COMPLETE $(date)"
