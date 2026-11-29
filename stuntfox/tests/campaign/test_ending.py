"""Run the production campaign controller against a small playable-state fixture."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


def function(source, signature):
    start = source.index(signature)
    end, depth = source.index("{", start) + 1, 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


def station_hud_fixture():
    # Compile the exact production HUD body and its small helpers, alongside
    # the real campaign controller. Only room data and drawing endpoints are
    # synthetic; no copied HUD logic or substitute cp_quick_open is used.
    source = Path(os.environ.get("STATION_HUD_SOURCE", ROOT / "src/station.c")).read_text()
    colors = "\n".join(re.findall(r"^#define (?:INK|HI|TITLE|PANEL|HELP) .*", source, re.M))
    return r'''
#include "stage2.h"
#include "station.h"
#include "campaign.h"
#include "draw2d.h"
#include "render.h"
#include "palette.h"
#include "spacegame.h"
#include "spacewalk.h"
#include <stdlib.h>
StState stw;
static const StRoom room = {.title = 0};
static const StUse use = {.label = 1};
static const StCrew crew = {.crew = 1};
const char *const st_crew_name[9] = {"", "CREW"};
#define crew_name st_crew_name
const StRoom *st_room(int index) { return &room; }
const StUse *st_uses(const StRoom *r) { return &use; }
const StCrew *st_crews(const StRoom *r) { return &crew; }
const char *st_text(int id) { return id ? "DOOR" : "ROOM TITLE"; }
void st_draw_labels(void) { d_text(8, 20, "ROOM LABEL", 0); }
static void talk_panel(void) { d_text(8, 100, "DIALOGUE", 0); }
static void screen(void) { d_text(8, 100, "TERMINAL", 0); }
int sg_credits(void);
/* Unrelated terminal actions must not run in the COMMS regression. The
 * complete production key handler remains compiled, including its selection
 * and terminal cleanup. Campaign dispatch is the real cp_open_at(). */
#define ROWS 7
static int list_n(void) { if (stw.term != T_COMMS) abort(); return 5; }
static int cur_chap(void) { abort(); }
static void quick_pick(int i) { abort(); }
static void city_pick(int i) { abort(); }
static int contract_at(int c, int k) { abort(); }
static void take_contract(int m) { abort(); }
static void ace_pick(int i) { abort(); }
static void news(const char *s) { abort(); }
int sw_obj(int *step, int *of) { abort(); }
int sw_job_take(int job) { abort(); }
void sw_job_cancel(void) { abort(); }
int sg_launch(void) { abort(); }
int sg_price(int item) { abort(); }
int sg_buy(int item) { abort(); }
int sg_paint_unlocked(int i) { abort(); }
''' + colors + "\n" + "\n".join(function(source, signature) for signature in (
        "static int news_up(void)", "static char *num(", "void st_hud(void)",
        "static void term_close(void)\n{", "static void term_enter(", "static void term_key(")) + r'''
void st_test_term_key(u16 hit, u16 keys) { term_key(hit, keys); }
'''


class CampaignEndingTests(unittest.TestCase):
    def run_case(self, case=None):
        compiler = os.environ.get("HOSTCC", "cc")
        if not shutil.which(compiler):
            self.skipTest("requires a host C compiler")
        with tempfile.TemporaryDirectory(prefix="stuntfox-ending-") as directory:
            exe = Path(directory) / "ending"
            hud = Path(directory) / "station_hud.c"
            hud.write_text(station_hud_fixture())
            build = subprocess.run([
                compiler, "-std=gnu11", "-O2", "-Wall", "-Wextra",
                "-Wno-pointer-to-int-cast", "-Wno-unused-parameter", "-DSV_HOST",
                "-I", str(ROOT / "src"), "-include", str(ROOT / "tests/campaign/cpmock.h"),
                str(ROOT / "tests/campaign/t_ending.c"), str(ROOT / "src/save.c"),
                str(hud),
                "-o", str(exe),
            ], capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            run = subprocess.run([str(exe)] + ([case] if case else []), capture_output=True, text=True, timeout=15)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            expected = {"station_hud": "station HUD checks passed", "station_comms": "station COMMS checks passed"}
            self.assertIn(expected.get(case, "campaign ending checks passed"), run.stdout)

    def test_completion_input_and_postgame(self):
        self.run_case()

    def test_station_hud_hides_for_modal_and_pause_then_returns(self):
        self.run_case("station_hud")

    def test_station_comms_dispatch_preserves_choice_before_cleanup(self):
        self.run_case("station_comms")


if __name__ == "__main__":
    unittest.main()
