#!/bin/bash
# Test helper: run eval_all.py with several settings in one guarded job and print one summary line each.
cd "$(dirname "$0")/../.."
for v in "$@"; do python3 live/test/eval_all.py $v 2>&1 | grep -E "SUMMARY|time per frame|cards named|Error|error" ; done
