# Stunt Fox

Two ways to play it, both built from your own Payback ROM:

- **Stunt Fox x Payback** (`--merge`): Payback itself, with Stunt Fox inside it. Payback keeps
  running Payback's city (traffic, people, police, missions, the phone, the minimap, sound) while
  Stunt Fox draws the city with its faster renderer, drives your car with its stunt physics and
  brings the Arwing whenever you hold SELECT. Each of Payback's vehicles gets its own model
  (saloons, sports cars, vans, pickups, the limo, buses, police cars with flashing lights, the
  tank), and people walk. Buildings have rows of windows and shop fronts, roads have centre
  lines and zebra crossings (from Payback's own lane data), and the parks have trees.
- **Stunt Fox** on its own: the stunt arena, the city and space without Payback's game.

### Current completion milestone

The merged game now finishes its final act with a three-card epilogue, returns
to Fox Station, and keeps completed chapters open for postgame travel and jobs.
The station's **SPACE WALKS** board exposes Beacon Patrol, Moon Survey and
Orbital Relay, with first-clear records and replay rewards. Campaign EEPROM
saves retain the purchased jet pack, game settings, ragdoll and radio
choices, including continuing a stopped campaign after a cold boot.

See [completion milestone and validation](../docs/completion-milestone.md) for
controls, save behavior, exact validation scope and remaining port work.

## Stunt Fox x Payback

From this directory, install the base Python dependencies (NumPy and Pillow)
with `python3 -m pip install -r requirements.txt`. The compiler tools are Clang,
LLD, LLVM objcopy and LLVM nm; the validated version is LLVM 19. SciPy is an
additional, optional dependency for rendering remix audio.

    python3 build.py "Payback (Europe) (En,Fr,De,Es,It).gba" --merge -o stuntfox-payback.gba --bps stuntfox-payback.bps

The build patches a copy of the ROM; the `.bps` patch applies to the untouched Payback ROM.
The car radio also plays our remixes of Payback's songs 1, 2 and 4 (a 32 MiB ROM): they are
rendered from your ROM by `tools/music` at build time, which needs NumPy and SciPy.
The first build renders one song at a time to limit peak memory. It saves each finished
song in `build/radio` so an interrupted build can resume. `--no-remixes` skips rendering
them and needs no SciPy; the radio then plays Payback's own songs. NumPy remains
required by the world and planet tools, including builds without remixes.
The same way the title song (Payback's song 0: the title, the menus, a few vehicles' radios) becomes a nu metal remix that
loops with no seam, and the credits play a djent remix (each rendered once, about four minutes, cached too; two more streams
at 0x09500000 of the cartridge, 5 MiB; the build stops with an error if they ever outgrow it). GAME SETTINGS has a "Title music" line,
Remix or Original, and the radio's ORIGINALS choice puts Payback's own song 0 back as well (the line keeps saying Remix then).
Both are placed on song 0's own 20 ms tick grid (115 and 86 bars of 128 ticks, loops cut on a bar line) and each tick is
exactly one 480-sample stream segment, so they run at song 0's tempo with nothing stretched.
`--radio-edits DIR` (the folder with your own MP3 files of our tracker-module remixes; needs ffmpeg, numpy and scipy) is optional:
the radio gets up to eleven more songs, short "radio edits" of Harley Music, Spilt Milk, Groovy Thing, Knulla Kuk, Pelforth
Blues, Guitar Slinger, Reverie of Truth, Generation Love, Groovy Element, Operation September and Street Jungle (they count as
remixes: the RADIO choice REMIXES and ALL SONGS play them, ORIGINALS does not; SELECT + R skips them like any other song, and the
banner at the start of one names it). `tools/radedits.py` lists the file names it looks for (the GBA edition of each remix, the
Remix v6 of Street Jungle) and where each is cut: a real beginning (the intro), the main section, for most a bridge or
breakdown from the middle, the main section again where there is room, and the file's own ending, so every edit finishes and
the radio goes on to the next song as it does after Payback's own. The cuts are on bar lines, a few ms before the bar, and
crossfaded over 20 ms (the bars of these renders are a fixed length: 1.92 s for most). A file that is missing, or is not the one
the cuts were made for (another length), is left out with a message. The MP3s are never copied into the repo; the build resamples
each edit to Payback's mixing rate, sets it to the loudness of the radio's other songs and encodes it like them into the
cartridge's free space just below the title songs (all together 5.5 MiB, about 2.3 bits a sample: 4 bits where the coding error
would be largest, 2 bits elsewhere; `--radio-edits-kib` sets the room, the 2-bit floor of the edits is the least). The 11 edits
are about 828 s. `--street-jungle FILE.mp3` gives the Street Jungle file by name instead of finding it in DIR. Without any
the radio is what it was. `tools/edit_check.py ROM [DIR]` decodes the streams on the PC and checks them (the table, the
extents, a silent beginning and end, and with the MP3 folder the SNR and the steps at the joins); `tests/radio/run.py` tests the
radio's choice of song, skip, banner and the end of an edit on the PC. The free space below the title songs (the big map's, see its plan)
is that much smaller.
`--amiga DIR` (your own Amiga copy of Payback, the folder with `maps/`) is optional: the build reads its maps (never copied
into the repo) to draw rivers and lakes as water and bridges as drivable decks, and adds a few stunt ramps in plazas of the
city maps. Without it the world is what it always was, byte for byte. `tools/amiga_classify.py --amiga DIR` reports what it finds.

On foot it is Payback, with these added:

| Button | Does |
| --- | --- |
| Hold SELECT | Calls the Arwing: it flies in, sets down beside you and you climb in (in a car you get out first) |
| Tap SELECT | Payback's phone, as before; it also swings the camera back behind you |
| SELECT + D-pad | Left / Right turn the camera round you, Up / Down zoom in and out |
| SELECT + Up, held | Zoom in past the closest chase view and it becomes first person, on foot or in a car (your own body and car are not drawn; SELECT + Left / Right look round; SELECT + Down steps back) |
| Hold Up / Down | Walk on / back up (a quick tap still picks the next or previous weapon) |
| L | Payback's get in / get out of a car |
| START | Payback's pause menu |

Bailing out is always there: L in a car at speed, or SELECT held in the Arwing in the air, and the
man is thrown clear as a ragdoll of his own (his own jacket and trousers), tumbles, bounces and gets
up where he lands, on a street, a roof or a bridge deck; come down in the water and he floats to the
nearest bank and climbs out there (he is never left to drown).

People sent flying (by a car, a blast, a shot or a punch) going limp as ragdolls is a secret: on the
hangar's OPTIONS screen press L, L, R, R, L, R and the banner says RAGDOLLS UNLOCKED; they fly in
their own clothes, bounce off the street, roofs, ramps and walls, settle, and get up again where
they came to rest (Payback goes on as before underneath: who died, the score and the stars are
its). A car throws them up when it reaches them, over it if you keep going, ahead if you brake,
off to its side when it only clips them; a missile throws everyone near where it bursts, in the
street among them as on one of them. They are not there to begin with because a crowd of them in the air costs frames (one or two
bodies cost about half a frame a second). Once unlocked, the OPTIONS line RAGDOLLS turns them
ON / OFF; the code again makes them WACKY (further, spinning launches, lower gravity, near-superball
bounces), and again puts them back. With them on (or FALL DAMAGE on), a fall of a storey or more on
foot (off a roof, a ledge, a bridge) tumbles him as a ragdoll too; walking down a ramp, a stair or off a kerb never does.
A body lies on a sloping bridge deck as on any floor (it no longer sinks into the ramp end), grass takes the bounce out
of a landing and grips (a short hop and a short slide; WACKY ignores the surface), and at the map's edge the whole body is
stopped, not each limb. `tools/ragcheck.py` runs the solver on the PC against the real worlds; `tools/ragdoll_ps1_ref.c`
(tests: `python3 tests/s2/ragdoll_ps1.py`) is the fuller ragdoll for the PS1 port, as a reference that runs on the PC only.

FALL DAMAGE ON / OFF (off to begin with): on, the man's own tumble costs health when it lands after a
real fall (off a roof, a ledge, a bridge, or out of the Arwing high up), the harder the more; a fatal
one leaves him lying where he came down, an ordinary death with no banner (a life lost, and back
as after any other); a kerb, a car bail-out at street level and a landing in the water cost nothing. All of these are remembered with the other options.

In a car

| Button | Does |
| --- | --- |
| A / B | Gas / brake, then reverse |
| A + B, or B while steering (at speed) | Handbrake slide: the tail swings out and the nose turns about twice as fast, the speed mostly stays; let go and the grip comes back over a moment |
| Left / Right | Steer (in the air: spin) |
| Up / Down | In the air: pitch for flips |
| R | Boost (refills when you let go) |
| L | Get out: standing, Payback's; at speed you BAIL OUT, thrown clear as a ragdoll, tumble, bounce and get up unhurt while the empty car rolls on (and never into you) until it stops or crashes |
| SELECT + R | The radio's next song (press both at the same moment, whatever the D-pad is doing; one held first and then the other keeps its own job) |

Arwing (Up dives, Down climbs; the hangar's STICK line swaps them)

| Button | Does |
| --- | --- |
| A | Full thrust; on the ground hold it and the Arwing takes off and climbs out |
| B | Air brake / wheel brake |
| Up / Down | Nose down / nose up; let go and it levels out |
| Left / Right | Bank and turn (on the ground: steer) |
| R | Lasers |
| L | Missile (more at the shipyard) |
| Hold SELECT near Fox Station | Docking: the tractor beam takes you in |
| Hold SELECT, landed on a street | Get out; the Arwing stays parked there |
| Hold SELECT in the air | BAIL OUT: you jump, fall and bounce as a ragdoll wherever you land (street, roof, deck, water) and are on foot there; the empty Arwing noses down and crashes (no credits or shield lost), and holding SELECT calls the next one. High up it is a space walk (below) |

Space walks: the same bail-out works at any height. Below 12000 (SPACE_LO) it is the ragdoll's fall as ever. From there up
the air thins and gravity goes with it, so the higher you jump the longer and softer the fall: from the roofs it is a
moment, from 12000 about 5 seconds, from 20000 about 10, from 23500 about 20 (the fall is always survivable: only FALL DAMAGE can
hurt, and it is off to begin with). Above 24000 (SPACE_HI) there is no pull at all and he floats; the Arwing waits (flying itself level)
and the camera stays on him. Hold SELECT near it to climb aboard, far from it to call it (it flies in); if he is helpless
(no jet pack) the Arwing comes by itself after about 8 seconds, and after about 15 if he has drifted away from it; its crash
is no trap, a new one comes. The jet pack is bought at Fox Station's shipyard (JET PACK, 900 CR, kept with the other
upgrades): D-pad forward / back / turn, A up, B down, L brake, no fuel, a top speed of 14 units a tick, gentle
braking when you let go, and weaker in the thin air under 24000. Out there are a small moon (land on it, walk and jump in its
low gravity), six rocks and four beacons, all solid. To take an assignment, start
the campaign, buy the 900-credit jet pack at the shipyard or workshop, enter
the station and choose **L → SPACE WALKS**. Nav's holo map also opens this board
with Right. Accepting a walk launches the Arwing; follow its marker, hold SELECT
to bail out, and use the pack to reach the objective. The board preserves an
existing job and asks twice before cancelling it.

| Space walk | Objective | First clear | Replay |
| --- | --- | ---: | ---: |
| Beacon Patrol | Reach beacon A while outside the Arwing | 150 CR | 50 CR |
| Moon Survey | Land beside the moon survey post | 300 CR | 75 CR |
| Orbital Relay | Visit B, then C, then board the Arwing safely | 500 CR | 100 CR |

First-clear stars, credits and the pack survive native campaign saves. Active
walks restart from the board after a map change or death; partial relay progress
does not earn a payment. The diagnostic mailbox remains available for tests.
`src/spacewalk.c`; `tests/emulator/eva.py`; historical `tests/s2/walk*.py`.

In the hangar Up / Down choose, A takes a job or buys (a second A confirms a purchase), B goes
back. There is no barrel roll and no rudder here: L and R are the guns.

Fox Station on foot: the hangar menu's STATION line (or B on the main menu) walks the fox out of the hangar into the station's hub,
a long hall with a door to each room: OPS (the contracts board, the travel list, the briefing table, Rook), SHOP (the shipyard and
paint consoles, Pip), NAV (the holo map, Nova), LOUNGE (the story so far, Dusty), MEDALS (the trophy plinths, Quill), COMMS (save,
codes, messages, Juno) and BUNKS (Kestrel's log; locked until she joins the crew). D-pad walks, R runs, A talks to the crew or uses a
console (A again to go on, B to cut a talk short), L opens the quick menu from anywhere, B goes back (a room to the hub, the hub to the
hangar). The camera cuts between a few fixed viewpoints a room; it never turns, so the D-pad means the same on every screen, it holds
a cut for half a second and a walker standing on a border does not make it flicker. The crew's talk follows the story (what has been
done decides what they say) and then settles into chatter; the messages and Kestrel's log are in the consoles. Full-screen pages are
held for a moment before they close, so mashing the buttons cannot make the screen flash. Nothing in the station can hurt the fox.
Rooms are drawn in flat shades with no Payback tiles (the world renderer's look is untouched) at 30 frames a second; the hangar is the
docked view as ever. The words and rooms are ROM data, built by `tools/content/station.py` from `tools/content/stgeo.py` (nothing from
Payback is in the repo). `src/station.c`, `src/stationdraw.c`; `tests/s2/station.py`, `fps_station.py`, `flash_station.py`.

The station's story and jobs: after Los Francos Rook opens the CITY BOARD (Ops, the contracts screen, RIGHT): one contract a city,
rotating as they are done, and a one-time bonus per city once one is done there (Pip's talk after chapter 4 and Nova's after chapter 6 add
50 each). Kestrel's talk after chapter 7 (and Rook's after chapter 8) puts three challenges on her board (Quarters, the log, RIGHT): 150
credits for the first time each is done, 300 more for the first time in Ace mode. The five story talks set campaign flags 3 to 7; what the
crew have said is kept in the saved progress (spare bytes 1..8); the city bonuses and Kestrel's boards in its story bytes 2..4 (a typed
code carries the flags but not these, as it does not carry best times). SAVE... in the station saves at once. `tests/s2/station_sx3.py`.

How it fits: `src/merge.c` (the glue), `src/merge.ld` (which of Payback's memory it borrows),
`src/keyhook.s`, and `build_merge()` in `build.py`, which redirects Payback's calls to its world
renderer, keypad reader and palette fade. The title is STAR-FLYBACK: `tools/mklogo.py` draws it at build
time (our own letters, burning in Payback's style) as the menu logo and as a title card that
`src/title.c` shows in place of Payback's intro films, which flash the screen white. Payback's
death and bonus banners (TOASTED!, SPLATTERED!, OBLITERATED!, BUSTED! and the rest) and its crime
report on the phone ("You are charged with ...") are left out: a death still costs a life and you
come back as before, and Game over!, Mission complete! and Level complete! stay.

## Stunt Fox on its own

A GBA game with its own flat-shaded 3D engine: drive a Blue Falcon style car around a stunt
arena with a real loop, hop into the Arwing parked beside you, fly over Payback's city and keep
climbing into space to land on the station.

Everything here is new code. The only thing taken from Payback is the city's layout
(streets, kerbs, plazas and building footprints and heights), and it is read from **your own
Payback ROM at build time**. No ROM data is stored in this repository.

### Build

Needs Python 3, NumPy, Pillow, and Clang/LLD/LLVM 19 (`clang`, `ld.lld`,
`llvm-objcopy` and `llvm-nm` on PATH; no devkitARM).

    python3 build.py "Payback (Europe) (En,Fr,De,Es,It).gba" -o stuntfox.gba

Build the **STAR COAST** standalone preview from its original map and the
engine's own assets. Cartridge output uses devkitPro's `gbafix` on PATH.
The ELF output needs only the standalone toolchain above.

    python3 build.py --star-coast -o star-coast.gba
    python3 build.py --star-coast -o star-coast.elf

You can also supply your verified Payback cartridge to the first command to
use its boot header when `gbafix` is unavailable.

You start in the stunt stadium beside the Arwing. Drive through the east gate
and continue to the waterfront junction. Turn along the quay to follow the
warehouse fronts, or cross the market streets back to the west gate. The
shoreline, buildings and two-lane street network share one 128 × 128 map.
In the merged campaign, the same warehouse quay is part of Desert Deathmatch
(map 6). Take the causeway north from the island's northern road, then turn
east or west along the waterfront. The larger world still has a reserved
twelfth map slot.

The standalone link reserves at least 3 KiB below the system stack. Rendering,
city drawing, model drawing and fixed-point math stay in fast ARM IWRAM;
physics and the startup model-normal calculation run from ROM. This fixes the
standalone build's IWRAM overflow without borrowing the stack. The LLVM 19.1.7
validation build uses 28,500 bytes for IWRAM code/state and leaves 4,012 bytes
below the system stack. The linker rejects a future build that violates the
reserve, and startup uses the same linker-defined stack addresses.

From this folder, `python3 ../tools/check.py --suite stuntfox` runs the host
regression gates and compiles/links the complete standalone engine against a
synthetic world without a game ROM. The physics simulator now reads the entire
world and checks section bounds before following offsets; the old 256 KiB
buffer truncated the current 444,448-byte world and crashed. Its larger buffer
is host-only and adds no cartridge RAM use.

For actual gameplay, the [portable mGBA smoke test](tests/emulator/README.md)
covers both standalone and merged builds without the historical `SP` helper
tree. It tests real button input, driving/flight transitions, settings and
pause/recovery. Campaign completion, on-device campaign-save recovery, optional
remix audio and physical hardware need separate acceptance runs.

### Controls

Car

| Button | Does |
| --- | --- |
| A | Accelerate |
| B | Brake, then reverse |
| Left / Right | Steer (in the air: spin) |
| Up / Down | In the air: pitch for flips |
| R | Boost jet (refills when you let go) |
| L | Handbrake drift (in the air: roll) |
| SELECT | Get in the Arwing (called to you if it's far away) |
| START | Back to the start line |

Arwing (Star Fox style: Up dives, Down climbs)

| Button | Does |
| --- | --- |
| A | Full thrust; on the ground hold it and the Arwing takes off by itself |
| B | Air brake / wheel brake |
| Up / Down | Nose down / nose up |
| Left / Right | Bank and turn (on the ground: steer) |
| L / R | Rudder; double tap for a barrel roll |
| SELECT | Back in the car (in the air the car drops out of the Arwing) |

Hold SELECT + START to see the frame rate.

## What is where

- `src/render.c`, `src/fill.s`: the polygon renderer (mode 4, ARM code in IWRAM).
- `src/citydraw.c`, `src/world.c`: the city, built by `tools/mkworld.py` from the ROM.
- `src/physics.c`, `src/car.c`, `src/ship.c`: rigid-body physics. Springs, tyres and impacts
  act where they happen, so the car pitches, rolls, flips and falls off the loop when it is
  too slow. Nothing is scripted.
- `src/space.c`, `src/models.c`: sky by altitude, stars, the station and asteroids.
- `src/traffic.c`, `src/cars.h`: Payback's vehicles and the player. `tools/mkcars.py` draws them and writes `cars.h`
  (`python3 tools/mkcars.py > src/cars.h`; the notes at its top say how the order of the faces decides what lies over what).
  A vehicle is a body (arches, glass, panels) and its extras (wheels with hubs, lamps, a taxi's sign, a police car's stripes)
  that merge.c draws first and only when the car is near; the player is three models (legs, body and head, arms) in four
  poses, whose faces carry their winding (`MF_WIND`) because a limb's middle lies far from the model's.
- `src/station.c`, `src/stationdraw.c` (stage 2, merge build): Fox Station on foot: the walker, the rooms' cameras and doors, the crew's talk and the consoles; the rooms and the talk are the ROM blob `tools/content/station.py` builds.
- `src/spacewalk.c` (merge build): the space walk: the man out of the Arwing high up (the slow fall, floating, the jet pack), the moon, rocks and beacons.
- `tools/sim/`: runs the physics on a PC for testing (`tools/sim/run.sh loop 200`).
- `src/stage2.h`, `src/s2core.c`, `src/pbapi.h` (stage 2, merge build only): the frame state and
  events the packages share, the hook dispatch (a weak stub for every package's entry point, so each
  builds and plays alone), the debug mailbox the tests read, and every Payback address stage 2 uses, named.
  `tools/s2build.py` is the build's one call into it; after linking, `tools/memguard.py`,
  `tools/pbapi_check.py` and `tools/lint_text.py` check the memory map, the addresses against the ROM,
  and that stage-2 code never prints through the ticker. `tools/mkconst.py` turns the tables the code used
  to build at start-up into ROM constants. `tests/s2/` has the hook demo, the override build, the check
  tests and the before/after gates (each file says how it runs).

## Speed

Payback's own game takes a quarter to a third of every frame, so what is left for the picture is
what the renderer does not spend on things nobody sees. A side of a building is drawn only above
the cells beside it (`side_cover` in `src/citydraw.c`: the part behind them is inside them), a
wall hidden by a nearer one is skipped column by column (`tex_occlude`), and the polygon buckets
in use are found from a bitmap, not by looking at all 1024 (`src/render.c`). What it spends: a
wall column is stepped straight between its two exact ends, and cut in 2, 4 or 8 pieces (each with
exact ends of its own) where one run would put the texture more than a pixel out, which is what a
tall wall close by, seen from above or below or with the camera rolled, does (`wall_split` in
`src/tex.c`; on a sample of frames the worst wall error goes from 2.7 to 1.0 pixels, the share of
wall pixels over a pixel out from 14% to under 1%). The ground of a banking Arwing is stepped in
40 pixel pieces, a pixel or two out at 15 degrees of bank, more over the bottom rows when low.

## Game settings

Title menu > Game options (it takes the place of "Set language"; build.py renames the line and
sends it to `sf_title_opts`, which runs the page in a small loop of its own), or Hangar (Fox Station) >
OPTIONS > GAME SETTINGS. Left and right change a line, A puts it back to its
default, B leaves. The list scrolls.

- Rampage and rules: target, time, difficulty, wanted stars, lives, damage taken, score multiplier.
- Car: top speed, acceleration, grip, handbrake slide, steering, gravity, boost power, endless boost.
- Arwing: speed, shield, endless missiles, jet pack strength (once bought).
- Ragdolls: gravity, bounce. Chase camera: close to farthest.
- Recovery: Auto retrieval is On by default. Off stops timed Arwing pickups and ragdoll recovery;
  holding SELECT still retrieves the Arwing manually.
- Performance: speed, draw distance, textures on/off, trees and lamps (none, fewer, normal), traffic, frame counter, planet view
  (on: from high up the map is a patch on a round planet; off: the flat sky and slab as before, which is a little quicker in orbit beside
  Fox Station and slower in the climb, where the city is drawn for longer). The setting does not move Fox Station, which hangs over a
  different spot of each map (`pl_station` in `src/space.c`), over that map's patch of the planet.
  Draw distance Near is the biggest saving where the view is open (Real Park on foot goes from
  about 14 to 30 frames a second), Textures off the next (2 to 4 frames in the heavy places); both
  together take the Big Track with the Arwing parked from 13 to 24. On the ground the city comes in a
  block (8 by 8 cells) at a time; with Draw distance Far or Max the tall buildings, high ramps and decks
  over the street of the blocks not yet drawn come in too, from about five times their height away, so
  driving down a street a tall block no longer appears all at once (emulator, 27 straight drives on 9
  maps at Far: the biggest jump from one picture to the next 43 % of the screen before, 8 % now). That
  costs about an eighth more on top of Far or Max (emulator, 353 street views on all 11 maps: Far is
  19 % slower than Normal, Far with it 35 %; Max 34 %, Max with it 49 %), so Normal and Near stay as
  they were.
  Speed (Normal, Fast, Fastest) is for the places that stay under 24 frames a second even then. Normal
  is the game as it was (the 3D picture is the same to the pixel). With Fast or Fastest the game times
  its own frames: while they come at 25 a second or less it gives up one step (two when far off) of a
  list of ten, and when they all come at 30 it takes one back, waiting longer each time it had to
  undo that (the step that gives the tiles back waits at least 48 looks of 8 frames, twice that after
  each undo, so the tiles do not come and go). A step is, all at once: fewer trees, people and cars drawn
  nearer in, fewer added, Payback's tiles on walls, roofs and the ground ending sooner, and the city's
  reach shorter (each building by its own distance, not its block's). Fast stops at the seventh step (the
  reach 80/256 of the usual, no trees, tiles only within 400 units on walls, 250 on the ground); Fastest
  goes on to the tenth (no tiles at all from the eighth, the reach 40/256 at the ninth: a few streets, and
  28/256 at the tenth, which only Real Park and the like ever reach). The page says so under the line.
  Measured on the 44 test scenes (11 maps, each on foot, walking, the Arwing parked, the Arwing climbing
  out; one run each, a scene moves by 2 frames a second between runs, the climbing ones by more): Normal
  12.4 to 30 (mean 21.9, 29 of 44 under 24), Fast 20.6 to 30 (mean 28.1; 40 of 44 at 24 or more, Real Park
  and the Arwing parked at Isla Nublar stay under), Fastest 26.8 to 30 (mean 29.3, all 44 at 24 or more).
  A parked Arwing is also let go still once nothing
  has touched it for a second (its physics stop until a key or a push).
- Tree detail: Normal (default), Medium, Simple. Normal keeps the original distance-based crowns.
  Medium caps nearby crowns at the middle tier; Simple uses the simplest crowns at every distance.
  These optional geometry reductions leave tree placement, reach, collision, lamps, fences,
  textures and building visibility unchanged. This is separate from Trees and lamps, which
  controls prop reach.

They are kept in spare bits of the progress words (settings.c); the extra ones live in a word of
their own at 0x0203ff90 (just under the progress copy), checked and put back the same way.
The Tree detail and Auto retrieval rows share the existing packed storage without growing the
31-byte slider array. Tree detail uses bit 31 of option word 3 and bit 31 of the extra word;
Auto retrieval keeps extra-word bit 30. See [saved-option compatibility](tests/emulator/CAMPAIGN_SAVE.md#equipmentsettings-extension)
for the older tree-branch save ambiguity.

Tree geometry policy restores PR #27 (`320be7ab02fdfdebc4acc6d074c4cc403235ac25`) with the
compatible storage above. Station campaign menus also restore PR #28
(`188e9f7aa7e36d4bc31f6ce90fe627dced633ad3`): room labels and prompts stay hidden while any
campaign menu page owns input, and return when it closes. The shared source serves GBA and
the native PS1 build; native artifacts must be rebuilt from the matching GBA ELF.

## Saving on Pizza Boy A

The Fox campaign (Hangar > L: FOX CAMPAIGN) keeps its progress in 260 bytes: the chapters open, the
acts, challenges and medals done, the credits and what the Arwing has bought, the best times. Payback's
own save is not touched: it lives in blocks 0 to 63 of the EEPROM, ours in blocks 64 and up (two slots of
40 blocks, written a block a frame in the hangar, the slot's header last, so a cut in the middle leaves the
last whole save; the slot with the higher count and a good checksum is the one read).

That needs a 64 Kbit EEPROM. Payback asks for a 4 Kbit one, and the game does not say how big the chip
is. On every start the game only **reads** one block (block 64, to see whether a proof was made on this chip
before), so a game that never starts the campaign leaves the player's save exactly as it found it. The proof
is made when a save is first wanted (START CAMPAIGN, SAVE NOW, or a code entered): the game writes one block
past Payback's own and checks that the chip kept it and that Payback's blocks did not move (if they did, it
puts them back and stays at 4 Kbit); only then does it use blocks 64 and up, and the save file may grow from
512 bytes to 8 KiB. This was verified on the test emulator only: **it has not been tried on Pizza Boy A.** An
emulator that makes the save from what the game does will give a 64 Kbit one; with a save type to pick, pick
**EEPROM 64K** (or Auto). If the chip is 4 Kbit (a real one, or an emulator told so), nothing is
left beyond Payback's own (a proof that fails puts back what it touched) and the campaign has no save: Hangar > L > SHOW CODE gives a **16-letter code**
to write down after each chapter, and ENTER CODE brings the campaign back from it (the same code moves a
game between devices). A code carries the chapter, the acts, the chapters done, the Arwing's upgrades and
paint, the credits and the medal count; challenges, best times and which medals were found are not kept (the
stick, aim, missiles and jobs you have stay as they are). ENTER CODE asks A again before it replaces a
campaign that is running. STOP CAMPAIGN (in the same menu) switches the campaign off without erasing it and
saves that, so the next start does not switch it on; START CAMPAIGN then goes on where it was.

`tests/save/` builds the codec and the slot logic on the PC (checksums, a power cut at every block,
a chip that wraps long requests); `tests/s2/save.py` runs the same on the emulator, power cycle by power
cycle.

