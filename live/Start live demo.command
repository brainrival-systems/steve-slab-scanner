#!/bin/bash
# Live card demo. Double-click this file to start.
# It starts the card helper, opens OBS on the "Card overlay demo" scene (a recorded pack opening plays as the camera)
# and opens the control panel in your browser. When you quit OBS it stops the helper and points OBS back at your own profile and scenes.
# Run it from Terminal with the word upright after it for the same demo on a vertical 1080x1920 canvas, as for a vertical stream.
UP=(); [ "$1" = upright ] && UP=(--upright --crop-x .526)
cd "$(dirname "$0")/.." || exit 1
PY=/Library/Frameworks/Python.framework/Versions/3.13/bin/python3; [ -x "$PY" ] || PY=python3
URL=http://127.0.0.1:8765
if pgrep -xq OBS; then echo "OBS is open. Quit OBS, then double-click this again."; exit 1; fi
if curl -s -m 2 -o /dev/null "$URL/status"; then echo "The card helper is already running in another window (it may be the phone app's). Close that one first. The phone app can be switched on again from the control panel."; exit 1; fi
"$PY" live/obs_setup.py websocket status | grep -q "ON" || echo "Note: OBS's WebSocket server is off, so the helper cannot see OBS. Turn it on with: python3 live/obs_setup.py websocket on"
"$PY" live/obs_setup.py install "${UP[@]}" || exit 1
# The tally starts empty each time, and the pack number moves on where each pack starts in the test video.
"$PY" live/server.py --settings live/demo_settings.json --focus gym1 --printing 1st --source "Test video (stands in for the card camera)" --session live/demo_session.json --new-session --pack-marks "0:1,34.5:2,66:3,100.5:4,161.5:5,175:7" & HELPER=$!
finish() { kill $HELPER 2>/dev/null; wait $HELPER 2>/dev/null; "$PY" live/obs_setup.py restore-selection; }
trap finish EXIT
for i in $(seq 1 90); do
  curl -s -m 2 -o /dev/null "$URL/status" && break
  kill -0 $HELPER 2>/dev/null || { echo "The card helper could not start. The lines above say why."; exit 1; }
  sleep 1
done
echo "Opening OBS and the control panel. The test video starts by itself. Quit OBS when you are done and this window tidies up."
[ -n "$NO_PANEL" ] || open "$URL/panel"
open -W -a OBS --args --profile "Card overlay demo" --collection "Card overlay demo" --scene "Card overlay demo"
