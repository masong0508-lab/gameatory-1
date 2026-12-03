# Star-FlyBack release history

The December 3, 2026 audit used `main` at `9994f9f`. GitHub still opened the project on the older `claude/snes-mashup-umjsjp` branch at `954372d`. Use the explicit branch when looking up a build. [Current main](https://github.com/masong0508-lab/gameatory-1/tree/main)

## Which build contains what

| Build | Where its content was verified |
| --- | --- |
| December 3 Fox Station | The GBA package contains original-music and full-music merged cartridges and their patches. The PS1 CHD, CUE/BIN and rebuild source are separate downloads. All four packages matched the delivery manifest. [Fox Station notes](STATION_ROADMAP.md#december-3-fox-station-build) |
| November 30 STAR COAST | The merged GBA and PS1 packages matched the November manifest. The GBA ZIP also carries standalone `Extras/Star-Coast.gba`, `Extras/Payback-Stadium.gba` and `Extras/Payback-Stadium.bps`. All three matched their individual SHA-256 values. The December GBA package omits these three files. [Campaign waterfront guide](../stuntfox/docs/star-coast-main-game.md) |
| November 29 milestone | The archived games, patches, B3 disc and project files matched all 12 entries in the delivery manifest. The Stadium cartridge and standalone STAR COAST are distinct playable targets. [Stadium play guide](../payback-mod/docs/playability-milestone.md) |
| Fox Station Complete upload | The build receipt for `2d5c6d4` matched the uploaded cartridge, ELF and rebuild-source ZIP. Its source commit is in `main`. |
| Original-game PS1 rc10.2 | PR #26 and source revision `a117881` are in `main`. The handoff names `Payback-PS1-rc10-disc.zip`. The historical rc7, rc8, rc9 and rc10 private disc ZIPs were unavailable for a byte comparison. [Original PS1 release guide](../ps1/RELEASE.md) |
| Earlier B3 private previews | PR #55 records the World Wrap disc. PRs #56–58 identify the same World Polish disc. PR #59 identifies a later full-audio disc and sealed ZIP. Their PR source is in `main`. The recorded sizes and hashes distinguish these deliveries from the later CHDs. The original private disc and ZIP bytes were unavailable for verification. [World Wrap receipt](https://github.com/masong0508-lab/gameatory-1/pull/55) · [World Polish receipt](https://github.com/masong0508-lab/gameatory-1/pull/58) · [Later preview receipt](https://github.com/masong0508-lab/gameatory-1/pull/59) |

## Pull requests and branch history

All 64 pull requests were closed at the audit date. GitHub marked 20 as merged and 44 as closed. The head commits of 62 are ancestors of the audited `main`. For the two squash merges, the Git tree IDs match across every tracked file.

| PR | Original head | Commit on main | Shared tree |
| --- | --- | --- | --- |
| [#67 Fox Station overhaul](https://github.com/masong0508-lab/gameatory-1/pull/67) | `6a1b194` | `e150fb3` | `c246bdf265edae3ccf9e370f16b1a8a3c9abbcea` |
| [#68 Fox Station handoff](https://github.com/masong0508-lab/gameatory-1/pull/68) | `954372d` | `a128df8` | `78d6fab5c33096a25062b9e4efbcddb76fb9552e` |

Across the PR diffs, 233 distinct paths were added. Two historical patch files have since disappeared. Commit `16a963b` folded their changes into the full stage 19 PS1 runtime and renderer sources.

GitHub listed 101 branches, zero tags and zero published Releases. The 236 Actions artifacts traced to 79 distinct source commits. Fifty were in main history, two were the verified squash heads and 27 were on preserved branches. This check traced artifact metadata to source. The downloadable game packages were verified separately against their manifests.

The branch review found an alternate Fox Station window-index prototype at `ee1bfbc`, the rejected planet cache at `79bf7ee`, and a one-purpose LLVM recovery workflow at `8d41f28`. The shipped window renderer is at `eaded51`. The rejected cache's commit records slower rendering and lower foreground capacity. Main's offline toolchain includes the extraction utility at `3620236`.

## GBA timer candidate outside the release

The November 30 local candidate `52dc87c` retries a hardware-timer read when the high word changes between reads. The December release instead bounds backward elapsed time at the actor-step clamp from `2834d2f`. Both revisions passed their respective cartridge-backed pacing suites, five tests for the candidate and four for the release.

In a synthetic Unicorn probe of the two actual cartridges, a stable counter produced 4,305 in both. When the high word advanced during the read, the December cartridge returned 3,826 and the candidate retried and returned 4,305. This isolates the timer-reader difference. A gameplay reset on the December cartridge has yet to be reproduced from this case. The private audit includes the original four-file patch and the measurements for the next timing pass.
