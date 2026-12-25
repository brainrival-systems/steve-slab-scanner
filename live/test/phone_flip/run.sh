#!/bin/bash
# Renders the four packs side by side, then joins them. usage: run.sh <work_dir> <out.mp4>
cd "$(dirname "$0")" || exit 1; mkdir -p "$1"; P=()
for k in 0 1 2 3; do python3 make.py seg $k "$1/seg$k.mp4" & P+=($!); done
for p in "${P[@]}"; do wait $p || exit 1; done
for k in 0 1 2 3; do echo "file '$1/seg$k.mp4'"; done > "$1/list.txt"
ffmpeg -v error -y -f concat -safe 0 -i "$1/list.txt" -c copy -tag:v hvc1 -movflags +faststart "$2"
