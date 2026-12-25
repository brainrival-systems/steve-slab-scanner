#!/bin/bash
# The live card overlay with the DJI Osmo Pocket 3 as the camera. Double-click this file.
# Same as "Start webcam test.command", with the Osmo chosen when it is there. Without it, OBS and the control panel still open:
# choose a camera at the top of the control panel, or plug the Osmo in (Webcam on its screen) and it is taken by itself.
exec "$(dirname "$0")/Start webcam test.command" osmo
