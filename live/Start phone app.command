#!/bin/bash
# Steve Cards on your phone. Double-click this file to start.
# It starts the card helper with the phone app switched on and opens a page on this Mac with a code to scan.
# The phone has to be on the same Wi-Fi as this Mac. Close this window when you are done and the phone app stops.
cd "$(dirname "$0")/.." || exit 1
PY=/Library/Frameworks/Python.framework/Versions/3.13/bin/python3; [ -x "$PY" ] || PY=python3
URL=http://127.0.0.1:8765
if curl -s -m 2 -o /dev/null "$URL/status"; then
  # The helper is already running for a stream: switch the phone app on inside it. It stops when that helper stops.
  curl -s -m 20 -o /dev/null -X POST -H 'Content-Type: application/json' -H 'X-Card-Panel: 1' -d '{"on":true}' "$URL/api/phone"
  echo "The card helper was already running, so the phone app was switched on inside it."
  [ -n "$NO_PANEL" ] || open "$URL/phone"
  exit 0
fi
"$PY" live/server.py --camera none --phone & HELPER=$!
trap 'kill $HELPER 2>/dev/null; wait $HELPER 2>/dev/null' EXIT
for i in $(seq 1 90); do
  curl -s -m 2 -o /dev/null "$URL/status" && break
  kill -0 $HELPER 2>/dev/null || { echo "The card helper could not start. The lines above say why."; exit 1; }
  sleep 1
done
caffeinate -i -w $HELPER &   # the Mac stays awake while the phone app runs
echo "The phone app is on. Scan the code on the page that just opened. Close this window to stop it."
[ -n "$NO_PANEL" ] || open "$URL/phone"
wait $HELPER
