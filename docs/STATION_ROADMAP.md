# Fox Station: state and roadmap (2026-12-02)

The original v12.31 handoff starts below. For the December 3 build and its emulator results, see the [current release notes](#december-3-fox-station-build).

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
4. Outside leftovers: minimap box over the docked Arwing during the tractor beam and launch; ring and spokes not solid; space medal sits 150 above the beacon.
   Closed in round 3 (2026-12-08, emulator only): see "Round 3: the outside" at the end. What is still open there is listed with it.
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

## Continuation: hub view culling

The complete hub mesh remains in the station blob. Twenty optional ROM-only
view records retain an ordered subset of faces for each 256-unit camera-X
interval; a face is omitted only if every vertex is outside the same
horizontal clip plane for the entire interval. The runtime requires the
exact normal hub camera basis, height, pitch and focal length; conversations,
other camera poses and PS1 use the full mesh. No persistent RAM or frozen
renderer routines changed. These records add 31,184 bytes to the station blob.

Full-music mGBA tour: 260/260 checks, 19,475 video frames, no unreachable
interactions. Walking averages (slowest sampled second): HUB 30.0 (29),
OPS 30.0 (29), WORKSHOP 31.3 (30), NAV 31.3 (30), LOUNGE 31.0 (30),
TROPHY 30.7 (30), COMMS 33.3 (32), QUARTERS 30.3 (29), DECK 33.3 (33).
All nine walking rooms meet the existing 30-average/24-minimum gate.
The hangar's separate idle sample remains 22 FPS. An earlier assisted reach
fixture missed one deck update; the bounded settling retest keeps the
original reach and FPS assertions. The failed run is retained privately.

The independent face/order/clip-plane test and all 99 content tests pass.
23 matched settled hub pictures have identical pixels and camera state;
2,160 consecutive sampled frames found no large-area alternating luminance
candidate (limited heuristic, not photosensitivity certification).
All eleven world blobs and the mission payload match the earlier release;
all 16 encoded music streams are byte-identical. Memguard headroom: 964 B.
Do not claim PS1 parity or phone acceptance from these GBA checks. Next:
stock hangar/exterior and PS1 rebuild, outside leftovers, Android validation.


## December 3 Fox Station build

The 32 MiB Fox Station Complete cartridge at `2d5c6d4` and its matching ELF
were reproduced byte for byte from the European ROM, the Amiga maps, and
the music streams in the supplied ZIP. On that cartridge the hub averaged
29.7 game updates per 60 refreshes in the station walking test. The other
eight walking rooms passed their existing targets.

The updated hub culls a face only when the entire face stays outside a single
clipping plane for every camera position in its bin. Ten matched camera
positions retained identical pictures. An independent 360-refresh walk on
the final full-music cartridge measured **30.20 displayed 3D pages per second**
at the GBA's 59.7275 Hz refresh rate, up from 29.86 on the supplied cartridge.
This measures complete page changes while moving. The station tour separately
counts game updates and checks interactions in every room.

A boosted Arwing now checks the path of each hull point against the mast.
Tests cover four headings, diagonal hits and misses, flying above the mast,
and entering the docking bay. The change uses the existing contact response
and preserves the station's static RAM allocation.


Both GBA music editions passed 260 station checks, nine boot and control
checks, and a 6,226-refresh flicker scan. The full-music edition also
passed 20 ending checks, 77 space-walk checks, and 78 EEPROM checks
across 11 emulator processes.

The PS1 disc uses the same 16 MiB original-music guest and all eleven
rebuilt cities. At stock SwanStation settings the hub drew 2.29 pictures/s
while walking and 6.48 while idle. Moving more station code to the PS1 CPU
made Fox or parts of the crew disappear in completed frames. The release
uses the original station routines. Fox, Rook, room labels, and the crew
dialogue portrait matched the control across six image regions. Docking
setup placed the ship near the station and controller input completed the
approach. Android and physical consoles remain untested.

## December 3 follow-up: settled camera and board navigation

The two settled walking camera pitches now use their exact precomputed
fixed-point bases; dialogue shots and intermediate camera glides still use
`morth`. The original room meshes, viewport, textures, animation poses,
collision and campaign data are unchanged. The host comparison exercises
225,741 camera pitch/depth combinations against the original math.
The contract and travel boards no longer advertise an unavailable A action,
and the holo map still shows the space-walk page navigation when the campaign
is inactive. New prompt combinations are checked for text width and actions.

## Round 3: the outside (2026-12-08)

Everything below was measured in mGBA 0.10.2 (libmgba) only; nobody has tried it on a phone.

Closed:
- **No map over the Arwing in the tractor beam and the launch.** Payback's sprites (its minimap, hearts,
  score, lives) wait during those two autopilots, as they already did in the hangar; its pause menu still
  gets them. Our radar panel and the docking hint are left out during the launch. One switch each way:
  the sprite layer was sampled on every scan line, with no blink.
- **The ring and the four spokes are solid** for the Arwing's hull and for the space walker, like the tower,
  mast, wings and keel. `physics.h` holds their sizes (`ST_RING_*`, `ST_SPOKE_*`), and `models.c` builds the
  model from the same numbers. `spacegame.c` sweeps each hull corner's path through the tick against them in the
  ring's own turning frame (`walls_meet`, `ring_meet`). The ring's turn is made by the next frame's first tick
  that asks (`station_ring_turn`), so the solid ring stands where it is drawn. The walker's three points
  and the line of his body are checked too. Host test: `tests/physics/test_station_ring.py`.
- **The space medal hangs 900 over the beacon's top** (`ST_MAST_Y + 900`), the city's rule for medals over
  roofs. Before, the coin cut into the beacon, and flying through it meant flying into the mast. It is now
  taken from four headings with the shield whole.
- The ring's band of windows is drawn by how far the camera is from the ring, not by the near box. With
  the ring solid, the box made the band come and go as the Arwing bumped the ring's wall.
- The space-walk emulator test writes the walker's start again if the game's own frame put him back. A
  write between video frames can land mid game frame.
- **The tractor beam's way in keeps out of the station.** It used to fly straight to a waypoint beside the
  mouth, or straight to the mouth when the ship was in front. From behind, over or high in front, that line
  went through the ring and the spokes (and near a solar wing). The camera behind the ship then went through
  a spoke or the ring's wall: two or three frames of gray over the whole screen. Now the straight way is
  taken only when it keeps 400 clear of every part. Otherwise the ship goes round: over or under the ring's
  band, under the keel, out past the ring, down to the waypoint's height, round to the side. While it is lifted
  or lowered, its nose stays level. The beam was checked from 13 starting places all round the station, and
  it docked from each. Before the change, the ship's middle went into the ring's band from six of them. From
  four of them, a quarter of the screen or more jumped in brightness from one frame to the next. After the change,
  the ship stayed out of the band from all 13. The only jump left is the camera going in through the mouth,
  which changes the picture once. The way in is up to 129 video frames (about 2 seconds) longer. That is the
  start high in front of the ring, which now goes round by the side.

Cost: away from the ring, a flight tick costs about 0.13 % of a 24 fps frame more. Pressed against the
ring, it costs up to about 3 % more: nose into the outer wall at 30 a tick, 2.5 ticks a frame. That is the
same level as touching the tower, which was solid before. A walker standing on the ring or a spoke costs
1.5 to 1.7 % more. The band of windows costs about 6,100 cycles (0.9 %) in frames that now draw it, and the
same is saved in the old box's corners. In the tractor beam, a tick that looks at the way costs 1,400 to
2,500 cycles more while the way is blocked (up to 0.9 % of a frame). The one tick that finds it clear costs about
10,100 more, once a beam. After that the way is not looked at again (+257 a tick). The lowest stack point over whole
frames is unchanged at 544 bytes over the floor (584 in the beam, as before), and memguard headroom is 924.

Still open (found in the round 3 play check; main's build behaves the same):
- Flying into the bay by hand, low and nose first, the Arwing reaches the back wall before it can land.
  There it sinks through the 80-unit bay floor, because the hub box pushes a corner in the slab's lower half
  out downward. The camera then sees under the floor. SELECT still docks it. Next: sweep the hull's
  corners against the bay's floor and back wall, as for the ring.
- Bolts fly through the ring, spokes, tower, mast, wings and keel; only the hub's box stops them.
- The tow after a crash and the launch still move the ship without collision. From behind the station the tow
  probably passes through the hub, as the beam did (reasoned from the code, not run). The beam's way check does
  not know the rocks (none was hit from the 13 starting places).
