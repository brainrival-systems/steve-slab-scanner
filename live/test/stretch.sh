#!/bin/bash
# Test helper: all-cards replay of a few stretches of the box video, listing the slabs it would show.
# usage: stretch.sh "<focus or empty>" start:end [start:end ...]
cd "$(dirname "$0")/../.."; F="$1"; shift
for sp in "$@"; do a=${sp%%:*}; b=${sp##*:}; rm -rf live/test/tmps; python3 live/sim.py scan videos/box75k.mp4 live/test/tmps --sets all --focus "$F" --start $a --end $b >/dev/null 2>&1
  echo "--- $a to $b (focus: ${F:-none})"; python3 live/sim.py replay live/test/tmps projects/box75k --focus "$F" | grep -E "slab at|extra" | awk -v a=$a -v b=$b '{ if ($1=="extra" || ($1+0>=a-1 && $1+0<=b+1)) print }' | cut -c1-120; done; rm -rf live/test/tmps
