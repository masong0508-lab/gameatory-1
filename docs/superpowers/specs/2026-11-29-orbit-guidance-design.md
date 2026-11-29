# Orbit Guidance Continuity

The user asked to tackle the remaining issues before the next ROM package.
Source inspection found that `merge.c` can queue the one-time H_SPACE docking
instruction while `spacegame.c` draws the same instruction in its permanent
flight HUD. Keep one visible source of that guidance in the ordinary free-flight
case, while retaining mission, boss, pause and station ownership of the screen.

## Approach

Have `sg_hud(const Ship *)` return whether it actually drew the docking line.
After that draw, the existing merge caller marks H_SPACE as seen in the existing
`told` bits and clears a matching pending `hint_now`. `news_send()` already runs
after the HUD, so it must not enqueue that instruction later in the same frame.
No new persistent state or text is required. A mission-owned line, a boss/job
line, NOHUD, or a hidden HUD does not acknowledge an instruction it did not show.

A predictive query was considered but would have to duplicate HUD conditions
and could sample state before `s2_tick()`. Removing the ticker instruction was
also considered, but would discard its useful fallback. Reporting the actual
draw keeps ownership local and preserves existing content.

The return value is internal; controls, save layout, campaign state and the
meaning of SELECT remain unchanged. Existing queued ticker messages are not
erased, because they may belong to the original game's missions.

## Acceptance

Production-path tests cover shown/hidden guidance and pending-hint handling.
Both target builds retain their memory guards. Native GBA and PS1 checks inspect
the resulting HUD and preserve all earlier settings, save and COMMS coverage.
The recovered baseline remains immutable for comparison. Final binary acceptance
requires the exact rebuilt source identities; historical reports are not reused
as new runtime acceptance.

## Existing hint-bit alias found during implementation

The two swimming lessons currently use literal bits 16 and 32, which alias
H_SPACE and H_CAMERA. Acknowledging the visible docking HUD earlier must not
suppress unrelated swimming guidance. Move those two swimming flags to the
unused bits 6 and 7 of the existing u8 told byte, using named constants. Keep
H_N at 6 and the ticker table unchanged. This is transient state; no save or
memory size changes are allowed. Regressions must show independence in both
directions between docking/camera and swimming lessons.
