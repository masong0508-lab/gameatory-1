/* Exercise the production SgProgress codec and settings packer, including its
   private ship fields. Unused gameplay sections are removed by the host linker. */
#include <stdio.h>
#include <string.h>
#include <limits.h>
#include "../../src/spacegame.c"
#include "../../src/tree_lod.h"

u16 car_vmax_k, car_grip_k, ship_speed_k, draw_k, ent_far;
u16 car_accel_k, car_steer_k, car_boost_k, car_drift_mu, sw_pack_k;
u8 car_grav_k, car_boost_inf, rag_grav_k, rag_bounce, view_cut, far_fs;
u8 ship_engine, rag_on, rag_fall, rag_wacky, rag_unlock;
s32 tex_wall_far, tex_floor_far, tex_far;
u32 frame_count;
static int host_radio;
int radio_mode(void) { return host_radio; }
void radio_set_mode(int m) { host_radio = m; }
void radio_retheme(void) {}

static int failures, checks;
#define CHECK(ok, label) do { checks++; if (!(ok)) { fprintf(stderr, "FAIL: %s\n", label); failures++; } } while (0)

static void options_default(void)
{
    const u8 zero[OPT_PROGRESS_BYTES] = {0};
    opt_set_progress(zero);
}

static void example(void)
{
    credits = 12345; medals = 5; paints_got = 0x13f;
    laser_lv = 2; engine_lv = 1; rack_lv = 2; shield_lv = 1;
    missiles = 7; paint = 8; jobs_done = 9;
    sg_invert = 1; sg_autoaim = 0; sw_pack = 1;
    rag_on = 1; rag_fall = 1; rag_wacky = 1; rag_unlock = 1;
    radio_set_mode(2);
}

static void tree_save_bytes(void)
{
    /* Source-only golden bytes from the pre-tree codec: every original
       setting has code 1. The new choices must leave all 31 intact. */
    static const u8 golden[OPT_PROGRESS_BYTES] = {
        0x01, 0x44, 0x44, 0x24, 0x24, 0x00, 0x92, 0x12, 0x10, 0x49, 0x95, 0xbb, 0x32
    };
    static const struct { u8 word3_hi, extra_hi, retrieval, tree; } choices[] = {
        {0x00, 0x00, 1, SF_TREE_NORMAL}, {0x00, 0x40, 0, SF_TREE_NORMAL},
        {0x80, 0x00, 1, SF_TREE_SIMPLE}, {0x80, 0x40, 0, SF_TREE_SIMPLE},
        {0x00, 0x80, 1, SF_TREE_MEDIUM}, {0x00, 0xc0, 0, SF_TREE_MEDIUM},
    };
    for (int base = 0; base < 2; base++)
        for (unsigned i = 0; i < sizeof choices / sizeof *choices; i++) {
            u8 want[OPT_PROGRESS_BYTES] = {0}, got[OPT_PROGRESS_BYTES];
            SgProgress saved, loaded;
            u32 words[4];
            if (base)
                memcpy(want, golden, sizeof want);
            want[8] |= choices[i].word3_hi;
            want[12] |= choices[i].extra_hi;
            opt_set_progress(want);
            opt_get_progress(got);
            CHECK(!memcmp(got, want, sizeof got), "tree and retrieval keep exact golden option bytes");
            CHECK(opt_auto_retrieval() == choices[i].retrieval,
                  "tree choice does not change automatic retrieval");
            CHECK(opt_tree_detail() == choices[i].tree, "saved tree choice selects the matching geometry cap");
            if (!base)
                CHECK(draw_k == 256 && prop_k == 256 && opt_tex,
                      "tree detail leaves city/prop reach and textures at their defaults");
            example();
            sg_get_progress(&saved);
            options_default();
            sg_set_progress(&saved);
            sg_get_progress(&loaded);
            CHECK(!memcmp(&saved, &loaded, sizeof saved), "combined choices survive the full equipment image");
            opt_x_keep();
            sg_save(words);
            sg_load(words);
            opt_get_progress(got);
            CHECK(!memcmp(got, want, sizeof got), "tree bits survive the checked level progress words");
            CHECK(rag_on && rag_fall && rag_wacky && rag_unlock && sw_pack,
                  "word 3's new high bit leaves every ragdoll and jet-pack flag intact");
        }
    for (int off = 0; off < 2; off++) {
        u8 bad[OPT_PROGRESS_BYTES] = {0}, got[OPT_PROGRESS_BYTES];
        bad[8] = 0x80;
        bad[12] = off ? 0xc0 : 0x80; /* reserved combined tree code 3 */
        opt_set_progress(bad);
        opt_get_progress(got);
        bad[8] = 0;
        bad[12] &= 0x40;
        CHECK(!memcmp(got, bad, sizeof got), "invalid tree code returns to Normal without changing retrieval");
        CHECK(opt_tree_detail() == SF_TREE_NORMAL, "invalid tree code applies normal geometry");
    }
    /* PR27 Simple and the current retrieval-Off choice both used extras
       0x40000000 with version 1. They are indistinguishable; keep retrieval
       Off and Normal trees. PR27 Normal/Medium retain their exact meaning. */
    u8 old_simple[OPT_PROGRESS_BYTES] = {0};
    old_simple[12] = 0x40;
    opt_set_progress(old_simple);
    CHECK(!opt_auto_retrieval() && opt_tree_detail() == SF_TREE_NORMAL,
          "ambiguous old Simple bytes preserve the current retrieval preference");
    options_default();
}

static void tree_geometry(void)
{
    CHECK(tree_detail_lod(2599, SF_TREE_NORMAL) == SF_TREE_NORMAL &&
          tree_detail_lod(2600, SF_TREE_NORMAL) == SF_TREE_MEDIUM &&
          tree_detail_lod(4199, SF_TREE_NORMAL) == SF_TREE_MEDIUM &&
          tree_detail_lod(4200, SF_TREE_NORMAL) == SF_TREE_SIMPLE,
          "Normal preserves every original distance-tier boundary");
    CHECK(tree_detail_lod(1000, SF_TREE_MEDIUM) == SF_TREE_MEDIUM &&
          tree_detail_lod(4199, SF_TREE_MEDIUM) == SF_TREE_MEDIUM &&
          tree_detail_lod(4200, SF_TREE_MEDIUM) == SF_TREE_SIMPLE,
          "Medium caps the near crown and preserves the far tier");
    CHECK(tree_detail_lod(1000, SF_TREE_SIMPLE) == SF_TREE_SIMPLE &&
          tree_detail_lod(6000, SF_TREE_SIMPLE) == SF_TREE_SIMPLE &&
          tree_detail_lod(1000, -1) == SF_TREE_NORMAL &&
          tree_detail_lod(1000, 255) == SF_TREE_NORMAL,
          "Simple caps crowns at all depths; invalid caps use Normal");
}

static void tree_menu(void)
{
    u8 packed[OPT_PROGRESS_BYTES], zero[OPT_PROGRESS_BYTES] = {0};
    options_default();
    opt_open();
    for (int i = 0; i < 32; i++)
        opt_input(KEY_DOWN, KEY_DOWN); /* 31 originals, Auto retrieval, Tree detail */
    opt_input(KEY_LEFT, KEY_LEFT);
    CHECK(opt_tree_detail() == SF_TREE_MEDIUM && opt_auto_retrieval(), "Tree detail row selects Medium independently");
    opt_input(KEY_LEFT, KEY_LEFT);
    opt_input(KEY_LEFT, KEY_LEFT);
    CHECK(opt_tree_detail() == SF_TREE_SIMPLE && opt_auto_retrieval(), "Tree detail clamps at Simple");
    opt_input(KEY_UP, KEY_UP);
    opt_input(KEY_RIGHT, KEY_RIGHT);
    CHECK(!opt_auto_retrieval() && opt_tree_detail() == SF_TREE_SIMPLE, "retrieval row leaves Simple trees unchanged");
    opt_input(KEY_UP, KEY_UP);
    opt_input(KEY_RIGHT, KEY_RIGHT);
    CHECK(opt_theme && !opt_auto_retrieval() && opt_tree_detail() == SF_TREE_SIMPLE,
          "changing an original row retains both virtual choices");
    opt_input(KEY_DOWN, KEY_DOWN);
    opt_input(KEY_A, KEY_A);
    CHECK(opt_auto_retrieval() && opt_tree_detail() == SF_TREE_SIMPLE, "defaulting retrieval leaves tree detail alone");
    opt_input(KEY_DOWN, KEY_DOWN);
    opt_input(KEY_A, KEY_A);
    opt_input(KEY_RIGHT, KEY_RIGHT);
    CHECK(opt_tree_detail() == SF_TREE_NORMAL && opt_theme, "A defaults trees to Normal; right clamps there");
    opt_x_keep();                  /* isolate the tree change from the earlier theme choice */
    opt_input(KEY_LEFT, KEY_LEFT);
    CHECK(opt_x_bad(), "Medium tree change differs from the checked extras mirror");
    opt_x_keep();
    CHECK(!opt_x_bad(), "the checked mirror retains Medium tree detail");
    opt_input(KEY_UP, KEY_UP);
    opt_input(KEY_RIGHT, KEY_RIGHT);
    opt_input(KEY_DOWN, KEY_DOWN);
    opt_input(KEY_DOWN, KEY_DOWN);   /* Player model */
    opt_input(KEY_DOWN, KEY_DOWN);   /* Reset all */
    CHECK(!opt_input(KEY_A, KEY_A), "Reset all stays on the settings page");
    opt_get_progress(packed);
    CHECK(!memcmp(packed, zero, sizeof packed) && opt_auto_retrieval() && opt_tree_detail() == SF_TREE_NORMAL,
          "Reset all clears both virtual choices and retains the zero default encoding");
    opt_input(KEY_DOWN, KEY_DOWN);
    CHECK(opt_input(KEY_A, KEY_A), "Back still exits after both virtual rows");
}

static void retrieval_round_trip(void)
{
    u8 options[OPT_PROGRESS_BYTES] = {0}, got[OPT_PROGRESS_BYTES];
    SgProgress saved;
    options_default();
    opt_get_progress(got);
    CHECK(opt_auto_retrieval() && !(got[12] & 0x40), "old zero settings keep auto retrieval on");
    options[12] = 0x40;             /* previously unused extras bit 30: retrieval Off */
    opt_set_progress(options);
    opt_get_progress(got);
    CHECK(!opt_auto_retrieval() && !memcmp(options, got, sizeof got), "auto retrieval Off survives the production option codec");
    example();
    sg_get_progress(&saved);
    options_default();
    sg_set_progress(&saved);
    opt_get_progress(got);
    CHECK(!memcmp(options, got, sizeof got), "auto retrieval Off survives campaign save and reload");
    CHECK(credits == 12345 && sw_pack && rag_on && rag_fall && rag_wacky && rag_unlock,
          "retrieval preference leaves existing equipment and ragdoll flags intact");
    options[12] |= 0x80;            /* Medium tree detail alongside retrieval Off */
    opt_set_progress(options);
    opt_get_progress(got);
    CHECK(got[12] == 0xc0, "retrieval Off and Medium trees retain their independent bits");
    options_default();
    opt_get_progress(got);
    CHECK(!(got[12] & 0x40), "loading old default settings restores automatic retrieval");
}

static void retrieval_menu(void)
{
    u8 options[OPT_PROGRESS_BYTES];
    u32 progress[4] = {0};
    options_default();
    opt_open();
    opt_input(KEY_UP, KEY_UP);       /* Back, Reset all, Player model, Tree detail, Auto retrieval */
    opt_input(KEY_UP, KEY_UP);
    opt_input(KEY_UP, KEY_UP);
    opt_input(KEY_UP, KEY_UP);
    opt_input(KEY_UP, KEY_UP);
    CHECK(!opt_input(KEY_RIGHT, KEY_RIGHT) && !opt_auto_retrieval(),
          "Game options can turn auto retrieval off");
    CHECK(opt_x_bad(), "unsaved retrieval change is detected against the checked mirror");
    opt_x_keep();
    CHECK(!opt_x_bad(), "retrieval preference can be kept in the checked mirror");
    opt_save(progress);
    opt_load(progress);
    CHECK(!opt_auto_retrieval(), "level reload preserves retrieval through the existing extras mirror");
    opt_input(KEY_UP, KEY_UP);       /* an existing option: Theme */
    opt_input(KEY_RIGHT, KEY_RIGHT);
    opt_get_progress(options);
    CHECK(opt_theme && !opt_auto_retrieval() && (options[12] & 0x60) == 0x60,
          "changing an existing option does not clear retrieval Off");
    opt_input(KEY_A, KEY_A);
    CHECK(!opt_theme && !opt_auto_retrieval(), "defaulting another row leaves retrieval alone");
    opt_input(KEY_DOWN, KEY_DOWN);
    opt_input(KEY_A, KEY_A);
    CHECK(opt_auto_retrieval(), "A defaults the retrieval row to On");
    opt_input(KEY_LEFT, KEY_LEFT);
    CHECK(opt_auto_retrieval(), "retrieval row clamps at On");
    opt_input(KEY_RIGHT, KEY_RIGHT);
    opt_input(KEY_RIGHT, KEY_RIGHT);
    CHECK(!opt_auto_retrieval(), "retrieval row clamps at Off");
    CHECK(opt_input(KEY_B, KEY_B), "B leaves the options page");
    opt_open();
    CHECK(!opt_auto_retrieval(), "reopening options preserves retrieval choice");
    opt_input(KEY_UP, KEY_UP);
    CHECK(opt_input(KEY_A, KEY_A), "Back still exits after the added row");
    opt_input(KEY_UP, KEY_UP);       /* Reset all */
    CHECK(!opt_input(KEY_A, KEY_A) && opt_auto_retrieval(), "Reset all includes automatic retrieval");
    opt_get_progress(options);
    const u8 zero[OPT_PROGRESS_BYTES] = {0};
    CHECK(!memcmp(options, zero, sizeof options), "Reset all preserves the all-zero default save encoding");
}

static void fox_model_option(void)
{
    u8 options[OPT_PROGRESS_BYTES] = {0}, got[OPT_PROGRESS_BYTES];
    u32 words[4] = {0};
    options_default();
    CHECK(!opt_fox_model(), "old zero settings default to Classic player model");
    options[0] = 8;
    options[12] = 0xc0;
    opt_set_progress(options);
    opt_get_progress(got);
    CHECK(opt_fox_model() && !memcmp(options, got, sizeof got), "Fox option survives codec with retrieval and tree detail");
    opt_save(words);
    opt_load(words);
    CHECK(opt_fox_model(), "Fox option survives checked level words");
    SgProgress saved;
    example();
    sg_get_progress(&saved);
    options_default();
    sg_set_progress(&saved);
    CHECK(opt_fox_model(), "Fox option survives campaign save");
    opt_open();
    for (int i = 0; i < 33; ++i) opt_input(KEY_DOWN, KEY_DOWN);
    opt_input(KEY_A, KEY_A);
    CHECK(!opt_fox_model(), "A defaults Fox row to Classic");
    opt_input(KEY_RIGHT, KEY_RIGHT);
    CHECK(opt_fox_model(), "right enables Fox model");
    opt_input(KEY_DOWN, KEY_DOWN);
    opt_input(KEY_A, KEY_A);
    opt_get_progress(got);
    CHECK(!opt_fox_model() && !memcmp(got, (u8[OPT_PROGRESS_BYTES]){0}, sizeof got), "Reset all clears Fox model");
}

int main(void)
{
    SgProgress saved, got, old;
    u8 options[OPT_PROGRESS_BYTES], before[OPT_PROGRESS_BYTES], after[OPT_PROGRESS_BYTES];
    fox_model_option();
    tree_save_bytes();
    tree_geometry();
    tree_menu();
    retrieval_round_trip();
    retrieval_menu();
    options_default();
    example();
    sg_get_progress(&saved);
    CHECK(sizeof saved == 32, "SgProgress stays 32 bytes");
    CHECK(saved.spare[0] == 'S' && saved.spare[1] == 1, "extension has a magic and version");
    CHECK(saved.spare[2] == (31 | 2 << 5), "pack, ragdoll and radio flags are serialized");

    /* Different bit patterns cover every packed option word and invalid codes.
       Compare the canonical, range-checked image after a real codec round trip. */
    for (int k = 0; k < 128; k++) {
        for (int i = 0; i < OPT_PROGRESS_BYTES; i++)
            options[i] = k * 37 + i * 19;
        opt_set_progress(options);
        example();
        sg_get_progress(&saved);
        options_default();
        credits = 0; missiles = 0; sw_pack = rag_on = rag_fall = rag_wacky = rag_unlock = 0;
        radio_set_mode(0);
        sg_set_progress(&saved);
        sg_get_progress(&got);
        CHECK(!memcmp(&saved, &got, sizeof got), "all settings and ship progress round trip");
        CHECK(credits == 12345 && rack_lv == 2 && missiles == 7 && paint == 8,
              "paid equipment and selected paint restore");
        CHECK(sw_pack && rag_on && rag_fall && rag_wacky && rag_unlock && radio_mode() == 2,
              "jet pack, ragdolls and radio restore");
    }

    old = saved;
    memset(old.spare, 0, sizeof old.spare);
    options_default();
    opt_get_progress(before);
    sw_pack = 0; rag_on = rag_fall = rag_wacky = rag_unlock = 0; radio_set_mode(1);
    sg_set_progress(&old);
    opt_get_progress(after);
    CHECK(!memcmp(before, after, sizeof before) && !sw_pack && !rag_on && radio_mode() == 1,
          "old zero-spare saves preserve current extras and load on cold defaults");
    CHECK(credits == old.credits && rack_lv == old.rack && paint == old.paint,
          "legacy saves still restore their original fields");
    old.spare[0] = 'S'; old.spare[1] = 99;
    memset(old.spare + 2, 0xff, sizeof old.spare - 2);
    sg_set_progress(&old);
    opt_get_progress(after);
    CHECK(!memcmp(before, after, sizeof before) && !sw_pack && radio_mode() == 1,
          "unknown extension versions do not apply unrecognized bytes");

    memset(&old, 0xff, sizeof old);
    old.credits = -1;
    old.spare[0] = 'S'; old.spare[1] = 1;
    sg_set_progress(&old);
    CHECK(credits == 0 && medals == 0xfff && paints_got == 0xfff,
          "credits and unlock masks are bounded");
    CHECK(laser_lv == 2 && engine_lv == 2 && rack_lv == 2 && shield_lv == 2 && missiles == 8 && paint == 0,
          "out-of-range equipment and paint are clamped");
    CHECK(sg_invert == 1 && sg_autoaim == 1 && sw_pack == 1 && radio_mode() == 0,
          "boolean flags and invalid radio mode are sanitized");
    CHECK(car_vmax_k == 256 && ship_speed_k == 256 && sg_shield_k == 4 && car_accel_k == 256,
          "invalid multi-choice setting codes use their defaults");
    old.credits = INT_MAX;
    sg_set_progress(&old);
    CHECK(credits == 9999999, "credit upper limit is retained");
    printf("progress codec: %d checks, %d failures\n", checks, failures);
    return failures != 0;
}
