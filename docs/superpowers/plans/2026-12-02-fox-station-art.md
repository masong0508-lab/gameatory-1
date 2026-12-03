# Implementation and continuation checklist

- [x] Record the base revision and checksum receipt; compare exact source tree; no private assets in Git.
- [x] Initial portrait source pass: write geometry/palette checks for all eight crew moods and ten files, then refine shared eye lighting and background composition in `stfaces.py`, plus Fox's expression. Generate before/after previews in private output. Run content tests and inspect intended-RGB previews. Real cartridge palette/appearance verification remains pending.
- [ ] Layout pass (source geometry and host tests completed; live interactions and FPS still pending): add width/reach tests for workshop, lounge and quarters; change the room builders in `stgeo.py` with coherent shell, floor, collision and camera bounds. Keep hub and its exact view-subset guard unchanged. Test all existing interactions and walking paths; inspect images and benchmark the expanded rooms.
- [x] Player-model source and host codec pass: add failing test for old-save Classic default, Fox bit round-trip, menu and reset in `tests/save/t_progress.c`. Use spare word-1 bit 15 in `settings.c/h`, preserve original settings bits and 13-byte option image. In `stationdraw.c` expose a city-scale lightweight Fox renderer with palette restoration and fallback on missing data; use it only for upright ordinary third-person hero idle/walk in `merge.c`. Keep NPCs and simulation unchanged.
- [ ] Run `python3 tests/save/progress.py` and `python3 -m unittest discover -s tests/content -v` in `stuntfox`; verify ARM build/memguard. Build using owner ROM + Amiga maps, restore full music using existing verified helper. Keep separate reports and checksums.
- [ ] Run complete station and city option tests on the real GBA cartridge; sample flicker, save/reload and movement; note any failed or unrun gates. Preserve full-music ROM and source checkpoint before promotion. Rebuild PS1 from accepted shared source with matching private inputs and all fourteen tracks; compare stock performance and visual acceptance to prior PS1 baseline.

Progress and exact verification commands/results belong in the roadmap or checkpoint receipt. Never use an older build as evidence for the newer candidate.

## Continuation ledger

- Base verified against Git tree `45086eeaac20ba46022365b34ce2ffd6194c699f` (Main `3774a1f`).
- Initial art and layout tests: RED (two failures), GREEN (3/3). Portrait previews are intended RGB, not emulator screenshots.
- Save/menu tests: RED (missing option API), GREEN (519 checks, zero failures).
- Content suite: `ST_COMPLETE=1 python3 -m unittest discover -s tests/content -v` from `stuntfox`: 102 tests, 97 passed and 5 skipped, zero failures.
- ARM diagnostic link of changed modules using LLVM 19 and cached unchanged generated tables/objects: succeeded, 964 B reserved headroom; not a new cartridge. Full owner-input build timed out without output. Do not release this source checkpoint as a tested ROM.
- Default stays Classic. Fox option selects station lightweight model only for ordinary upright city idle/walking; first person, attacks, water, hits and ragdolls retain original appearance. The full model animation coverage, wider-room navigation, real palette, stock FPS, complete audio build and PS1 port remain acceptance work.
- Next: regenerate station payload against owner ROM, complete cartridge build, exercise actual option save/reload and model palette restoration in city, run station tour on all nine rooms and compare stock FPS to 3774a1f; keep 964 B headroom or at least the 900 B gate. Only promote after release gates pass.

## Follow-up implementation candidate

- Prior candidate 7871a04 passed ROM-free GitHub CI (run 47006405675).
- Extend the optional Fox identity to the upright city action pose (attack/shoot). Preserve the lightweight standing geometry except sleeves, append city-only parts, and use the former padding byte for their count. Old blobs fall back to the existing action model. No change to figure record size or save layout.
- Widen Operations 2600 -> 3000, Navigation 2400 -> 2800, Communications 2600 -> 3000 world units. Props and interaction coordinates stay intact.
- Add ROM-free geometry, palette, record bounds, and room tests. Local execution is unavailable; new GitHub regression results must be checked. This is not a new ROM or gameplay acceptance.
- Pending: owner-ROM cartridge rebuild, live option/save and animation tests, complete room reach and FPS tour, soundtrack comparison and PS1 rebuild. Swimming, hit reactions and ragdolls still use their existing models. Keep 3774a1f playable and promote only after acceptance.

- Follow-up CI 47016353921 rejected the two added glove caps because the lightweight Fox already uses its 40-face allowance. Keep the original three-sided sleeves, reposition their endpoints for the action pose, and rerun the existing geometry and packing checks. No increase to the face/vertex budgets.
