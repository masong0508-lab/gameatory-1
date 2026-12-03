# Fox Station: state and roadmap (2026-12-02)

Delivered as Star-FlyBack v12.31 (PR #67). Emulator-tested only, not tried on a phone.

## What the station is now
- Ten rooms (hub, ops, workshop, nav, lounge, trophies, comms, quarters, observation deck, hangar), crew of
  nine furry figures (Rook, Pip, Nova, Dusty, Quill, Juno, Kestrel, Sable, and Fox), 96 talks, a CREW FILES
  terminal (profile per person, pages that unlock with the story), a conversation camera, looks, messages.
- New outside: tower, mast and beacon, solar wings, keel, ring; the Arwing and the space walker collide with them.
- Rule from the user: nobody talks about their own ears, tail or fur (looks stay furry). Never write that again.

## Where things live
- Text: `stuntfox/tools/content/stwords.py`; rooms `stgeo.py`; window sky `stsky.py`; palette `stpal.py`; figures
  `stpeople.py` (`figures()[who]['poses']` whole, `['room']` lighter, for walking); portraits `stfaces.py`.
  `station.py` packs them into the ROM blob (points shared; blob v4). Engine: `src/station.c`, `stationart.c`,
  `stationdraw.c`; outside `spacegame.c`, `physics.c`, `models.c`.
- Tests: `stuntfox/tests/content/test_station.py` (ST_COMPLETE=1 on real content), `tests/emulator/station.py`
  (needs the ROM build; `--lenient-reach` for stand-in rooms), `tests/s2/station*.py`, `tests/emulator/eva.py`.
- Budgets: no new RAM (memguard headroom 964, build fails under 900); hot code frozen (model_draw, r_poly*, HOT*);
  nothing derived from the original ROM or Amiga data is committed.

## Measured on v12.31 (emulator, walking, average / slowest second)
HUB 25.7 / 24, WORKSHOP 29.3 / 28, NAV 29.3 / 28, LOUNGE 28.7 / 28; the other rooms are 30 or more. Floor is 24
(user's hard rule), target 30. Station emulator test: 256 of 260 checks pass; the four misses are those four rooms.

## Roadmap, in order
1. Speed pass to 30 fps in hub, workshop, nav, lounge. The hub room alone costs about 380 ticks a frame (a drawn
   frame tick is 61 us; 30 fps needs roughly 470 to 548); the HUD costs 46 to 79 ticks; levers: per-row start index
   for `sky_row`, fewer HUD glyphs, skipping the clear where a room shell is crack-free (needs a crack test: stale
   pixels flicker), raw-row sky for big windows (+115 KB). Keep the hub window's city view.
2. Review rounds never run on the merged build: code, play, words, speed lenses; then a full picture tour and a
   flicker pass (walk across camera borders, fast page turns, talks starting and ending; one A-mash flicker was fixed).
3. Phone check on Pizza Boy A, and the standing question whether to make Speed "Fast" the default.
4. Outside leftovers: minimap box over the docked Arwing during the tractor beam and launch; mast passable at boost
   speed; ring and spokes not solid; space medal sits 150 above the beacon.
5. Quill's line says seventy-two medals and hooks: count against the campaign's real medal count (unchecked).
6. Offer: carry Fox's fox look over to the city model (only the station draws him as a fox).
7. Star-FlyBack on PS1 (Milestone B) stays with GPT-6; the station C code must stay portable for it.

## Continuation: window speed pass

Blob v4 adds optional precolored, deduplicated ROM rows for the hub,
workshop, nav and lounge. The original RLE path still handles other views.
Consecutive full-width rows use bounded copies; unchanged palette values,
geometry, doors and crew are retained. No persistent RAM was added (964 bytes
of memguard headroom). The no-yaw GBA window projection avoids repeated
corner work; other bases and the native PS1 projection keep the general path.
Off-screen labels are rejected before unnecessary text work. Quill now counts
66 city medals (six per map) and 12 separate Fox medals.

Matched mGBA station tours on rebuilt full-music cartridges (walking mean FPS):
HUB 26.0 -> 29.0, WORKSHOP 29.7 -> 31.3, NAV 29.7 -> 31.0,
LOUNGE 29.0 -> 30.0. The station gate is unchanged: 259/260 pass,
with HUB still below 30 (slowest sampled second 28). This is an assisted
station tour, not a campaign playthrough or hardware result. The remaining
hub performance work, outside fixes and actual phone check are still open.
The PS1 port must be rebuilt and accepted with the new station before it can
be called a paired release. The separate earlier verified PS1 disc is retained.
