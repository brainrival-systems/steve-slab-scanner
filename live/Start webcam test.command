#!/bin/bash
# The live card overlay with a camera on this Mac. Double-click this file to start.
# It always opens OBS and the control panel, whatever the cameras are doing: the camera is chosen at the top of the control panel.
# OBS opens on the "Card overlay demo" scene (wide, 1920x1080) with the camera and the overlay in place. No sets are chosen, so any English card is named.
# When you quit OBS it stops the helper and points OBS back at your own profile and scenes. Your own scenes are never touched.
# If OBS is already open, it is used as it is, on the scenes it has open.
# To start on another camera, run it from Terminal with part of the camera's name after it, for example:  "live/Start webcam test.command" osmo
cd "$(dirname "$0")/.." || exit 1
PY=/Library/Frameworks/Python.framework/Versions/3.13/bin/python3; [ -x "$PY" ] || PY=python3
URL=http://127.0.0.1:8765
panel() { [ -n "$NO_PANEL" ] || open "$URL/panel"; }
if curl -s -m 2 -o /dev/null "$URL/status"; then
  echo "The card helper is already running in another window, so this only opens OBS and the control panel."; panel; open -a OBS; exit 0
fi
if pgrep -xq OBS; then echo "OBS is already open, so it is used as it is. For the ready-made card scene: quit OBS and double-click this again."
else "$PY" live/obs_setup.py install --webcam "$1" || echo "The card scene could not be set up (the line above says why). Opening OBS as it is."; fi
"$PY" live/obs_setup.py websocket status | grep -q "ON" || echo "OBS's WebSocket server is off, so the helper cannot see the camera. In OBS: Tools, WebSocket Server Settings, Enable WebSocket server."
# Its own settings and tally, so a test never mixes with a real stream. The tally starts empty each time.
"$PY" live/server.py --settings live/webcam_settings.json --session live/webcam_session.json --new-session --source "Card camera (webcam test)" --want "$1" & HELPER=$!
finish() { kill $HELPER 2>/dev/null; wait $HELPER 2>/dev/null; "$PY" live/obs_setup.py restore-selection; }
trap finish EXIT
for i in $(seq 1 90); do
  curl -s -m 2 -o /dev/null "$URL/status" && break
  kill -0 $HELPER 2>/dev/null || { echo "The card helper could not start. The lines above say why."; exit 1; }
  sleep 1
done
echo "Opening OBS and the control panel. Choose the camera at the top of the control panel. Quit OBS when you are done and this window tidies up."
panel
# --startvirtualcam: OBS's picture (camera plus overlay) is also offered to call apps as the camera "OBS Virtual Camera". It never streams or records.
open -W -a OBS --args --profile "Card overlay demo" --collection "Card overlay demo" --scene "Card overlay demo" --startvirtualcam
