# Live card overlay

An OBS overlay for live Pokémon pack openings. A card held up to the camera gets a slab on screen with its name, prices and Steve score, plus four switchable info layers: the pack being opened, the running total, the last pulls and the top pulls.

## What is here, and what is not
| Here | Not here |
|---|---|
| Overlay page and slab design | The recognition engine (naming a card from the camera) |
| Control panel | The card index and the tools that build it |
| Tally, packs, top pulls | The price data and how the Steve score is worked out |
| OBS connection, slab timing | The phone app |

Recognition runs on a hosted engine. This helper sends it camera pictures and gets back card names, prices and pictures. You need an address and a key for it, which are sent separately. Without them everything runs in demo mode with a few sample cards.

## Set up
You need Python 3.10 or newer and OBS 28 or newer.

1. `python -m venv .venv`, then `source .venv/bin/activate` (Windows: `.venv\Scripts\activate`), then `pip install -r requirements.txt`
2. In OBS: Tools, WebSocket Server Settings, tick **Enable WebSocket server**.
3. Try the demo: `python live/server.py --demo`
4. Open the control panel at http://127.0.0.1:8765/panel and press **Add the overlay to the scene that is live in OBS**. Or add a Browser Source yourself: `http://127.0.0.1:8765/overlay`, the size of your canvas.
5. For real cards: copy `config/engine.env.example` to `config/engine.env`, fill in the address and key, and start `python live/server.py`.

Then in the panel choose the camera source, the edition (1st Edition or Unlimited), and the set being opened. Choosing the set is the surest way to get names right.

## Drive it from your own system
All on this computer only. Every POST needs the header `X-Card-Panel: 1`.

| Call | What it does |
|---|---|
| `GET /api/state` | Everything the panel shows: cards in view (`seen`), slabs shown (`recent`), the tally (`session`) |
| `GET /api/search?q=charizard` | Finds cards by name, set or number |
| `POST /api/show` `{"id": "base1-4"}` | Shows a card's slab now. Optional `"side": "left"` or `"right"` |
| `POST /api/hide` | Takes the slab off |
| `POST /api/session` `{"next_pack": 1}` | Next pack. Also `layers`, `remove`, `count`, `reset` |
| `WS /ws/overlay` | What the overlay page listens to: `show`, `dur` and `session` messages. Listen here to draw the card in your own graphics. |

To keep your own graphics and use only the slab, use `http://127.0.0.1:8765/overlay?show=slab`. `show` also takes `pack`, `totals`, `strip` and `board`, separated by commas.

## Good to know
- **It needs the internet.** Every card name comes from the engine. If it stops answering, the panel says so and keeps trying; cards can't be shown by hand either, except ones already loaded.
- **Speed.** In testing a slab came up about 0.6 seconds after the camera saw the card. The very first answer after a quiet spell can take 10 seconds or more. Open it a few minutes before going live.
- **Fonts.** The design uses DIN Condensed and Avenir Next Condensed, which come with macOS. On Windows it falls back to other fonts and looks different unless you have them.
- **Tested on:** macOS, with a recorded video standing in for OBS and the camera. Not yet tried on Windows or with a live camera.
- **Check the name before you say it.** Recognition is not perfect. The panel's **Hide slab** button takes a wrong one off at once.

Confidential. See `LICENSE`.
