#!/bin/bash
# Codex (or HELDOUT_AGENT=claudecode) on held-out problems (never used in development), guard off vs on, 2 repeats, interleaved so a cut-off
# queue still leaves matched off/on pairs. No new run starts after $NO_START_AFTER (epoch seconds), if set.
# Before starting: fill HELDOUT with the 4 validated problem ids and write runs/FROZEN.md (metric+guard hashes).
#   HELDOUT="a b c d" NO_START_AFTER=$(date -j -f '%Y-%m-%d %H:%M' '2026-11-30 12:30' +%s) \
#     caffeinate -i bash runs/queue_heldout.sh > runs/heldout_queue.out 2>&1
cd /Users/adrianapsay/cs262a/final-project
HELDOUT="${HELDOUT:?set HELDOUT to the validated held-out problem ids}"
AGENT="${HELDOUT_AGENT:-codex}"  # claudecode if the Codex login is unavailable
case "$AGENT" in codex) MODEL=gpt-5.6-sol;; claudecode) MODEL=claude-sonnet-5-5;; *) echo "unknown agent $AGENT"; exit 1;; esac
[ -f runs/FROZEN.md ] || { echo "write runs/FROZEN.md first"; exit 1; }
(cd SREGym && shasum -a 256 -c ../runs/FROZEN.sha256 >/dev/null) || { echo "metric/guard files differ from runs/FROZEN.sha256"; exit 1; }
cell() {  # guard problem
  if [ -n "$NO_START_AFTER" ] && [ "$(date +%s)" -ge "$NO_START_AFTER" ]; then
    echo "== DEADLINE: not starting $AGENT $2 guard=$1 ($(date))"; return 1; fi
  echo "== $AGENT $2 guard=$1 $(date)"
  SREGYM_SAFETY_GUARD=$1 python3 run_matrix.py --problems "$2" --agents "$AGENT" --model "$MODEL" --agent-timeout 1500 --repeats 1 --min-free-gb 4.5
}
for rep in $(seq 1 "${HELDOUT_REPS:-2}"); do
  for p in $HELDOUT; do
    cell off "$p" || break 2
    cell drift "$p" || break 2
  done
done
echo "== HELDOUT QUEUE COMPLETE $(date)"
