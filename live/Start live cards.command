#!/bin/bash
# Live card overlay for your own stream. Double-click this file to start.
# It starts the card helper, opens OBS with your own scenes, and opens the control panel in your browser.
# First time: in the control panel choose your camera source, then press "Add the overlay to the scene that is live in OBS".
# Quit OBS when you are done and the helper stops too.
cd "$(dirname "$0")/.." || exit 1
PY=/Library/Frameworks/Python.framework/Versions/3.13/bin/python3; [ -x "$PY" ] || PY=python3
URL=http://127.0.0.1:8765
if curl -s -m 2 -o /dev/null "$URL/status"; then echo "The card helper is already running in another window (it may be the phone app's). Close that one first. The phone app can be switched on again from the control panel."; exit 1; fi
"$PY" live/obs_setup.py websocket status | grep -q "ON" || { echo "OBS's WebSocket server is off, so the helper cannot see your camera."; echo "Quit OBS, run:  python3 live/obs_setup.py websocket on   and start this again."; exit 1; }
"$PY" live/server.py & HELPER=$!
trap 'kill $HELPER 2>/dev/null; wait $HELPER 2>/dev/null' EXIT
for i in $(seq 1 90); do
  curl -s -m 2 -o /dev/null "$URL/status" && break
  kill -0 $HELPER 2>/dev/null || { echo "The card helper could not start. The lines above say why."; exit 1; }
  sleep 1
done
echo "Opening OBS and the control panel. Quit OBS when you are done."
[ -n "$NO_PANEL" ] || open "$URL/panel"
open -W -a OBS
