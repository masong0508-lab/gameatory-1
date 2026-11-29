"""Exercise the production flight HUD and same-frame ticker without an owner ROM."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest


SRC = Path(__file__).resolve().parents[2] / "src"


def function(source, name):
    signature = re.search(rf"^[\w *]+\b{name}\([^;{{]*\)\s*{{", source, re.M)
    start, opening = signature.start(), signature.end() - 1
    end, depth = opening + 1, 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


HARNESS = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "draw2d.h"
#include "palette.h"
#include "radio.h"
#include "render.h"
#include "settings.h"
#include "sgint.h"

HUD_CONSTANTS
static Ship ship;
static int menu, mission_owned, boss, mode = FLY;
static char hud_line[48];
static int hud_lines, dock_menu, settings_menu, boss_bars;
static u8 job, job_step, pods_got, hud_turn, last_tag, last_target = 0xff;
static s32 job_time, credits = 300;
static s16 shield = 100, shield_max = 100, sight_hit, sight_reach;
static u8 missiles = 4;
static V3 job_at;
V3 station_pos;
int sg_state;
u8 sg_autoaim, sgx_shed;
Foe sg_foes[NFOE];
Camera cam;
s32 focal = FOCAL_NORMAL;

static void banner_draw(int here) { (void)here; }
void sg_banner(void) {}
void opt_hud(int paused) { (void)paused; }
void opt_draw(void) { settings_menu++; }
static void menu_draw(void) { dock_menu++; }
int s2_hud_owned(void) { return mission_owned; }
void s2_hud(void) {}
int sgx_boss_text(char *b) { if (boss) strcpy(b, "BOSS TARGET"); return boss; }
void sgx_boss_bar(void) { boss_bars++; }
int sgx_foes(void) { return 0; }
s32 sgx_size(const Foe *f) { (void)f; return 0; }
static int foe_count(void) { return 0; }
static V3 ship_at(const Ship *s) { return vshr(s->b.pos, FX); }
static s32 rlen(V3 d) { (void)d; return 0; }
static void bar(int x, int y, int w, int val, int max, int c) {}
static void radar(const Ship *s, int clear) {}
static void brackets(int x, int y, int r, int c) {}
static void marker(V3 w, int c) {}
static int near_cam(V3 p, s32 r) { return 1; }
static int project(V3 w, int *sx, int *sy) { return 0; }
static V3 pod_pos(int i) { return v3(0, 0, 0); }
static int lock_scan(const Ship *s, s32 r, s32 d, s32 *reach, int how)
{
    *reach = SIGHT;
    return -1;
}
static int tag_of(int t) { return 0; }
static int lock_at(int t, int tag, V3 *p, V3 *v) { return 0; }
void d_fill(int x, int y, int w, int h, int color) {}
void d_hline(int x0, int x1, int y, int color) {}
void d_vline(int x, int y0, int y1, int color) {}
void d_text(int x, int y, const char *s, int color)
{
    if (y == 117) {
        snprintf(hud_line, sizeof hud_line, "%s", s);
        hud_lines++;
    }
}

FORMAT_FUNCTIONS
FLIGHT_HUD

static u8 told, fade_d;
static u16 keys;
u8 opt_ticker = 1;
u32 frame_count = 180;
static int TICK_STATE = 2, TICK_WAITING, TICK_IDX = 1, TICK_HIST_N = 1;
static char TICK_SLOTS[5000] = "Original ticker line";
static u32 TICK_HIST[32];
static int pushes;
static void TICK_QUEUE(char *text, int kind)
{
    TICK_HIST[2 * TICK_HIST_N] = (u32)(uintptr_t)text;
    TICK_HIST[2 * TICK_HIST_N + 1] = kind;
    TICK_HIST_N++;
    TICK_WAITING++;
    pushes++;
}

TICKER_CODE

/* The remaining frame helpers are independent of the docking line and ticker. */
#undef PB_BTN
#undef PB_LEVEL_END
#define PB_BTN buttons
static u8 buttons[16], level_end, swimming, swim_far, swim_msg, swim_lad, climbing;
static u16 swim_hint, swim_t;
static V3 swim_at;
static s32 swim_head;
#define PB_LEVEL_END level_end
static u8 *sf_guard[3], *hero, *car_ent;
static int ghost, bail, point_x, point_c;
enum { GH_CAR = 1, E_HEALTH = 0 };
void radio_hud(int driving, int ticks, int start) {}
static int palette_plain(void) { return 1; }
static void progress_keep(void) {}
static void off_arrow_line(u8 *e) {}
static u8 *controlled(void) { return NULL; }
static void hot_restore(int x) {}
static int wet_cell(int x, int z) { return 1; }
static s32 entity_heading(const u8 *e) { return 0; }
static void swim_hold(u8 *e) {}
static int is_vehicle(const u8 *e) { return 0; }
static int vehicle_kind(const u8 *e) { return 0; }
static int sw_obj(int *step, int *of) { return 0; }

HINT_AND_SWIM

static void draw_frame(int paused)
{
    int ticks = 1;
FRAME_TAIL
}

#define CHECK(c) do { if (!(c)) { fprintf(stderr, "%s\n", #c); return 1; } } while (0)

static int swim_after_docking(void)
{
    TICK_WAITING = 0;
    draw_frame(0);
    CHECK(told & (1 << H_SPACE));
    swim_in(NULL, v3(512, 0, 512));
    CHECK(swim_hint == 240 && swim_msg == 0);
    return 0;
}

static int swim_after_camera(void)
{
    mode = FOOT;
    TICK_WAITING = 0;
    hint_now = H_CAMERA;
    news_send();
    CHECK(told & (1 << H_CAMERA));
    swimming = swim_far = 1;
    draw_frame(0);
    CHECK(swim_hint == 359 && swim_msg == 1);
    return 0;
}

static int hints_after_swim(int hint)
{
    swim_in(NULL, v3(512, 0, 512));
    CHECK(swim_hint == 240 && swim_msg == 0);
    swim_hint = 0;
    swim_in(NULL, v3(512, 0, 512));
    CHECK(!swim_hint);
    swim_far = 1;
    mode = FOOT;
    hint_now = -1;
    draw_frame(0);
    CHECK(swim_hint == 359 && swim_msg == 1);
    swim_hint = 0;
    draw_frame(0);
    CHECK(!swim_hint);

    if (hint == H_SPACE) {
        mode = FLY;
        CHECK(hint_pick(NULL) == H_SPACE);
    } else {
        last_mode = FOOT;
        frame_count = 1801;
        CHECK(hint_pick(NULL) == H_CAMERA);
    }
    return 0;
}

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    const char *scenario = argv[1];
    const char *expected_line = "";
    int expected_hint = H_SPACE, expected_told = 1 << H_FOOT;
    int expected_draw = 0, expected_pushes = 0, paused = 0;
    const char *expected_ticker = "";
    TICK_HIST[0] = (u32)(uintptr_t)TICK_SLOTS;
    TICK_HIST[1] = 7;
    tick_quiet = 1;
    TICK_WAITING = 1;
    ship.b.pos.y = (SPACE_HI + 1) << FX;
    hint_now = H_SPACE;
    told = 1 << H_FOOT;

    if (!strcmp(scenario, "swim_after_docking")) return swim_after_docking();
    if (!strcmp(scenario, "swim_after_camera")) return swim_after_camera();
    if (!strcmp(scenario, "docking_after_swim")) return hints_after_swim(H_SPACE);
    if (!strcmp(scenario, "camera_after_swim")) return hints_after_swim(H_CAMERA);

    if (!strcmp(scenario, "duplicate")) {
        TICK_WAITING = 0;
        expected_line = "HOLD SELECT NEAR STATION";
        expected_draw = 1;
        expected_hint = -1;
        expected_told |= 1 << H_SPACE;
    } else if (!strcmp(scenario, "unprompted")) {
        ship.b.pos.y = (SPACE_LO + 1) << FX;
        hint_now = -1;
        expected_line = "HOLD SELECT NEAR STATION";
        expected_draw = 1;
        expected_hint = -1;
        expected_told |= 1 << H_SPACE;
    } else if (!strcmp(scenario, "unrelated") || !strcmp(scenario, "unrelated_ready") ||
               !strcmp(scenario, "unrelated_with_swim")) {
        if (!strcmp(scenario, "unrelated_with_swim")) {
            swim_in(NULL, v3(512, 0, 512));
            CHECK(swim_hint == 240);
            swim_hint = 0;
            swim_far = 1;
            mode = FOOT;
            hint_now = -1;
            draw_frame(0);
            CHECK(swim_hint == 359);
            expected_told = told;
            mode = FLY;
        }
        hint_now = H_CLIMB;
        expected_line = "HOLD SELECT NEAR STATION";
        expected_draw = 1;
        expected_told |= 1 << H_SPACE;
        expected_hint = H_CLIMB;
        if (!strcmp(scenario, "unrelated_ready")) {
            TICK_WAITING = 0;
            expected_ticker = "Climb high for space and Fox Station.";
            expected_pushes = 1;
            expected_told |= 1 << H_CLIMB;
            expected_hint = -1;
        }
    } else if (!strcmp(scenario, "low")) {
        ship.b.pos.y = SPACE_LO << FX;
    } else if (!strcmp(scenario, "job")) {
        job = J_BOUNTY;
        expected_line = "BOUNTY: PIRATES 0";
        expected_draw = 1;
    } else if (!strcmp(scenario, "boss")) {
        boss = 1;
        expected_line = "BOSS TARGET";
        expected_draw = 1;
    } else if (!strcmp(scenario, "mission")) {
        mission_owned = 1;
    } else if (!strcmp(scenario, "docked")) {
        sg_state = SG_DOCKED;
    } else if (!strcmp(scenario, "docked_settings")) {
        sg_state = SG_DOCKED;
        menu = MN_SET;
    } else if (!strcmp(scenario, "docking")) {
        sg_state = SG_DOCKING;
    } else if (!strcmp(scenario, "dead")) {
        sg_state = SG_DEAD;
    } else if (!strcmp(scenario, "paused")) {
        paused = 1;
    } else if (!strcmp(scenario, "level_done")) {
        level_end = 3;
    } else if (!strcmp(scenario, "nohud")) {
        TICK_WAITING = 0;
        expected_ticker = "Hold SELECT near Fox Station to dock.";
        expected_pushes = 1;
        expected_told |= 1 << H_SPACE;
        expected_hint = -1;
    } else {
        return 2;
    }

    draw_frame(paused);

    if (pushes != expected_pushes) {
        fprintf(stderr, "HUD line '%s'; queued %d ticker lines, expected %d (%s)\n",
                hud_line, pushes, expected_pushes, TICK_SLOTS + 500);
        return 1;
    }
    CHECK(hud_lines == expected_draw);
    CHECK(!strcmp(hud_line, expected_line));
    CHECK(hint_now == expected_hint && told == expected_told);
    CHECK(!strcmp(TICK_SLOTS + 500, expected_ticker));
    CHECK(!strcmp(TICK_SLOTS, "Original ticker line"));
    CHECK(TICK_IDX == 1 + expected_pushes && TICK_HIST_N == 1);
    CHECK(TICK_HIST[0] == (u32)(uintptr_t)TICK_SLOTS && TICK_HIST[1] == 7);
    CHECK(dock_menu == !strcmp(scenario, "docked"));
    CHECK(settings_menu == !strcmp(scenario, "docked_settings"));
    if (boss) CHECK(boss_bars == 1);
    return 0;
}
'''


class SpaceGuidanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = os.environ.get("HOSTCC") or shutil.which("gcc") or shutil.which("clang")
        if not compiler:
            raise RuntimeError("space guidance tests need a host C compiler")
        cls.directory = tempfile.TemporaryDirectory(prefix="stuntfox-space-guidance-")
        cls.addClassCleanup(cls.directory.cleanup)
        work = Path(cls.directory.name)
        spacegame = (SRC / "spacegame.c").read_text()
        merge = (SRC / "merge.c").read_text()
        draw = (SRC / "draw2d.c").read_text()
        hud_constants = "\n".join(line for line in spacegame.splitlines() if line.startswith((
            "enum { J_NONE", "enum { MN_MAIN", "static const char *const job_name",
            "#define foes ", "#define NPOD ", "#define NOSE ", "#define SIGHT ",
            "#define INK ", "#define HI ", "#define PANEL ",
        )))
        swim_constants = "\n".join(line.split("/*", 1)[0] for line in merge.splitlines()
                                    if line.startswith(("#define TANK ", "#define SWIM_BODY ")))
        hint_and_swim = "\n".join([swim_constants, *(
            function(merge, name) for name in ("clamp", "swim_in", "hint_pick"))])
        # Retain order and control flow from the real frame, including news_send.
        ticker = merge[merge.index("enum { H_FOOT"):merge.index("/* stunts and knocks:")]
        tail = merge[merge.index("    int done = PB_LEVEL_END == 3;"):
                     merge.index("    hurt_send();", merge.index("    news_send();"))]
        program = work / "space_guidance.c"
        program.write_text(HARNESS.replace("HUD_CONSTANTS", hud_constants)
                           .replace("FORMAT_FUNCTIONS", "\n".join(
                               function(draw, name) for name in ("div10", "d_num", "d_time", "d_cat")))
                           .replace("FLIGHT_HUD", function(spacegame, "sg_hud"))
                           .replace("TICKER_CODE", ticker)
                           .replace("HINT_AND_SWIM", hint_and_swim)
                           .replace("FRAME_TAIL", tail))
        cls.binaries = {}
        for name, flags in (("normal", []), ("nohud", ["-DNOHUD"])):
            binary = work / name
            build = subprocess.run([
                compiler, "-std=c11", "-O2", "-Werror=return-type", "-Wno-pointer-to-int-cast",
                *flags, "-I", str(SRC), str(program), "-o", str(binary),
            ], capture_output=True, text=True)
            if build.returncode:
                raise RuntimeError(build.stdout + build.stderr)
            cls.binaries[name] = binary

    def run_scenario(self, scenario, build="normal"):
        result = subprocess.run([str(self.binaries[build]), scenario], capture_output=True,
                                text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_drawn_docking_line_cancels_same_frame_ticker(self):
        self.run_scenario("duplicate")

    def test_docking_line_also_marks_told_without_a_pending_hint(self):
        self.run_scenario("unprompted")

    def test_unrelated_pending_hint_survives_or_uses_the_ticker(self):
        for scenario in ("unrelated", "unrelated_ready", "unrelated_with_swim"):
            with self.subTest(scenario=scenario):
                self.run_scenario(scenario)

    def test_other_hud_lines_and_hidden_hud_do_not_acknowledge_docking(self):
        for scenario in ("low", "job", "boss", "mission", "docked", "docked_settings",
                         "docking", "dead", "paused", "level_done"):
            with self.subTest(scenario=scenario):
                self.run_scenario(scenario)

    def test_docking_and_camera_acknowledgements_leave_swim_lessons_available(self):
        for scenario in ("swim_after_docking", "swim_after_camera"):
            with self.subTest(scenario=scenario):
                self.run_scenario(scenario)

    def test_swim_lessons_leave_docking_and_camera_ticker_hints_available(self):
        for scenario in ("docking_after_swim", "camera_after_swim"):
            with self.subTest(scenario=scenario):
                self.run_scenario(scenario)

    def test_nohud_keeps_the_ticker_fallback(self):
        self.run_scenario("nohud", "nohud")


if __name__ == "__main__":
    unittest.main()
