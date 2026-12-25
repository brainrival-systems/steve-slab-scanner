# Steve Slab Scanner

A live OBS overlay for SteveWillDoIt's pack openings. It watches the card camera, names each card as it comes up, and pops a CGC-style slab onto the stream with its prices and Steve score. Around it run four switchable info layers (the pack being opened, the running total, the last pulls, the top pulls), and a phone app does the same slab from a phone's camera.

This folder was split off on 21 Dec 2026 from `steve-animations/card_system`, which still makes the edited YouTube videos with slabs (the steve-cards skill). From here on, the live overlay is built in this folder.

## Start here
- **Your own stream:** double-click `live/Start live cards.command`.
- **Demo without a camera:** double-click `live/Start live demo.command` (wide). For the vertical canvas, run `"live/Start live demo.command" upright` in Terminal.
- **Try it with this Mac's camera:** double-click `live/Start webcam test.command` (wide, any English card).
- **With the Osmo Pocket 3, or any camera:** double-click `Card Scanner.command` on the Desktop (the same as `live/Start with Osmo camera.command`). OBS and the control panel always open, camera or not. The Osmo is taken by itself when it is plugged in with Webcam chosen on its screen; any other camera is picked at the top of the control panel. If OBS is already open it is used as it is.
- **Phone app:** double-click `live/Start phone app.command`.
- **Control panel** while the helper runs: http://127.0.0.1:8765/panel

## What is in this folder
- `live/`: the helper (`server.py`), card recognition and slab timing (`core.py`), the tally behind the info layers (`session.py`), OBS link and setup (`obs.py`, `obs_setup.py`), the phone app (`phone.py`), web pages in `live/web/` (overlay, control panel, phone), launchers, tests in `live/test/`, proof pictures and clips in `live/proof/`.
- `live/web/overlay.html` and `live/web/slab.html`: the stream overlay since 24 Dec 2026: near-black cards, white blocks, extra-wide titles, monospaced prices (Geist, in `live/web/fonts/`), snow and tiny lights. The cream and yellow overlay before it is kept: set the OBS browser source to `http://127.0.0.1:8765/overlay_classic`.
- `tools/graphic.html`: the older cream slab (edited videos, phone app). `tools/scan.py`, `tools/lookup.py`: picture matching and price lookups.
- `config/`: Steve score weights, graded comps, the place for an API key (`keys.env`, copy `keys.env.example`).
- `cache/`: the card pictures and search index for all 22,120 English cards (about 1 GB), plus looked-up prices.
- `videos/`, `projects/box75k/timeline.json`: the test videos and the hand-checked card list the tests compare against.

## On GitHub
This whole project is the private repository `brainrival-systems/steve-slab-scanner` (since 25 Dec 2026). It holds the recognition engine and the prices, so don't give a client access to it: they get `live-card-overlay`, described below.

Left out of GitHub, so these exist only on this Mac:
- `cache/` (about 1 GB). To rebuild it: `python3 live/catalog.py`, then `python3 -I live/index_all.py`.
- `videos/`, `live/recordings/`, `live/demo_reel.mp4` and every other video. These can't be rebuilt from the code, and the demo needs `live/demo_reel.mp4`.
- Keys and private links: `config/keys.env`, `live/phone/`, `hosted/private/`.
- This Mac's own OBS settings copies, logs, and `hosted/site/` (made by `python3 hosted/make.py`).

## The shareable copy
`python3 share/make.py` puts together `share/repo/`, which is on GitHub as the private repository `brainrival-systems/live-card-overlay` (22 Dec 2026). It has the overlay, control panel, tally and OBS connection, and asks the hosted engine for card names and prices. Recognition, the index, prices, the score and the phone app are left out on purpose, and the script stops if any of them, or a key, turns up. Its own files are in `share/files/`; edit there, run the script, then commit and push from `share/repo/`.

## Testing
- `python3 live/test/session_test.py`: the tally and slab-return rules (36 checks, no helper needed).
- `live/test/obs_session.py`: one full OBS session on the demo scene for any test command, with OBS and the helper always put back afterwards. Heavy runs go through `live/test/guarded.sh`, which uses the job guard shared by every project on this Mac.
- `live/test/obs_stage.py`: `live` (count by itself), `stage` (full-size stills at chosen video moments), `watch` (the pause rule over a long stretch, with a local recording).
- `videos/base_set_flip_test_phone.mp4`: a 100-second phone video of four made-up 1st Edition Base Set packs (44 cards) flipped at Steve's pace, to play on a phone in front of the camera. Made by `live/test/phone_flip/run.sh`; the answers are in `live/test/phone_flip/timeline.json`. On 23 Dec 2026 `check.py` there filmed it with a pretend camera, near and far, with Base Set chosen: 44 of 44 named both times, slab after a median 0.35 s. It shows the same pictures the index was built from, so it is easier than real cards.
- `live/test/mock_helper.py` with `overlay_shots.mjs`: quick looks at the overlay in a headless browser without loading the card index.

## Where the numbers come from
- Raw: TCGplayer market price through TCGdex. Free, no key, refreshed daily.
- Graded: PokemonPriceTracker when a key is in `config/keys.env` (copy `keys.env.example`). The online copy reads the same key from a Vercel environment variable, `PPT_API_KEY`. As of 22 Dec 2026 this route is tested only with made-up replies, not with a real key. It gives up after 4 seconds, so a slow service can't hold a slab back for long, and it leaves 1st Edition, unlimited and reverse prices blank when their sales aren't listed separately. Rows in `graded_comps.csv` always win.
- PSA 10 for other sets (since 22 Dec 2026): `config/psa10_public.csv`, 7,733 cards, taken from PokeTrace's open PSA 10 list. It only fills in where the two sources above have nothing. To refresh it (about 25 minutes per list): delete `cache/psa10_public.jsonl` and `cache/psa9_public.jsonl`, then `python3 tools/psa10_public.py collect psa-10`, the same with `psa-9`, then `python3 tools/psa10_public.py build`. Restart the card helper afterwards; the online copy needs a redeploy.
  - **How far to trust it:** of 120 kept Gym Heroes prices that could be compared with PriceCharting, 106 were within a factor of two and 115 within three; the worst were 0.27 and 7.5 times. Treat them as rough.
  - A price is left blank when it doesn't fit the card's PSA 9 price (3 to 15 times for sets up to 2007, 1.3 to 12 times after), when there is no PSA 9 price, or when it is under 1.5 times the raw price.
  - Anything over $10,000 is held back in `config/psa10_to_check.csv`. On 22 Dec 2026 the first 217 were checked against real sales: `config/psa10_real_sales.csv` has the sale, date, place and link for each. 102 had a sale in the last six months backed by a second sale within a factor of two, and are now in `graded_comps.csv`; the rest stay blank.
  - To switch all of these off: rename `config/psa10_public.csv` and restart the helper. Gym Heroes keeps its own prices.
  - PokeTrace's terms: free access is for personal, non-commercial use; commercial use is on its paid plans.
- The 9 reads "GRADE 9" when the source mixes graders (PriceCharting pools PSA, CGC and others) and "PSA 9" only when the price is PSA alone. PSA 10 is always PSA alone.
- Nothing is ever made up. If a price is missing, that row is left off the graphic.

## Live in OBS
**For your own stream:** double-click `live/Start live cards.command`. It starts the card helper, opens OBS with your own scenes, and opens the control panel in your browser. The first time, do two things in the control panel: choose your camera source, then press "Add the overlay to the scene that is live in OBS". Quit OBS when you're done and the helper stops too.

**To see it work without a camera:** double-click `live/Start live demo.command`. OBS opens on a demo scene where a recorded pack opening plays as the camera. Quit OBS and it puts OBS back on your own profile and scenes. For the vertical version (1080x1920, like your own "Untitled" profile), run it from Terminal with the word upright after it: `"live/Start live demo.command" upright`.

**To try it with a camera on this Mac:** double-click `live/Start webcam test.command`. OBS opens on the same demo scene, wide (1920x1080), with this Mac's built-in camera and the overlay already in place. No sets are chosen, so any English card is named. It keeps its own settings and tally (`live/webcam_settings.json`, `live/webcam_session.json`), and the tally starts empty each time. It also switches on OBS's virtual camera, so a call app can show the picture with the overlay: choose "OBS Virtual Camera" as the camera in the call. Quit OBS and it puts OBS back on your own profile and scenes. For another camera, run it from Terminal with part of the camera's name after it: `"live/Start webcam test.command" osmo`. First run on 21 Dec 2026: OBS showed the MacBook Air camera at 1920x1080 with the overlay on top and the helper read its pictures; no card had been held up to it yet.

### Control panel
It lives at http://127.0.0.1:8765/panel while the helper runs. To keep it inside OBS, add that address under View > Docks > Custom Browser Docks.
- **Hide slab** takes the slab off now. **Auto** switches automatic slabs on and off.
- **Show a card yourself:** type part of a name, press Show. This is the fix for a card it missed.
- **In view right now** lists what it recognizes. When the same picture exists in other sets (energy cards, reprints, holo and non-holo twins), those are one press away.
- **Recent slabs** can be shown again.
- **Edition to price** (1st Edition or unlimited, for old sets) and **Hide cards worth less than** a dollar amount.
- **Sets being opened:** optional, and the surest way to get names right. With "Only name cards from these sets" ticked, nothing outside them is named. Unticked, any English card is named and these sets win when a picture exists in several.

### Stream info on screen
The same overlay page draws four more layers. Each has its own switch under "Stream info on screen" in the control panel, so nothing changes in OBS.
- **Pack:** top left. The pack number ("4 of 36" when you give the box size), the set, one mark per card pulled from this pack (circle common, diamond uncommon, star rare, a yellow star for a holo) and what the pack is worth so far.
- **Total:** top right. A name of your choice, cards and packs so far, the best pull, and the raw value of everything counted.
- **Last pulls:** along the bottom. The last ten cards with their raw prices, newest on the left.
- **Top pulls:** on the right. The five best cards so far with raw and PSA 10 prices, and a bar per pack. It steps aside while a slab is on screen. It starts switched off; the other three start on.

A card is counted when its slab goes on. The numbers are raw prices, the same ones the slab shows.
- **Next pack** moves the pack number on (the minus button goes back). Or give a pause in seconds under "Names and numbers on screen", and a quiet spell that long after a pack's cards moves it on by itself. 25 seconds suited the box video: Steve's longest gap inside a pack was about 20 seconds and his shortest gap between packs about 35. The catch: if Steve flips back through a pack's cards after the number has moved on, those cards count again in the new pack and need a Remove. A pack where no card is read can't be noticed, so its number is skipped until someone presses Next pack.
- **On a vertical canvas** (taller than wide) the Pack and Total plates stack at the top, Last pulls holds eight cards, the slab sits low on the screen just above Last pulls, and Top pulls sits under the plates. There Top pulls covers much of the upper right, often Steve's face, so it is best switched on only now and then.
- **Remove** takes a wrongly counted card off. **Count**, next to Show in "Show a card yourself", adds a card the camera missed without a slab. **Again** in Recent slabs shows a slab once more without counting it twice.
- A card counts once per pack. If the camera sees it again, its slab comes back but the tally doesn't change (since 23 Dec 2026). It has to be out of view for about 5 seconds first, a new card's slab always goes ahead of it, and small cards lying on the table stay ignored. The same name misread from another set is treated as the same card.
- **Several cards in view:** the slab is for the most prominent one, the biggest and nearest the middle, and that card is counted if it is new to the pack. Clearly smaller cards around it (under half as prominent, `share` in `core.py`) get no slab and are not counted until they are the one held up. Cards of about the same size, a fan for example, get their slabs one after another, about a second each, for as long as they stay in view.
- The same card in a later pack counts again, because it can be a real second pull. Held up again within 30 seconds of being pulled it is not counted, even if the pack has moved on; after that, a look back at an old pack needs a Remove. Two identical cards in one pack count once: press Count for the second.
- A card under the "Hide cards worth less than" amount gets no slab but is still counted.
- **Start a new tally** clears the cards for a new stream. The tally is kept in `live/session.json`, so restarting the helper mid-stream loses nothing; one older than six hours is dropped at start.
- To switch a layer from OBS itself (a hotkey or a Stream Deck), add another Browser Source with the address `http://127.0.0.1:8765/overlay?show=totals` (or `pack`, `strip`, `board`, several with commas). That page draws only those layers, always on.

Screenshots and a short clip from OBS are in `live/proof/info_overlays/`.

### What it knows
- Every English card TCGdex has a picture of: 22,120 cards in 165 sets. Japanese cards are not included.
- Raw prices for any card with a TCGplayer price, looked up the first time a card shows and kept 12 hours.
- Graded prices: grade 9 and PSA 10 for Gym Heroes (`config/graded_comps.csv`), PSA 10 alone for about 7,700 cards from other sets (`config/psa10_public.csv`). The rest show the raw price alone.
- A graded price far below the raw price is left off (live and on the phone), since that is a mismatched record. Blaine's Moltres had such rows; they were replaced from its PriceCharting pages on 20 Dec 2026 (the old file is kept as `config/graded_comps.before_moltres_fix.csv`). Its 1st Edition PSA 10 ($17,400 listed) is left blank until the sales behind it are checked.
- 1st Edition prices only where TCGplayer lists one for that card. Base Set has none in that feed, so its 1st Edition prices come from `config/first_edition.csv` (ungraded, TCGplayer's own daily figures, made by `tools/base1_first_edition.py`) and `config/graded_comps.csv` (PSA 9 and PSA 10). As of 22 Dec 2026:
  - 94 of the 102 cards have an ungraded price. Blastoise, Charizard, Gyarados, Hitmonchan, Mewtwo, Raichu and Beedrill are blank on purpose (the listed figures are nowhere near real sales), and Machamp was never in packs.
  - The PSA 10 of 14 holos is a dated auction or eBay sale; Poliwrath and the cards from Beedrill (17) on use PokeTrace's list. Magneton's sale is from July 2025 and Blastoise's from March 2026.
  - A Red Cheeks Pikachu shows the ordinary 1st Edition Pikachu price. Its own PSA 10 sold for $43,200 on 20 Sep 2026.
  - A card without an ungraded price adds nothing to the running total. It still ranks in "Best pull" and "Top pulls", where its graded price is shown with its label.
- **Steve score for a card, live:** `config/steve_scores.json`, for example `{"gym1-14": 10}`.

### How it sees your camera
Through OBS's WebSocket server (in OBS: Tools > WebSocket Server Settings). It was switched on for this on 20 Dec 2026, with the password OBS made left in place. The helper reads that password from OBS's own settings each time and never shows or stores it. To switch it off again, quit OBS and run `python3 live/obs_setup.py websocket off`.

### Files
- `cache/all_en/img/`: the small card pictures (447 MB). `cache/all_en/index/`: the search index (526 MB). To rebuild after new sets come out: `python3 live/catalog.py`, then `python3 -I live/index_all.py`.
- `live/settings.json`: what you last chose in the control panel. `live/session.json`: the tally of the stream so far.
- `live/logs/`: one line per slab, with timings.
- Take the demo out of OBS: `python3 live/obs_setup.py remove`.

### How it did in testing (20 Dec 2026)
All on the $75,000 box video (Gym Heroes), played inside OBS as the camera. No physical camera has been tried yet.
- **Set chosen in the panel ("Only name cards from these sets"):** 46 of the 53 cards in the 3-minute demo reel got the right slab, including the Sabrina's Gengar at the reveal. Two more slabs were for cards shown a second time. The slab starts about a third of a second after the card shows.
- **Same setting, whole 12-minute video replayed at live speed:** 49 of 58 cards, plus 12 slabs for cards lying on the table or shown again.
- **No set chosen (any English card):** 34 of 51 right. One slab had the right picture from the wrong set (a Water Energy named as Base Set 2).
- **Control panel:** all 12 scripted button checks passed (hide, auto, show by hand, edition, minimum value, search, add overlay).

- **Stream info layers, demo reel in OBS, counting by itself:** 48 of the 53 cards counted on one run and 47 on another ($2,047 and $2,040 of $2,101), none wrong and none twice, every pack number right. The misses are cards flipped past in under a second. The pack numbers in the demo come from marks set for that video; on a real stream they come from the Next pack button or the pause rule.
- **Vertical canvas and the pause rule, in OBS:** the whole box video from just before pack 1 to just after the Gengar (205 to 660 s) on a 1080x1920 canvas, counting by itself, pause 25 s, no preset pack moments. The number moved seven times, every time in the quiet between packs, never in the middle of a pack's own cards; packs 1 to 5 and 7 got the right number. Pack 6's own cards were never read, so its number went to cards from pack 4 that Steve showed again. 55 cards ($2,115) were counted against 53 ($2,101) on the checked list: 3 were the same card counted twice because Steve showed it again after the number had moved on (two while looking back over pack 1, one Zubat later); 3 were pack 4 cards missed at the time and counted later under pack 6; 1 (a Fighting Energy) was never caught. The layout drew correctly in OBS, slabs included, and Top pulls stepped aside for every slab. Pictures, a sheet of each pack move and a clip are in `live/proof/vertical_and_pause/`.

- **First real camera, 23 Dec 2026:** the Osmo Pocket 3 in OBS, filming the flip-test video on a phone, no set chosen. 42 of the 44 cards got a slab on the first run and 43 on the second (Fire Energy missed both times, on screen for 0.4 s). Five of those 85 were named from another set with the same picture, which choosing the set prevents.
- **Once per pack and most prominent card, 23 Dec 2026:** on the recorded box video the count is unchanged (57) and 51 of 58 cards get a slab on time (49 before); 11 slabs are cards coming back, not counted. `live/test/phone_flip/spread.py` reads several real card pictures in one shot. Not yet tried in OBS with a real camera.

Known weak spots: cards lying on the table still set off slabs; foil glare can delay a holo by a second or two; a holo and its non-holo twin look the same to it; cards flipped faster than about one a second can be skipped.

On the second test video (other old sets, a small picture-in-picture camera, no set chosen) it named 25 cards in 200 seconds. By eye 22 look right and 3 could not be confirmed. Several came out under a sister set with the same picture: the packs look like Legendary Collection, and some cards were named as Fossil, Base Set 2, Jungle or Team Rocket. Choosing the set in the panel is the fix for that.

## On a phone
Point a phone's camera at a card and the phone shows the same slab, with the card's prices and Steve score. It is a web page the phone opens from this Mac, and it can sit on the Home Screen like an app.

**To start it:** double-click `live/Start phone app.command`. A page opens on the Mac with a QR code. Scan it with the phone's camera, on the same Wi-Fi as the Mac. Close the launcher's window to stop it. If the card helper is already running for a stream, the same launcher (or the "Phone app" row in the control panel) switches the phone app on inside it.

**What it needs:** the helper running on this Mac, and the phone on the same Wi-Fi (not a guest network). The card search is done on the Mac, because the card index is about 1 GB. Away from that Wi-Fi the app shows "Can't reach the card helper". A first version that works anywhere is described under "Online, on Vercel".

### First time on a phone
- The phone warns that the connection is not private, because the certificate that encrypts it was made on this Mac. On iPhone: Show Details, visit this website, Visit Website. On Android: Advanced, Proceed. Then allow the camera.
- **Home Screen icon on iPhone:** the phone has to trust the Mac's certificate first, or the icon opens to a blank screen. The steps are in the app under the settings button, "Put it on your Home Screen". That certificate can only vouch for names ending in .local and for home-network addresses, so it cannot be used against other websites.

### In the app
- **Camera on top, slab underneath.** A yellow outline shows the card it has named. The slab stays until the next card or until you put it away.
- **Tap the slab** for where each price comes from and its date, the 1st Edition or unlimited switch (the camera cannot see the stamp), and the same picture in other sets.
- **Recent cards** line up along the bottom with a running raw total. They are kept on the phone.
- **Search button:** find a card by name. **Picture button:** check a card, or several at once, from a photo. This also works when the camera is not available.
- **Settings button:** the sets you are opening (the surest way to get names right), edition, and the Home Screen steps.

### Privacy and safety
- Phones reach only the phone pages, on port 8766, and only with the private link. The control panel and OBS controls answer on this Mac alone.
- "Make a new link" on the Mac's phone page stops every phone using the old link.
- Pictures from a phone are looked at and thrown away. The log in `live/logs/` keeps card names and timings only.
- The link's key and certificate are in `live/phone/`. Do not share that folder.

### How it did in testing (20 Dec 2026)
No real phone has opened it yet. Every test used a phone-sized browser with a recorded picture stream as its camera, plus Apple's iPhone simulator, which has no camera.
- **Real frames of the box video cut to a phone's view, three looks per card:** with Gym Heroes chosen, 38 of 44 cards named right, 5 not named in that quarter second, and 1 named as the next card in the stack. With no set chosen, 36 right and 1 right picture from another set.
- **Made-up phone views of 60 cards from 20 sets, 1999 to 2026** (tilt, blur, glare, a thumb over the edge): all 60 named, 56 exactly and 4 as the same card reprinted in another set. These are easier than real photos.
- **Speed:** the Mac answers a look in about 50 ms. Six phones at once still got every answer right.
- **The app itself:** slabs, details, search, sets, photos of one and three cards, recent list, lost and restored connection, replaced link, no camera, camera refused, five screen sizes and sideways all behaved in the test browser. 44 of 44 link and security checks passed (`live/test/phone_api_test.py`).
- **iPhone simulator (iOS 27, Safari):** the warning steps above are the real ones, the app and slab draw correctly with the right fonts, and Add to Home Screen is offered. With the certificate not yet trusted the Home Screen icon opened blank, which is why the certificate step comes first.

Not tested: a real phone's camera (focus, glare, the permission prompt), the trip over the Wi-Fi from another device, the certificate steps in iPhone Settings, Android, and the Home Screen icon after the certificate is trusted.

### Files
- `live/phone.py`: the phone side of the helper. `live/web/phone.html`: the app. `live/web/phone_setup.html`: the Mac's page with the QR code.
- `live/test/phone_*.py`, `phone_browser.mjs`: the tests above. `live/proof/`: a recording and screenshots from the test browser.

## Online, on Vercel (first version, 21 Dec 2026)
The same phone app, reached over the internet instead of the home Wi-Fi, so the Mac can be off. It lives in the Vercel project `steve-slab-scanner` on the team `that90sbox-gmailcoms-projects`, as a preview deployment. The Mac's phone app is unchanged and separate.

**How it is put together.** `hosted/make.py` copies exactly the files the app needs into `hosted/site/` (the shared `core.py`, `phone.py`, `lookup.py`, `graphic.html`, the config, the index and the card pictures; 949 MB, 22,142 files) and changes the Mac and Wi-Fi wording in the page. Only `hosted/site/` is uploaded. `hosted/app.py` runs the shared code there: prices go to temporary storage, and the short memory of what a phone just saw travels with the phone.

**Put a new version online**
1. `python3 hosted/make.py` (it stops and says so if the local page changed in a way it can't follow)
2. `cd hosted/site && vercel link --yes --project steve-slab-scanner --scope that90sbox-gmailcoms-projects`
3. `vercel deploy --environment preview --archive=tgz --yes --scope that90sbox-gmailcoms-projects`. The address changes with every deployment. The app is at `<address>/k/<key>/`.

**Change the link key.** The key is in `hosted/private/link.json` on this Mac (never uploaded) and in the project's setting `SC_LINK_KEY` (Preview). Put a new random one (20 to 64 letters, digits, `-` or `_`) in both, then deploy again. Remove older deployments too: they keep answering to the old key.

**Test it.** `hosted/test/compare.py` runs the same pictures and cards through both versions and lists every difference; `hosted/test/browser_plan.py` writes a walk-through for `live/test/phone_browser.mjs`.

### How it did in testing (21 Dec 2026)
- **Same answers:** the hosted code, run on this Mac next to the local app: 0 differences in 386 test pictures, 218 price sheets and 20 searches (39 of 44 video cards right with Gym Heroes chosen, 37 of 44 with no set, 60 of 60 made-up views named, 4 of them as the same card in another set).
- **The app itself:** camera slabs, details, search, edition switch, a photo of three cards, set choice and recent cards all worked in a phone-sized test browser on this Mac.
- **Over the internet:** all 218 price sheets and all 20 searches were the same as the local app's. Of 150 name tests, 146 gave the same result; one weak video card (Gym Heroes 90) came out wrong with the set chosen and unnamed without it, and two cards were named one look sooner. That is 38 of 44 with Gym Heroes chosen, 36 of 44 with no set, 60 of 60 made-up views. The phone-sized browser walk-through passed too. No key or a wrong key gets nothing.
- **Speed online:** about a third of a second for a look there and back from this Mac (the Mac's own app: about 50 ms). The longest of 432 looks took 1.1 seconds. After a rest, opening took about 9 seconds in all (8 and 9 on two tries).
- **Pictures come three at a time.** In the first version a search asked for 24 card pictures at once, Vercel started about ten extra copies, and a look could wait 7 seconds. Prices and pictures no longer wait for the index either.
- **Not tested:** a real phone's camera, and a phone's mobile signal.

### Known differences from the Mac's phone app
- Each look takes longer, and the vote between near-identical cards can fall differently now and then (different processor).
- After a rest it has to load the card index again. The page opens and says "Waking up" meanwhile.
- Prices are looked up afresh by each hosted copy (then kept up to 12 hours), so a price can differ from the Mac's if the source changed in between.
- Vercel's own login page (Settings > Deployment Protection > Vercel Authentication) was switched off for this project on 21 Dec 2026, so the random key in the link is the guard: whoever has the full link can use the app.
- It uses Vercel's larger function size (over 500 MB), which is in beta and is switched on by the project setting `VERCEL_SUPPORT_LARGE_FUNCTIONS=1`. Running it counts towards the Pro team's usage.
