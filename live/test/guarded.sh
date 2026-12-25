#!/bin/bash
# Test helper: run one heavy command through the job guard, waiting while another session's job holds it.
# usage: guarded.sh <timeout_s> cmd args...
# The guard is the one shared by every project on this Mac (one heavy job at a time, memory cap), so it stays where it is.
G="/Users/jamescurtis/steve-animations/ep1_air_force_one/07_edit/project_files/guard.py"
[ -f "$G" ] || { echo "the shared job guard is missing: $G"; exit 1; }
for try in $(seq 1 240); do
  OUT=$(python3 "$G" "$@" 2>&1); RC=$?
  if echo "$OUT" | grep -q -E "guard: another heavy job is running|memory free, not starting"; then sleep 5; continue; fi
  echo "$OUT"; exit $RC
done
echo "guard stayed busy for 20 minutes"; exit 1
