/* Fox Station (stage 2, S; station.h): the walker, the cameras, the doors, the crew's talk, the things to look at, the terminals and
   the quick menu. The hangar is room 0 and stays the docked view it always was (spacegame.c's menu and hangar_draw); the STATION line
   of its menu (or B) walks out to the hub, and from then on this file has the keys (st_tick) and the picture (st_view, stationdraw.c's
   st_draw_room). What the rooms are, who stands in them and what they say is ROM data (st_blob, tools/content/station.py); nothing of
   it is kept in RAM but the 52-byte StState and one byte. Nothing here prints on Payback's ticker: news is a line over the picture.
   (tests/campaign/test_ending.py builds its fixture from this file's text: the functions it takes by name, st_hud, talk_panel,
   term_key and their helpers, call nothing but each other, the campaign and draw2d.) */
#include "stage2.h"
#include "station.h"
#include "station_prompts.h"
#include "campaign.h"
#include "mission.h"
#include "spacegame.h"
#include "spacewalk.h"
#include "draw2d.h"
#include "render.h"
#include "palette.h"

#define INK COLOR(M_CREAM, 3, 0)
#define HI COLOR(M_ACCENT, 3, 0)
#define TITLE COLOR(M_GLOW, 3, 0)
#define DIM COLOR(M_STEEL, 1, 0)
#define PANEL COLOR(M_ROAD, 0, 0)
#define HELP COLOR(M_STEEL, 3, 0)
#define GOOD COLOR(M_GRASS, 3, 0)

#define WALK 22                    /* units a tick: 1300 a second */
#define RUN 35                     /* 2100 a second (R) */
#define BODY 130                   /* how close to a wall or a box the walker's middle comes */
#define CREWR 200                  /* ... and to a crew member */
#define TALKR 330                  /* how near one must be to be spoken to */
#define SHOT_BACK 840              /* the conversation's shot: the camera this far in front of the speaker, */
#define SHOT_H 280                 /* at this height, */
#define SHOT_TY 110                /* looking at this height at the speaker's depth (his feet come just over the dialogue's panel), */
#define SHOT_GAP 44                /* and to the side, so that the pilot stands this many pixels beside the speaker (more is not sought), */
#define SHOT_EDGE 32               /* ... the two of them at least this far inside the picture's sides, */
#define SHOT_SIDE 480              /* ... the camera no farther to the side of the speaker than this, */
#define SHOT_WALL 200              /* ... and no nearer a side wall than this */
#define DWELL 30                   /* ticks (half a second) a camera node holds before the next cut */
#define HYST 256                   /* a node holds its walker this far outside its own region */
#define DOOR_CD 40                 /* ticks after a room change before a door may be taken */
#define MSG_TICKS 180
#define CITY_MEDALS 6              /* medals a city has (save.c counts the same six bits) */
#define PROMPT_IN 8                /* ticks a thing is in reach before its prompt shows, and ticks a prompt stays once nothing is (near_scan) */
#define PROMPT_OUT 20
#define PAN 12                     /* ticks a page stays as it is (no more than two or three flashes a second at the fastest button) */
#define TURN 60                    /* ... and the Nav board's HOLO MAP or SPACE WALKS, after LEFT RIGHT turned one into the other (a second) */
#define ROWS 7                     /* lines a list shows */

StState stw;
static u8 blob_ok;
static s32 iabs(s32 v) { return v < 0 ? -v : v; }                 /* 0 not looked at yet, 1 good, 2 not there or wrong */

extern int cp_travel(int c);
extern void cp_open_at(int line);  /* campaign.c: the quick menu, at one of its lines */

/* ---- the blob ---- */
static const StHead *hd(void) { return (const StHead *)st_blob; }
const StHead *st_head(void) { return hd(); }
int st_ok(void)
{
    if (!blob_ok) {
        const StHead *h = hd();
        blob_ok = 2;
        if (!((unsigned long)h & 3) && h->magic == ST_MAGIC && h->ver == ST_VER && h->nroom == R_N && h->size >= sizeof(StHead) &&
            h->size < 0x100000 && h->off_text < h->size && h->off_sky < h->size && h->nfig > C_FOX && h->look0 <= h->nent)
            blob_ok = 1;
    }
    return blob_ok == 1;
}
const StRoom *st_room(int r) { return (const StRoom *)(st_blob + hd()->off_room) + r; }
const StCam *st_cams(const StRoom *rm) { return (const StCam *)(st_blob + rm->off_cam); }
const StUse *st_uses(const StRoom *rm) { return (const StUse *)(st_blob + rm->off_use); }
const StCrew *st_crews(const StRoom *rm) { return (const StCrew *)(st_blob + rm->off_crew); }
const StMore *st_more(const StRoom *rm) { return (const StMore *)(st_blob + rm->off_more); }
typedef struct { s16 x0, z0, x1, z1; } Box;
static const Box *boxes(const StRoom *rm) { return (const Box *)(st_blob + rm->off_box); }
static const StNode *node(int i) { return (const StNode *)(st_blob + hd()->off_node) + i; }
static const StEnt *ent(int i) { return (const StEnt *)(st_blob + hd()->off_ent) + i; }
const StNode *st_node(int i) { return node(i); }
const StEnt *st_ent(int i) { return ent(i); }
const char *st_text(int id)
{
    const u8 *t = st_blob + hd()->off_text;
    return id < hd()->ntext ? (const char *)t + ((const u32 *)t)[id] : "";
}

/* ---- what the campaign says (cond bytes: tools/content/station.py) ---- */
static int chap_done(int k)
{
    if (k >= ms_nchap())
        return 0;
    int n = ms_chap(k)->nact;
    n = n > 8 ? 8 : n;
    int m = (1 << n) - 1;
    return n && (cp_prog.acts[k] & m) == m;
}

/* the chapter this level is of (the one playing, else the first of this map) */
static int cur_chap(void)
{
    if (cp_active() && cp_prog.chap_cur < ms_nchap())
        return cp_prog.chap_cur;
    for (int c = 0; c < ms_nchap(); c++)
        if (ms_chap(c)->map == s2f.map && !(ms_chap(c)->flags & CH_RESERVED))
            return c;
    return -1;
}

static int cond_ok(int c)
{
    int r, neg = c & 0x80;
    c &= 0x7f;
    if (!c)
        r = 1;
    else if (c < 0x20)
        r = cp_prog.chap_unlocked >= c - 0x10;
    else if (c < 0x30)
        r = cur_chap() == c - 0x20;                      /* (the station hangs over that chapter's city now) */
    else if (c < 0x50)
        r = chap_done(c - 0x30);
    else if (c < 0x58)
        r = cp_flag(c - 0x50);
    else if (c < 0x60)
        r = cp_unlocked(c - 0x58);
    else
        r = c == 0x60 && cp_ace();
    return neg ? !r : r;
}
int st_cond(int c) { return cond_ok(c); }

static void news(const char *s)
{
    stw.msg = s;
    stw.msg_end = s2f.ticks + MSG_TICKS;
}
static int news_up(void) { return stw.msg && sf_deadline_pending(s2f.ticks, stw.msg_end); }

/* ---- rooms ---- */
static int in_box(const StRoom *rm, int x, int z, int pad)
{
    const Box *b = boxes(rm);
    for (int i = 0; i < rm->nbox; i++)
        if (x > b[i].x0 - pad && x < b[i].x1 + pad && z > b[i].z0 - pad && z < b[i].z1 + pad)
            return 1;
    return 0;
}

static int free_at(const StRoom *rm, int x, int z)
{
    if (x < -rm->hx + 140 || x > rm->hx - 140 || z < rm->zmin || z > rm->hz - 140 || in_box(rm, x, z, BODY))
        return 0;
    const StCrew *c = st_crews(rm);
    for (int i = 0; i < rm->ncrew; i++) {
        s32 dx = x - c[i].x, dz = z - c[i].z, d = dx * dx + dz * dz;
        if (d >= CREWR * CREWR || !cond_ok(c[i].cond))
            continue;
        dx = stw.x - c[i].x, dz = stw.z - c[i].z;        /* (a step away from them is always free: whoever turns up where he stands does not hold him) */
        if (d <= dx * dx + dz * dz)
            return 0;
    }
    return 1;
}

static int cam_in(const StCam *c, int x, int z, int pad)
{
    return x >= c->x0 - pad && x <= c->x1 + pad && z >= c->z0 - pad && z <= c->z1 + pad;
}

/* the camera node for the walker: his own node while he is within its region and the hysteresis band, else the first that holds him
   (or the nearest by x) */
static int want_node(const StRoom *rm)
{
    const StCam *c = st_cams(rm);
    if (stw.node < rm->ncam && cam_in(&c[stw.node], stw.x, stw.z, HYST))
        return stw.node;
    int best = 0, bd = 1 << 30;
    for (int i = 0; i < rm->ncam; i++) {
        if (cam_in(&c[i], stw.x, stw.z, 0))
            return i;
        int d = stw.x < c[i].x0 ? c[i].x0 - stw.x : stw.x > c[i].x1 ? stw.x - c[i].x1 : 0;
        if (d < bd)
            bd = d, best = i;
    }
    return best;
}

/* the crew member of this room who is speaking (his record's index), or -1: nobody of this room is */
static int speaker(const StRoom *rm)
{
    const StCrew *k = st_crews(rm);
    if (stw.dent && stw.dcrew)
        for (int i = 0; i < rm->ncrew; i++)
            if (k[i].crew == stw.dcrew && cond_ok(k[i].cond))
                return i;
    return -1;
}

/* the camera in use is the conversation shot (cam_goal's): from the press that starts a talk with somebody of this room to the one
   that ends it, the frames on which the dialogue's panel comes and goes and the camera sets off. People are drawn whole while it
   is (the picture then stands still and is kept), and in their lighter room versions under the room's own cameras: they change
   from one to the other only there, never in a picture that is being watched */
int st_shot(void)
{
    return speaker(st_room(stw.room)) >= 0;
}

/* the conversation shot's x. The camera looks straight along z from SHOT_BACK in front of the speaker, so the two stand apart in
   the picture by how far apart they stand across the room and, when the pilot stands nearer the camera than the speaker (he
   walked up to him from the camera's side) or farther, by parallax: the camera's x moves the nearer one more. Of the camera's
   places along x (a step of 40 either side of the speaker, within the room's walls) the one where the two stand farthest apart,
   up to SHOT_GAP pixels, both well inside the picture, and then the pair nearest the middle; of two alike, the one nearer the
   camera now (it glides less, and the choice holds while it glides) */
static int shot_x(const StRoom *rm, const StCrew *k)
{
    int dz = stw.z - k->z, lim = rm->hx - SHOT_WALL, x = k->x, best = -0x7fffffff;
    int df = SHOT_BACK + (dz < -SHOT_BACK / 2 ? -SHOT_BACK / 2 : dz);   /* the pilot's depth (nobody is spoken to from nearer) */
    lim = lim < 0 ? 0 : lim;
    for (int s = -SHOT_SIDE; s <= SHOT_SIDE; s += 40) {
        int at = k->x + s;
        at = at < -lim ? -lim : at > lim ? lim : at;
        int a = FOCAL_NORMAL * (k->x - at) / SHOT_BACK, b = FOCAL_NORMAL * (stw.x - at) / df;   /* (their x from the middle) */
        int gap = iabs(b - a), out = (iabs(a) > iabs(b) ? iabs(a) : iabs(b)) - (120 - SHOT_EDGE);
        int score = 4 * (gap < SHOT_GAP ? gap : SHOT_GAP) - (iabs(a + b) >> 1) - (out > 0 ? 8 * out : 0) - (iabs(at - stw.bx) >> 7);
        if (score > best)
            best = score, x = at;
    }
    return x;
}

/* where the camera wants to be (x, y, z, the height and the depth it looks at): at its node, gone `follow` of the way along x with
   the walker; in a talk, low in front of the speaker, so that he stands clear over the dialogue's panel with the pilot beside him */
static void cam_goal(const StRoom *rm, s16 *g)
{
    const StCam *c = &st_cams(rm)[stw.node];
    int i = speaker(rm);
    g[0] = c->px + ((stw.x - ((c->x0 + c->x1) >> 1)) * c->follow >> 8);
    g[1] = c->py, g[2] = c->pz, g[3] = c->ty, g[4] = c->tz;
    if (i >= 0) {
        const StCrew *k = &st_crews(rm)[i];
        g[0] = shot_x(rm, k);
        g[1] = SHOT_H, g[2] = k->z - SHOT_BACK, g[3] = SHOT_TY, g[4] = k->z;
    }
}

static void snap_cam(void)
{
    s16 g[5];
    cam_goal(st_room(stw.room), g);
    stw.bx = g[0], stw.by = g[1], stw.bz = g[2], stw.bty = g[3], stw.btz = g[4];
}

static int ease(int v, int t, int sh)                    /* a part of the way (a quarter, an eighth, a sixteenth), and the last few units one a tick */
{
    int d = t - v, m = d >> sh;
    return v + (m ? m : d > 0);
}

static void cam_tick(void)
{
    const StRoom *rm = st_room(stw.room);
    if (stw.dwell)
        stw.dwell--;
    int want = want_node(rm);
    if (want != stw.node && !stw.dwell)
        stw.node = want, stw.dwell = DWELL;
    /* it glides to where it wants to be (a cut is a quick pan, not a jump: nothing on the screen changes all at once), into a
       conversation slowly, and up out of one (the only time it is under where it wants to be) less slowly */
    s16 g[5];
    cam_goal(rm, g);
    int sh = speaker(rm) >= 0 ? 4 : stw.by + 8 < g[1] ? 3 : 2;
    stw.bx = ease(stw.bx, g[0], sh), stw.by = ease(stw.by, g[1], sh), stw.bz = ease(stw.bz, g[2], sh);
    stw.bty = ease(stw.bty, g[3], sh), stw.btz = ease(stw.btz, g[4], sh);
}

/* walk into room `to` from room `from` (from = to when he arrives out of the hangar): at the door that leads back, clear of its trigger */
static void go_room(int to, int from)
{
    if (to == R_HANGAR) {
        stw.room = R_HANGAR;
        stw.term = stw.dent = 0;
        stw.sway = 128, stw.idle = 0, stw.same = 0;
        stw.cd = DOOR_CD;                                /* (the way back in waits too: hub and hangar do not swap faster than a flicker) */
        return;
    }
    const StRoom *rm = st_room(to);
    const StUse *u = st_uses(rm);
    int sx = 0, sz = 0;
    for (int i = 0; i < rm->nuse; i++)
        if (u[i].kind == U_DOOR && u[i].arg == from)
            sx = u[i].sx, sz = u[i].sz;
    stw.room = to;
    stw.x = sx, stw.z = sz;
    stw.yaw = 0;
    stw.term = stw.dent = stw.cur = stw.top = stw.page = stw.confirm = stw.near = stw.idle = 0;
    stw.cd = DOOR_CD;
    stw.node = 0;
    stw.node = want_node(rm);
    stw.dwell = DWELL;
    snap_cam();
    stw.same = 0;
}

int st_enter(void)
{
    if (!st_ok())
        return 0;
    if (!stw.cd || cp_ending())                          /* (the last ending card's A: ENTER FOX STATION always does) */
        go_room(R_HUB, R_HANGAR);
    return 1;
}

int st_active(void) { return stw.room != R_HANGAR; }

/* ---- the talk ---- */
/* what the crew have said is kept in Prog's spare bytes (one bit a story talk's id: 1..63 in bytes 1..8, 64..127 in bytes 10..17;
   byte 9 is the space walks'): saved with the campaign. Chatter, messages and looks have ids from 128 up, and nothing is kept */
static u8 *heard_at(int id) { return id < 64 ? &cp_prog.spare[1 + (id >> 3)] : id < 128 ? &cp_prog.spare[10 + ((id - 64) >> 3)] : 0; }
static int heard(int id) { return id < 128 && (*heard_at(id) >> (id & 7) & 1); }
int st_heard(int id) { return heard(id); }

static int pick_entry(int crew)
{
    const StHead *h = hd();
    int n = 0;
    for (int i = 0; i < h->nent; i++) {
        const StEnt *e = ent(i);
        if (e->crew != crew || (e->flags & (E_MSG | E_LOG | E_LOOK)) || !cond_ok(e->cond))
            continue;
        if (e->flags & E_REPEAT)
            n++;
        else if (!heard(e->id))
            return i;
    }
    if (!n)
        return -1;
    int k = stw.chat++ % n;                              /* all said: the chatter, in turn */
    for (int i = 0; i < h->nent; i++) {
        const StEnt *e = ent(i);
        if (e->crew == crew && (e->flags & E_REPEAT) && cond_ok(e->cond) && !k--)
            return i;
    }
    return -1;
}

static void start_talk(int crew)
{
    int i = pick_entry(crew);
    if (i < 0)
        return;
    stw.dcrew = crew;
    stw.dent = ent(i)->id;
    stw.dnode = ent(i)->node;
    stw.moving = 0;                                      /* (he stands still to listen, and turns to whoever speaks) */
    const StRoom *rm = st_room(stw.room);
    int k = speaker(rm);
    if (k >= 0)
        stw.yaw = fatan2(st_crews(rm)[k].x - stw.x, st_crews(rm)[k].z - stw.z);
}

/* a thing to look at: its lines come up as a talk nobody speaks (no portrait, no camera move, nothing kept) */
static void start_look(int n)
{
    int i = hd()->look0 + n;
    if (i >= hd()->nent || !(ent(i)->flags & E_LOOK))
        return;
    stw.dcrew = 0;
    stw.dent = ent(i)->id;
    stw.dnode = ent(i)->node;
    stw.moving = 0;
}

/* contract k of this chapter, or 0 */
static int contract_at(int c, int k)
{
    if (c < 0)
        return 0;
    const Chapter *ch = ms_chap(c);
    for (int m = ch->mis0; m < ch->mis0 + ch->nmis; m++) {
        const MisDef *d = ms_def(m);
        if (d && d->kind == MK_CONTRACT && !k--)
            return m + 1;
    }
    return 0;
}

static int contract_n(int c)
{
    int n = 0;
    while (contract_at(c, n))
        n++;
    return n;
}

static void term_close(void);
static void take_mis(int m, const char *ok)
{
    if (ms_state() == MS_RUN || ms_state() == MS_PAUSED) {
        news("FINISH YOUR MISSION FIRST");
        return;
    }
    ms_start(m);
    news(ok);
}
static void take_contract(int m) { take_mis(m, "CONTRACT TAKEN. LAUNCH WHEN READY."); }

/* ---- the city board (Ops, the contracts screen's second page): one contract a city, and a bonus once one is done there. Rook opens it
   after chapter 2 (campaign flag 3); Pip's (4) and Nova's (5) talks add 50 each to every bonus. Claimed bonuses are Prog.story[3..4] ---- */
static int open_chaps(void)
{
    int n = cp_prog.chap_unlocked + 1;
    return n > ms_nchap() ? ms_nchap() : n;
}
static int bonus_got(int c) { return c < 16 && (cp_prog.story[3 + (c >> 3)] >> (c & 7) & 1); }
static int bonus_of(int c) { return 100 + 20 * c + 50 * cp_flag(4) + 50 * cp_flag(5); }
/* a bonus is paid into a running campaign only: a stopped one's CONTINUE (after a cold boot) puts back the credits its image was
   stopped with, and the bonus would be gone and still marked claimed */
static int claimable(int c) { return cp_active() && cp_prog.contracts[c] && !bonus_got(c); }
static int rot_contract(int c)                           /* the contract this city offers now: they rotate as one is done */
{
    int n = contract_n(c);
    return n ? contract_at(c, cp_prog.contracts[c] % n) : 0;
}
static void city_pick(int c)
{
    if (claimable(c)) {
        cp_prog.story[3 + (c >> 3)] |= 1 << (c & 7);
        sg_give(bonus_of(c));
        news("BONUS PAID");
    } else if (!cp_active()) {
        news("START THE CAMPAIGN FIRST");
    } else if (c == cur_chap()) {
        int m = rot_contract(c);
        if (m)
            take_contract(m - 1);
        else
            news("NO CONTRACT HERE");
    } else {
        int r = cp_travel(c);
        news(r == 1 ? "TRAVELLING..." : r == 2 ? "BOOKED: GO WHEN THIS LEVEL ENDS" : "NOT YET OPEN");
        if (r == 1)
            term_close();
    }
}

/* ---- Kestrel's board (Quarters, the log's second page): three challenges of the cities, chapter and challenge number. Her talks open
   them (flags 6: the first two, 7: the third). The first time each is done pays 150, in Ace mode 300 more (Prog.story[2]: bits 0..2
   done, 3..5 done in Ace mode); campaign.c's mis_done calls st_chal_done ---- */
static const u8 ace_tab[3][2] = {{0, 2}, {3, 6}, {6, 2}};
static int ace_open(int i) { return cp_flag(i < 2 ? 6 : 7); }
static int chal_at(int c, int o)
{
    if (c >= ms_nchap())
        return 0;
    const Chapter *ch = ms_chap(c);
    for (int m = ch->mis0; m < ch->mis0 + ch->nmis; m++) {
        const MisDef *d = ms_def(m);
        if (d && d->kind == MK_CHAL && !o--)
            return m + 1;
    }
    return 0;
}
void st_chal_done(int c, int o)
{
    for (int i = 0; i < 3; i++) {
        if (ace_tab[i][0] != c || ace_tab[i][1] != o || !ace_open(i))
            continue;
        if (!(cp_prog.story[2] >> i & 1))
            cp_prog.story[2] |= 1 << i, sg_give(150);
        if (cp_ace() && !(cp_prog.story[2] >> (3 + i) & 1))
            cp_prog.story[2] |= 1 << (3 + i), sg_give(300);
    }
}
static void ace_pick(int i)
{
    int c = ace_tab[i][0], m = chal_at(c, ace_tab[i][1]);
    if (!ace_open(i))
        news("KESTREL OPENS IT LATER");
    else if (!cp_active())
        news("START THE CAMPAIGN FIRST");
    else if (!m)
        news("NOT IN THIS ROM");
    else if (c == cur_chap())
        take_mis(m - 1, "CHALLENGE SET. LAUNCH WHEN READY.");
    else {
        int r = cp_travel(c);
        news(r == 1 ? "TRAVELLING..." : r == 2 ? "BOOKED: GO WHEN THIS LEVEL ENDS" : "NOT YET OPEN");
        if (r == 1)
            term_close();
    }
}

static void do_act(int act)
{
    int a = act >> 3;
    switch (act & 7) {
    case A_UNLOCK: cp_unlock(a); break;
    case A_SET: cp_set(a, 1); break;
    case A_START: {
        int m = contract_at(cur_chap(), a);
        if (m)
            take_contract(m - 1);
        break;
    }
    case A_OPEN:
        stw.term = a;
        stw.cur = stw.top = stw.page = stw.confirm = stw.tab = 0;
        break;
    }
}

static void talk_key(u16 hit)
{
    if (hit & KEY_B) {
        stw.dent = 0;                                    /* (cut short: not heard, nothing raised) */
        return;
    }
    if (!(hit & KEY_A))
        return;
    const StNode *n = node(stw.dnode);
    int act = n->act;
    if (n->next) {
        stw.dnode = n->next;
        do_act(act);
        return;
    }
    int id = stw.dent, crew = stw.dcrew;
    stw.dent = 0;
    if (!crew)
        return;                                          /* (a look) */
    if (heard_at(id))
        *heard_at(id) |= 1 << (id & 7);
    s2_ev(EV_TALK, crew, id);
    do_act(act);
}

/* ---- terminals: lists ---- */
static int list_n(void)
{
    int c = cur_chap(), n = 0;
    switch (stw.term) {
    case T_CONTRACT: return stw.tab ? (cp_flag(3) ? open_chaps() : 0) : contract_n(c);
    case T_TRAVEL: case T_MAP: case T_RECAP: n = cp_prog.chap_unlocked + 1; return n > ms_nchap() ? ms_nchap() : n;
    case T_SHOP: return 6;
    case T_PAINT: { const char *const *nm; return sg_paints(&nm); }
    case T_COMMS: return 5;
    case T_QUICK: return 8;
    case T_FILES: return hd()->nfile;
    case T_EVA: return 4;
    case T_MSGS: case T_LOG: {
        int f = stw.term == T_MSGS ? E_MSG : E_LOG;
        if (stw.tab)
            return 3;
        for (int i = 0; i < hd()->nent; i++)
            n += (ent(i)->flags & f) && cond_ok(ent(i)->cond);
        return n;
    }
    }
    return 0;
}

static int nth_ent(int flag, int k)                      /* the k-th entry of that sort that holds now */
{
    for (int i = 0; i < hd()->nent; i++)
        if ((ent(i)->flags & flag) && cond_ok(ent(i)->cond) && !k--)
            return i;
    return -1;
}

static void term_close(void)
{
    stw.term = stw.cur = stw.top = stw.page = stw.confirm = stw.tab = 0;
}

static void term_enter(int t)
{
    stw.term = t;
    stw.cur = stw.top = stw.page = stw.confirm = stw.tab = 0;
    if (t == T_MAP || t == T_TRAVEL)
        stw.cur = cur_chap() >= 0 && cur_chap() < list_n() ? cur_chap() : 0;
}

static void quick_pick(int i)
{
    switch (i) {
    case 0:
        term_close();
        stw.room = R_HANGAR;
        sg_launch();
        break;
    case 1: term_enter(T_CONTRACT); break;
    case 2: term_enter(T_TRAVEL); break;
    case 3: term_close(); cp_open_at(2); break;
    case 4: term_enter(T_MAP); break;
    case 5: term_enter(T_EVA); break;
    case 6: term_enter(T_FILES); break;
    default: term_close();
    }
}

static void term_key(u16 hit, u16 keys)
{
    (void)keys;
    int n = list_n(), t = stw.term;
    if (hit & KEY_B || (t == T_QUICK && hit & KEY_L)) {
        if (t == T_EVA && stw.tab) {
            term_enter(T_MAP);
        } else if ((t == T_MSGS || t == T_LOG || t == T_RECAP || t == T_BRIEF) && stw.page) {
            stw.page = 0;
        } else if (t == T_MSGS) {
            term_enter(T_COMMS);
            stw.cur = 3;
        } else
            term_close();
        return;
    }
    if (t == T_MAP && (hit & KEY_RIGHT)) {
        term_enter(T_EVA);
        stw.tab = 1;               /* Nav's second page returns to its holo map. */
        return;
    }
    if (t == T_EVA && (hit & KEY_LEFT)) {
        term_enter(T_MAP);
        return;
    }
    if (t == T_FILES) {                                  /* the crew files: LEFT RIGHT the file, UP DOWN or A its page */
        if (n && hit & KEY_LEFT)
            stw.cur = stw.cur ? stw.cur - 1 : n - 1, stw.page = 0;
        if (n && hit & KEY_RIGHT)
            stw.cur = stw.cur + 1 < n ? stw.cur + 1 : 0, stw.page = 0;
        if (hit & (KEY_DOWN | KEY_A))
            stw.page = stw.page < 2 ? stw.page + 1 : 0;
        if (hit & KEY_UP)
            stw.page = stw.page ? stw.page - 1 : 2;
        return;
    }
    if (n) {
        if (hit & KEY_UP)
            stw.cur = stw.cur ? stw.cur - 1 : n - 1, stw.confirm = 0;
        if (hit & KEY_DOWN)
            stw.cur = stw.cur + 1 < n ? stw.cur + 1 : 0, stw.confirm = 0;
        stw.top = stw.cur < stw.top ? stw.cur : stw.cur >= stw.top + ROWS ? stw.cur - ROWS + 1 : stw.top;
    }
    if ((t == T_CONTRACT || t == T_LOG) && !stw.page && hit & (KEY_LEFT | KEY_RIGHT))
        stw.tab ^= 1, stw.cur = stw.top = stw.confirm = 0;      /* (this city's contracts / the city board; the log / Kestrel's board) */
    if (t == T_TROPHY) {
        if (hit & KEY_RIGHT) stw.page = stw.page < 2 ? stw.page + 1 : 0;
        if (hit & KEY_LEFT) stw.page = stw.page ? stw.page - 1 : 2;
    }
    if (!(hit & KEY_A))
        return;
    switch (t) {
    case T_QUICK:
        quick_pick(stw.cur);
        break;
    case T_EVA: {
        if (stw.cur == 3) {
            if (!sw_obj(0, 0)) {
                term_close();
            } else if (!stw.confirm) {
                stw.confirm = 1;
                news("A AGAIN TO CANCEL THE WALK");
            } else {
                sw_job_cancel();
                stw.confirm = 0;
                news("WALK CANCELLED. NO CREDITS LOST.");
            }
            break;
        }
        int r = sw_job_take(stw.cur + 1);
        if (r == SWJ_READY) {
            if (sg_launch()) {
                term_close();
                stw.room = R_HANGAR;
            } else {
                sw_job_cancel();
                news("RETURN TO THE HANGAR TO LAUNCH");
            }
        } else {
            news(r == SWJ_CAMPAIGN ? "START THE CAMPAIGN FIRST" :
                 r == SWJ_PACK ? "JET PACK: 900 CR AT THE SHOP" :
                 r == SWJ_BUSY ? "FINISH OR CANCEL YOUR CURRENT JOB" :
                 "RETURN TO THE HANGAR TO LAUNCH");
        }
        break;
    }
    case T_CONTRACT: {
        if (stw.tab) {
            if (n)
                city_pick(stw.cur);
            break;
        }
        int m = contract_at(cur_chap(), stw.cur);
        if (m)
            take_contract(m - 1);
        break;
    }
    case T_TRAVEL: case T_MAP: {
        if (!cp_active()) {
            news("START THE CAMPAIGN FIRST");
            break;
        }
        int r = cp_travel(stw.cur);
        news(r == 1 ? "TRAVELLING..." : r == 2 ? "BOOKED: GO WHEN THIS LEVEL ENDS" : "NOT YET OPEN");
        if (r == 1)
            term_close();
        break;
    }
    case T_SHOP: {
        int p = sg_price(stw.cur);
        if (p > 0 && stw.confirm != stw.cur + 1 && sg_credits() >= p) {
            stw.confirm = stw.cur + 1;                   /* (one A must not spend every credit: it asks first) */
        } else {
            stw.confirm = 0;
            /* (nothing to buy: the answer says what the page says on the line, FITTED, FULL or BEST) */
            news(p <= 0 ? (stw.cur == SGB_PACK ? "THE JET PACK IS ALREADY FITTED" : stw.cur == SGB_MISSILES ? "THE RACK IS FULL" : "ALREADY THE BEST") :
                 sg_credits() < p ? "NOT ENOUGH CREDITS" : sg_buy(stw.cur) ? "FITTED!" : "NOT NOW");
        }
        break;
    }
    case T_PAINT:
        if (sg_paint_unlocked(stw.cur) && sg_buy(SGB_PAINT + stw.cur))
            news("PAINT ON");
        else
            news("NOT UNLOCKED YET");
        break;
    case T_COMMS:
        if (stw.cur == 3)
            term_enter(T_MSGS);
        else if (stw.cur == 4)
            term_close();
        else {
            int line = 2 + stw.cur;  /* closing the terminal clears its selected row */
            term_close();
            cp_open_at(line);
        }
        break;
    case T_MSGS: case T_LOG:
        if (t == T_LOG && stw.tab)
            ace_pick(stw.cur);
        else
            stw.page = !stw.page;
        break;
    case T_RECAP: case T_BRIEF:
        stw.page = !stw.page;
        break;
    }
}

/* ---- the walker ---- */
static int reach_scan(void)                              /* what is in reach now: a U_* kind << 5 | its index + 1 (0 nothing) */
{
    const StRoom *rm = st_room(stw.room);
    const StCrew *c = st_crews(rm);
    const StUse *u = st_uses(rm);
    for (int i = 0; i < rm->ncrew; i++) {
        s32 dx = stw.x - c[i].x, dz = stw.z - c[i].z;
        if (dx * dx + dz * dz < TALKR * TALKR && cond_ok(c[i].cond))
            return U_TALK << 5 | (i + 1);
    }
    for (int i = 0; i < rm->nuse; i++)
        if (u[i].kind == U_TERM && iabs(stw.x - u[i].x) < u[i].r4 * 4 && iabs(stw.z - u[i].z) < u[i].r4 * 4)
            return U_TERM << 5 | (i + 1);
    for (int i = 0; i < rm->nuse; i++) {                 /* (the things to look at come last: whoever stands by one is spoken to first) */
        s32 dx = stw.x - u[i].x, dz = stw.z - u[i].z, r = u[i].r4 * 4;
        if (u[i].kind == U_LOOK && dx * dx + dz * dz < r * r)
            return U_LOOK << 5 | (i + 1);
    }
    return 0;
}

/* What is offered (stw.near: the bar that says what A is for, and the bright label) follows what is in reach, but not at once.
   A pilot who walked through the corner of a thing's reach had its bar up for one picture and gone the next, and between two
   things side by side the bar dropped out for one picture: both are flashes. So a thing is offered once it has been in reach
   for PROMPT_IN ticks, and what is offered stays for PROMPT_OUT ticks after it is out of reach or another thing is nearer (A
   does nothing meanwhile: it only ever does what the bar says, and only while that is in reach). At its fastest the bar now
   comes and goes twice a second. The ticks are counted in stw.idle (the hangar's own count: a room has no use for it).
   -> what is in reach */
static int near_scan(void)
{
    int r = reach_scan();
    if (r == stw.near)
        stw.idle = 0;
    else if (++stw.idle >= (r ? PROMPT_IN : PROMPT_OUT))
        stw.near = r, stw.idle = 0;
    return r;
}

static void door_scan(void)
{
    const StRoom *rm = st_room(stw.room);
    const StUse *u = st_uses(rm);
    if (stw.cd)
        return;
    for (int i = 0; i < rm->nuse; i++)
        if (u[i].kind == U_DOOR && iabs(stw.x - u[i].x) < u[i].r4 * 4 && iabs(stw.z - u[i].z) < u[i].r4 * 4) {
            if (u[i].arg == R_QUARTERS && !cp_unlocked(CP_UNLOCK_QUARTERS)) {
                news("LOCKED. KESTREL HAS THE KEY");     /* (the door waits for the story) */
                stw.cd = DOOR_CD * 4;
                return;
            }
            go_room(u[i].arg, stw.room);
            return;
        }
}

static void walk(u16 keys)
{
    const StRoom *rm = st_room(stw.room);
    int dx = !!(keys & KEY_RIGHT) - !!(keys & KEY_LEFT), dz = !!(keys & KEY_UP) - !!(keys & KEY_DOWN);
    stw.moving = 0;
    if (!(dx | dz))
        return;
    int sp = keys & KEY_R ? RUN : WALK;
    if (dx && dz)
        sp = sp * 181 >> 8;
    int nx = stw.x + dx * sp, nz = stw.z + dz * sp;
    if (dx && free_at(rm, nx, stw.z))                    /* (each way by itself: he slides along what stops him, and stands when nothing gives) */
        stw.x = nx, stw.moving = 1;
    if (dz && free_at(rm, stw.x, nz))
        stw.z = nz, stw.moving = 1;
    u16 want = fatan2(dx, dz);
    stw.yaw += (s16)(want - stw.yaw) >> 1;
    if (stw.moving)
        stw.phase++;
}

static int tick2(u16 hit, u16 keys)
{
    if (stw.cd)
        stw.cd--;
    if (stw.dent) {
        talk_key(hit);
        cam_tick();
        return 1;
    }
    if (stw.term) {
        term_key(hit, keys);
        cam_tick();
        return 1;
    }
    if (hit & KEY_L) {
        term_enter(T_QUICK);
        return 1;
    }
    if (hit & KEY_B && !stw.cd) {                        /* back: out of a room into the hub, out of the hub into the hangar (not at once after a change: no flicker) */
        go_room(stw.room == R_HUB ? R_HANGAR : R_HUB, stw.room);
        return 1;
    }
    walk(keys);
    if (near_scan() != stw.near)
        hit &= ~KEY_A;                                   /* (what the bar offers is out of reach, or it does not offer yet what is in reach) */
    if (hit & KEY_A && stw.near) {
        const StRoom *rm = st_room(stw.room);
        int k = (stw.near & 31) - 1;
        if (stw.near >> 5 == U_TALK)
            start_talk(st_crews(rm)[k].crew);
        else if (stw.near >> 5 == U_LOOK)
            start_look(st_uses(rm)[k].arg);
        else
            term_enter(st_uses(rm)[k].arg);
    }
    door_scan();
    cam_tick();
    return 1;
}

/* a full-screen page that comes and goes at the speed of a mashed button would flash: a page is held for PAN ticks when it opens,
   closes or gives way to another, and the keys that would open, close, choose or turn a page wait (UP DOWN inside it do not). The
   Nav board's two pages are held for TURN: SPACE WALKS is dark from edge to edge and the HOLO MAP shows the room round its box, so
   LEFT RIGHT mashed there would swap two fifths of the screen between light and dark (with TURN, once a second at most). Only the
   keys that turn back (LEFT RIGHT, and B on SPACE WALKS) wait the whole TURN; the others wait PAN as on any other page, since what
   they do there (launch, close, travel) leaves the board and opening it again is held. A turn's hold counts down from PAN + TURN
   to PAN + 1, so it is told apart from a page's. The crew files are a page for each file and each of its pages: every key that
   turns one (UP DOWN too) waits there. A talk or a look is held the same when it begins and when it ends, A and B both (its
   shot and its panel against the room: A mashed at a crew member whose talk is one line swapped them four times a second) */
int st_tick(u16 hit, u16 keys)
{
    if (!st_ok() || stw.room == R_HANGAR || !s2f.docked)
        return 0;
    int was = stw.term, t = stw.pan, said = !!stw.dent;
    if (t) {
        stw.pan = t == PAN + 1 ? 0 : t - 1;
        u16 held = was ? KEY_A | KEY_B | KEY_L | KEY_LEFT | KEY_RIGHT : KEY_A | KEY_B | KEY_L;
        if (was == T_FILES)
            held |= KEY_UP | KEY_DOWN;
        if (t > PAN && t <= TURN)                        /* (a turn, its first PAN ticks gone) */
            held &= was == T_EVA ? ~(KEY_A | KEY_L) : ~(KEY_A | KEY_B | KEY_L);
        hit &= ~held;
    }
    int leaf = stw.cur | stw.page << 8;
    int r = tick2(hit, keys);
    if (stw.term != was)
        stw.pan = (was == T_MAP && stw.term == T_EVA) || (was == T_EVA && stw.term == T_MAP) ? PAN + TURN : PAN;
    else if (was == T_FILES && leaf != (stw.cur | stw.page << 8))
        stw.pan = PAN;
    else if (said != !!stw.dent)
        stw.pan = PAN;
    return r;
}

/* ---- events and the frame ---- */
void st_ev(int ev, int a, int b)
{
    (void)a;
    (void)b;
    if (ev == EV_DOCK || ev == EV_LAUNCH) {              /* (a fresh dock is the hangar; a launch leaves any room) */
        stw.room = R_HANGAR;
        stw.term = stw.dent = stw.idle = 0;
    }
}

static void sprites(int want_hidden)                     /* Payback's sprites (its HUD and map) off for a room's picture: the options page does the same */
{
    /* Payback may re-enable OBJ while updating its own HUD. Reassert our
       ownership even when a cached station page needs no bitmap redraw. */
    if (want_hidden)
        REG_DISPCNT &= ~0x1000, stw.hid = 1;
    else if (!want_hidden && stw.hid)
        REG_DISPCNT |= 0x1000, stw.hid = 0;
}

/* the hangar: the camera's sway settles once nothing has changed on the menu for a second, and then the view can be left as it is */
int st_sway(void) { return stw.sway << 1; }

static int hangar_view(void)
{
    u32 s = sg_menu_sig() ^ (u32)cam.pos.x * 31 ^ (u32)cam.pos.y * 7 ^ (u32)cam.pos.z * 17 ^ (u32)cam.m.f.x ^ (u32)cam.m.f.z * 3;
    if (s != stw.sig)
        stw.sig = s, stw.idle = 0, stw.same = 0;
    else if (stw.idle < 255)
        stw.idle++;
    int target = stw.idle > 45 ? 0 : 128;
    stw.sway = stw.sway < target ? (stw.sway + 3 > target ? target : stw.sway + 3) : stw.sway > target ? (stw.sway < 3 ? 0 : stw.sway - 3) : stw.sway;
    if (stw.sway)
        return 0;
    if (stw.same >= 2)
        return 2;                                        /* (both pages hold it) */
    stw.same++;
    return 0;
}

/* what the room's picture shows beyond st_sig's walker, camera and pages: who of its crew is there now, and the paint on the ship
   that stands in it */
static u32 room_sig(void)
{
    const StRoom *rm = st_room(stw.room);
    const StCrew *c = st_crews(rm);
    u32 h = 0;
    for (int i = 0; i < rm->ncrew; i++)
        h |= (u32)cond_ok(c[i].cond) << i;
    if (st_more(rm)->shscale) {
        sg_paint();
        h ^= (u32)model_hull << 8 ^ (u32)model_body << 16;
        model_hull = M_SHIP, model_body = M_CAR;
    }
    return h * 0x9e3779b1;
}

int st_view(void)
{
    if (blob_ok != 1 && !st_ok())      /* (st_ok's answer once known, read here: every picture, in every mode, and on the
                                           PS1 st_ok runs interpreted outside the station's rooms) */
        return 0;
    if (!s2f.docked) {
        if (stw.room != R_HANGAR || stw.dent || stw.term)
            go_room(R_HANGAR, R_HANGAR);
        /* (the tractor beam and the launch show the Arwing large in the middle, where Payback's map lies: its sprites wait
           then too, as in the hangar those lead to and from. They are back for its pause menu, and from the tick it read
           START in: it switches them on itself there, and off again till the menu is up would be a blink) */
        sprites(s2f.mode == FLY && (s2f.sgstate == SG_DOCKING || s2f.sgstate == SG_LAUNCH) && !s2f.menu && !PB_BTN[B_START]);
        stw.sway = 128;
        return 0;
    }
    if (stw.room == R_HANGAR) {
        sprites(!s2f.menu);                              /* (docked, Payback's own HUD is clutter over the hangar and its menu: its sprites only for its pause menu) */
        if (s2f.paused)
            return 0;
        if (stw.cd)
            stw.cd--;
        return hangar_view();
    }
    sprites(!s2f.paused);
    if (s2f.paused) {
        stw.same = 0;                                    /* (the room's words are off while paused: all of it again after) */
        return 1;
    }
    u32 sg = st_sig() ^ room_sig();
    if (sg != stw.sig || PB_LEVEL_END)                   /* (a level's end: Payback's two lines take turns there, each on a new picture) */
        stw.sig = sg, stw.same = 0;
    if (stw.same >= 2)
        return 2;
    stw.same++;
    return 1;
}

void st_draw(void)
{
    st_draw_room();
}

u32 st_sig(void)
{
    u32 h = stw.room ^ stw.node << 4 ^ stw.term << 8 ^ stw.cur << 13 ^ stw.top << 17 ^ stw.page << 21 ^ stw.confirm << 24;
    h = h * 0x01000193 ^ stw.near;                       /* (all eight bits: shifted up with the rest, a talk and a console of one number were one) */
    h = h * 0x01000193 ^ (u16)stw.x ^ (u32)(u16)stw.z << 16;
    h = h * 0x01000193 ^ (u16)stw.bx ^ (u32)(u16)stw.by << 16;
    h = h * 0x01000193 ^ (u16)stw.bz ^ (u32)(u16)stw.bty << 16;
    h = h * 0x01000193 ^ (u16)stw.btz ^ (u32)(stw.moving ? 1 + (stw.phase >> 3 & 1) : 0) << 16 ^ (u32)(stw.yaw >> 11) << 20;
    /* Keep the station news bit separate from the campaign's bit 30 when both expire. */
    h = h * 0x01000193 ^ stw.dnode ^ (u32)stw.dent << 16 ^ (u32)news_up() << 29 ^ (u32)stw.tab << 31;
    h = h * 0x01000193 ^ (u32)sg_credits() ^ cp_sig() << 3 ^ ((u32)stw.msg & 0xffff);
    if (stw.term == T_EVA || stw.term == T_SHOP)
        h = h * 0x01000193 ^ (u32)sw_obj(0, 0) ^ (u32)sw_pack << 4 ^ (u32)cp_prog.spare[CP_SPARE_EVA] << 8;
    return h;
}

/* ---- the screens ---- */
static void panel(int x, int y, int w, int h)
{
    d_fill(x, y, w, h, PANEL);
    d_hline(x, x + w - 1, y, DIM);
    d_hline(x, x + w - 1, y + h - 1, DIM);
    d_vline(x, y, y + h - 1, DIM);
    d_vline(x + w - 1, y, y + h - 1, DIM);
}

static void line(int x, int y, int sel, const char *s)
{
    if (sel)
        d_text(x - 8, y, ">", HI);
    d_text(x, y, s, sel ? HI : INK);
}

static void help(const char *s)                          /* a screen's keys, under its panel on a strip of the panel's colour (the floor there is light in some rooms) */
{
    int w = 0;
    while (s[w])
        w++;
    d_fill(8, 126, w * TEXT_W + 8, 11, PANEL);
    d_text(12, 128, s, HELP);
}

static char *num(char *p, int v) { return d_num(p, v); }

static const char *const shop_name[6] = {"LASERS", "SHIELD", "ENGINE", "MISSILES", "MISSILE RACK", "JET PACK"};
static const char *const quick_name[8] = {"LAUNCH", "CONTRACTS", "TRAVEL", "SAVE...", "MAP", "SPACE WALKS", "CREW FILES", "BACK"};
static const char *const comms_name[5] = {"SAVE...", "SHOW CODE", "ENTER CODE", "MESSAGES", "BACK"};
const char *const st_crew_name[9] = {"", "ROOK", "PIP", "NOVA", "DUSTY", "QUILL", "JUNO", "KESTREL", "SABLE"};
#define crew_name st_crew_name

static void screen_list(const char *title, int n)
{
    panel(8, 14, 224, 112);
    d_text(14, 18, title, TITLE);
    d_hline(9, 230, 28, DIM);
    char b[16], *p = d_cat(b, "CR ");
    p = num(p, sg_credits());
    d_text(228 - TEXT_W * (int)(p - b), 18, b, HELP);
    (void)n;
}

static void act_dots(int c, int x, int y)                /* a chapter's acts as boxes: done, or not */
{
    const Chapter *ch = ms_chap(c);
    int n = ch->nact > 8 ? 8 : ch->nact;
    for (int i = 0; i < n; i++)                          /* (d_rect: d_fill works in words of four pixels, and boxes of five six apart ran into one bar) */
        d_rect(x + i * 6, y, 5, 5, cp_prog.acts[c] >> i & 1 ? GOOD : DIM);
}

/* one row of a chapter's brief into l -> the rest. As it is written while every row of it fits the box (flow 0); else its
   words anew, as many as fit a row */
#define BRIEF_W 36
static const char *brief_row(const char *s, char *l, int flow)
{
    int w = 0, cut = -1;
    if (!flow) {
        while (*s && *s != '\n' && w < BRIEF_W)
            l[w++] = *s++;
        l[w] = 0;
        return *s == '\n' ? s + 1 : s;
    }
    const char *next = s;
    for (;; w++) {
        char ch = s[w] == '\n' ? ' ' : s[w];
        if (!ch || ch == ' ') {                          /* (a whole word more fits) */
            cut = w, next = s + w + (ch != 0);
            if (!ch)
                break;
        }
        if (w == BRIEF_W)
            break;
        l[w] = ch;
    }
    if (cut < 0)                                         /* (one word longer than a row: cut) */
        cut = w, next = s + w;
    l[cut] = 0;
    return next;
}

static int popc(u32 v)
{
    int n = 0;
    for (; v; v &= v - 1)
        n++;
    return n;
}

static void screen_map(int c)                            /* the holo table: the city's 128 x 128 cells on 64 x 64, where the station hangs and the acts */
{
    const int x = 160, y = 34;
    const Chapter *ch = ms_chap(c);
    d_fill(x, y, 64, 64, COLOR(M_ROAD, 1, 0));
    d_hline(x - 1, x + 64, y - 1, DIM);                  /* (its frame as four lines: d_fill's words of four pixels made it four wide on the left and none on the right) */
    d_hline(x - 1, x + 64, y + 64, DIM);
    d_vline(x - 1, y - 1, y + 64, DIM);
    d_vline(x + 64, y - 1, y + 64, DIM);
    int ok = 0, kk[4] = {0, 0, 0, 0};
    for (int m = ch->mis0; m < ch->mis0 + ch->nmis; m++) {
        const MisDef *d = ms_def(m);
        if (!d || d->start == NOPLACE || !ms_place(d->start))
            continue;
        const MsPlace *p = ms_place(d->start);
        int px = p->x8 >> 4, py = 63 - (p->y8 >> 4), done = 0;
        if (d->kind == MK_ACT)
            done = d->act >= 1 && d->act <= 8 && (cp_prog.acts[c] >> (d->act - 1) & 1);
        else if (d->kind == MK_CHAL)
            done = kk[MK_CHAL] < 16 && (cp_prog.chal[c] >> kk[MK_CHAL] & 1);
        else if (d->kind == MK_MEDAL)
            done = kk[MK_MEDAL] < 8 && (cp_prog.medals[c] >> kk[MK_MEDAL] & 1);
        kk[d->kind & 3]++;
        if (px < 0 || px > 62 || py < 0 || py > 62)
            continue;
        int big = d->kind == MK_ACT;
        d_rect(x + px, y + py, big ? 3 : 2, big ? 3 : 2, done ? GOOD : d->kind == MK_ACT ? HI : d->kind == MK_MEDAL ? TITLE : INK);
        ok++;
    }
    int hx = ch->hx2 >> 2, hy = 63 - (ch->hy2 >> 2);     /* the station: a cross over the cell */
    d_hline(x + hx - 3, x + hx + 3, y + hy, INK);
    d_vline(x + hx, y + hy - 3, y + hy + 3, INK);
    (void)ok;
}

static void screen(void)
{
    char b[40], *p;
    int c = cur_chap(), n = list_n();
    if (stw.term == T_EVA || stw.term == T_SHOP) {
        d_fill(0, 0, 240, 160, PANEL);
        d_text(8, 6, st_text(st_room(stw.room)->title), TITLE);
    }
    switch (stw.term) {
    case T_QUICK:
        panel(8, 20, 112, 100);
        d_text(14, 24, "FOX STATION", TITLE);
        for (int i = 0; i < 8; i++)
            line(22, 38 + i * 10, i == stw.cur, quick_name[i]);
        help("A: PICK   B: BACK");
        break;
    case T_FILES:
        st_files();
        break;
    case T_BRIEF:
    case T_RECAP: {
        int k = stw.term == T_RECAP ? stw.cur : c;
        screen_list(stw.term == T_RECAP ? "STORY SO FAR" : "BRIEFING", n);
        if (stw.term == T_RECAP && !stw.page) {
            for (int i = stw.top; i < n && i < stw.top + ROWS; i++) {
                p = num(b, i + 1);
                p = d_cat(p, " ");
                d_cat(p, ms_text(ms_chap(i)->title));
                line(24, 34 + (i - stw.top) * 10, i == stw.cur, b);
            }
            help("A: READ   B: BACK");
            break;
        }
        if (k < 0 || k >= ms_nchap()) {
            d_text(14, 40, "NO CAMPAIGN DATA IN THIS ROM", INK);
            help("B: BACK");
            break;
        }
        const Chapter *ch = ms_chap(k);
        d_text(14, 32, ms_text(ch->title), HI);
        const char *t = ms_text(ch->brief);
        int row = 0, rows = 0, flow = 0;
        char l[40];
        for (const char *s = t, *a = t;; s++)            /* (written for the flight card, two rows of up to 38 letters: this box holds 36) */
            if (!*s || *s == '\n') {
                if (s - a > BRIEF_W)
                    flow = 1;
                if (!*s)
                    break;
                a = s + 1;
            }
        for (const char *s = t; *s && rows < 3; rows++)
            s = brief_row(s, l, flow);
        for (const char *s = t; *s && row < 3; row++) {  /* (two rows as ever; three stand closer, over the acts) */
            s = brief_row(s, l, flow);
            d_text(14, (rows > 2 ? 42 : 44) + row * (rows > 2 ? 8 : 9), l, INK);
        }
        int dy = rows > 2 ? 2 : 0;                        /* (under a third row the acts stand two lower: it sat on their heading) */
        d_text(14, 66 + dy, "ACTS", HELP);
        act_dots(k, 50, 67 + dy);
        int shown = 0;
        for (int m = ch->mis0; m < ch->mis0 + ch->nmis && shown < 5; m++) {
            const MisDef *d = ms_def(m);
            if (!d || d->kind != MK_ACT)
                continue;
            int done = d->act >= 1 && d->act <= 8 && (cp_prog.acts[k] >> (d->act - 1) & 1);
            p = num(b, d->act);
            p = d_cat(p, " ");
            d_cat(p, ms_text(d->title));
            d_text(14, 78 + dy + shown * 9, b, done ? GOOD : INK);
            if (done)
                d_text(190, 78 + dy + shown * 9, "DONE", GOOD);
            shown++;
        }
        help(stw.term == T_RECAP ? "B: BACK" : "B: BACK  TALK TO ROOK FOR MORE");
        break;
    }
    case T_CONTRACT:
        screen_list(stw.tab ? "CITY BOARD" : "CONTRACTS", n);
        if (stw.tab) {
            if (!cp_flag(3))
                d_text(14, 40, "ROOK OPENS IT AFTER LOS FRANCOS", INK);
            for (int i = stw.top; i < n && i < stw.top + ROWS; i++) {
                int y = 34 + (i - stw.top) * 10, m = rot_contract(i), cl = claimable(i);
                p = num(b, i + 1);
                p = d_cat(p, " ");
                d_cat(p, ms_text(ms_chap(i)->title));
                b[19] = 0;
                line(24, y, i == stw.cur, b);
                if (cl)
                    p = d_cat(b, "CLAIM +"), num(p, bonus_of(i));
                else if (bonus_got(i))
                    d_cat(b, "BONUS DONE");
                else
                    p = num(b, m ? ms_def(m - 1)->pay : 0), d_cat(p, " CR");
                d_text(158, y, b, cl ? HI : bonus_got(i) ? HELP : GOOD);
            }
            /* Do not promise an A action when the campaign is stopped or
               Rook has not yet opened the city board. */
            help(st_city_board_prompt(cp_active(), n, n && claimable(stw.cur), stw.cur != c));
            break;
        }
        if (!n)
            d_text(14, 40, "NO CONTRACTS ON THIS MAP", INK);
        for (int i = stw.top; i < n && i < stw.top + ROWS; i++) {
            const MisDef *d = ms_def(contract_at(c, i) - 1);
            p = d_cat(b, ms_text(d->title));
            line(24, 34 + (i - stw.top) * 10, i == stw.cur, b);
            p = num(b, d->pay);
            d_cat(p, " CR");
            d_text(180, 34 + (i - stw.top) * 10, b, GOOD);
        }
        if (c >= 0) {
            p = d_cat(b, "DONE ");
            p = num(p, cp_prog.contracts[c]);
            d_text(150, 18, b, HELP);
        }
        if (!cp_active() && n)
            d_text(14, 114, "START THE CAMPAIGN TO TAKE A JOB", HELP);
        help(st_contract_prompt(cp_active(), n));
        break;
    case T_TRAVEL:
    case T_MAP:
        screen_list(stw.term == T_MAP ? "HOLO MAP" : "TRAVEL", n);
        if (!n) {
            d_text(14, 40, "NO CAMPAIGN DATA IN THIS ROM", INK);
            help(st_travel_prompt(cp_active(), n, stw.term == T_MAP));
            break;
        }
        for (int i = stw.top; i < n && i < stw.top + ROWS; i++) {
            p = num(b, i + 1);
            p = d_cat(p, " ");
            d_cat(p, ms_text(ms_chap(i)->title));
            if (stw.term == T_MAP && p - b > 21)
                b[21] = 0;                               /* (the map takes the right half) */
            line(24, 34 + (i - stw.top) * 10, i == stw.cur, b);
            if (stw.term == T_TRAVEL)
                act_dots(i, 170, 36 + (i - stw.top) * 10);
        }
        if (stw.term == T_MAP) {
            screen_map(stw.cur);
            p = d_cat(b, "ACTS ");
            p = num(p, popc(cp_prog.acts[stw.cur]));
            p = d_cat(p, " MEDALS ");
            num(p, popc(cp_prog.medals[stw.cur]));
            d_text(130, 102, b, HELP);
        }
        if (!cp_active())
            d_text(14, 114, "START THE CAMPAIGN TO TRAVEL", HELP);
        help(st_travel_prompt(cp_active(), n, stw.term == T_MAP));
        break;
    case T_EVA: {
        static const char *const name[3] = {"BEACON PATROL", "MOON SURVEY", "ORBITAL RELAY"};
        static const char *const brief[3] = {"REACH BEACON A ON FOOT.", "LAND BY THE MOON SURVEY POST.", "REACH B, THEN C. BOARD YOUR SHIP."};
        screen_list("SPACE WALKS", n);
        int current = sw_obj(0, 0);
        for (int i = 0; i < 3; i++) {
            line(24, 36 + i * 14, stw.cur == i, name[i]);
            if (sw_job_done(i + 1))
                d_text(112, 36 + i * 14, "*", GOOD);
            if (current == i + 1) {
                d_text(168, 36 + i * 14, "ACTIVE", HI);
            } else {
                p = num(b, sw_job_pay(i + 1));
                d_cat(p, " CR");
                d_text(168, 36 + i * 14, b, HELP);
            }
        }
        line(24, 78, stw.cur == 3, current ? (stw.confirm ? "A AGAIN: CANCEL WALK" : "CANCEL WALK") : "BACK");
        const char *detail = stw.cur >= 3 ?
                                 (current ? "CANCEL KEEPS YOUR EARNED REWARDS." : "NO ACTIVE WALK TO CANCEL.") :
                             !cp_active() ? "START THE CAMPAIGN TO TAKE A WALK." :
                             !sw_pack ? "JET PACK REQUIRED: SHOP, 900 CR." : brief[stw.cur];
        d_text(14, 98, detail, INK);
        d_text(14, 110, stw.cur < 3 ? "FLY THERE. HOLD SELECT TO BAIL OUT." : "* = CLEARED. REPLAYS STILL PAY.", HELP);
        /* The TAKE action requires an active campaign and fitted jet pack.
           Closing/cancelling on the last row remains available either way. */
        help(st_eva_board_prompt(cp_active(), sw_pack, stw.cur, current));
        break;
    }
    case T_SHOP:
        screen_list("UPGRADES", n);
        for (int i = 0; i < 6; i++) {
            int pr = sg_price(i);
            line(24, 36 + i * 11, i == stw.cur, shop_name[i]);
            if (pr > 0) {
                p = num(b, pr);
                d_cat(p, " CR");
                d_text(150, 36 + i * 11, stw.confirm == i + 1 ? "A AGAIN" : b, stw.confirm == i + 1 ? HI : sg_credits() >= pr ? GOOD : DIM);
            } else
                d_text(150, 36 + i * 11, i == 3 ? "FULL" : i == SGB_PACK ? "FITTED" : "BEST", HELP);
        }
        help("A: BUY   B: BACK");
        break;
    case T_PAINT: {
        const char *const *nm;
        int np = sg_paints(&nm);
        screen_list("PAINT RACK", n);
        for (int i = stw.top; i < np && i < stw.top + ROWS; i++) {
            line(24, 34 + (i - stw.top) * 10, i == stw.cur, nm[i]);
            if (!sg_paint_unlocked(i))
                d_text(170, 34 + (i - stw.top) * 10, "LOCKED", DIM);
        }
        help("A: PAINT IT ON   B: BACK");
        break;
    }
    case T_TROPHY: {
        static const char *const pg[3] = {"MEDALS", "BEST TIMES", "CITY TROPHIES"};
        screen_list(pg[stw.page], 0);
        d_text(150, 18, "< >", HELP);
        if (stw.page == 0) {
            int tot = 0;
            for (int i = 0; i < ms_nchap() && i < 11; i++) {
                int x = 14 + (i >= 6) * 110, y = 34 + (i % 6) * 10;
                tot += popc(cp_prog.medals[i]);
                p = num(b, i + 1);
                d_text(x, y, b, i <= cp_prog.chap_unlocked ? INK : DIM);
                for (int k = 0; k < CITY_MEDALS; k++)            /* (d_rect: d_fill's words of four pixels made one bar of them) */
                    d_rect(x + 24 + k * 8, y + 1, 6, 6, cp_prog.medals[i] >> k & 1 ? HI : DIM);
            }
            SgProgress sp;
            sg_get_progress(&sp);
            p = d_cat(b, "CITY MEDALS ");
            p = num(p, tot);
            p = d_cat(p, "   FOX MEDALS ");
            p = num(p, popc(sp.medals));
            d_cat(p, "/12");
            d_text(14, 100, b, TITLE);
        } else if (stw.page == 1) {
            for (int i = 0; i < ms_nchap() && i < 11; i++) {
                int t = cp_prog.best[i * 5], x = 14 + (i >= 6) * 110, y = 34 + (i % 6) * 10;
                p = num(b, i + 1);
                p = d_cat(p, " ");
                d_cat(p, ms_text(ms_chap(i)->title));
                b[9] = 0;
                d_text(x, y, b, t ? INK : DIM);
                if (t)
                    d_time(b, t / 10), d_text(x + 60, y, b, GOOD);
                else
                    d_text(x + 60, y, "--:--", DIM);
            }
        } else {
            d_text(14, 34, "THE CITY KEEPS ITS OWN SCORE.", INK);
            for (int i = 0; i < 6; i++) {
                p = d_cat(b, "TROPHY ");
                p = num(p, i + 1);
                p = d_cat(p, ": ");
                num(p, PB_TROPHIES[i]);
                d_text(14, 48 + i * 10, b, INK);
            }
        }
        help("LEFT RIGHT: PAGE   B: BACK");
        break;
    }
    case T_COMMS:
        screen_list("COMMS", n);
        for (int i = 0; i < 5; i++)
            line(24, 36 + i * 11, i == stw.cur, comms_name[i]);
        d_text(14, 96, cp_active() ? "SAVING KEEPS THE CAMPAIGN SAFE" : "START THE CAMPAIGN TO SAVE", HELP);
        help("A: PICK   B: BACK");
        break;
    case T_MSGS:
    case T_LOG: {
        int f = stw.term == T_MSGS ? E_MSG : E_LOG;
        screen_list(stw.term == T_MSGS ? "MESSAGES" : stw.tab ? "KESTREL'S BOARD" : "KESTREL'S LOG", n);
        if (stw.tab) {
            for (int i = 0; i < 3; i++) {
                int y = 34 + i * 22, m = chal_at(ace_tab[i][0], ace_tab[i][1]), dn = cp_prog.story[2] >> i & 1, ad = cp_prog.story[2] >> (3 + i) & 1;
                p = d_cat(b, m ? ms_text(ms_def(m - 1)->title) : "-");
                line(24, y, i == stw.cur, b);
                d_text(24, y + 10, ms_text(ms_chap(ace_tab[i][0])->title), DIM);
                d_text(150, y, !ace_open(i) ? "LOCKED" : ad ? "ACE DONE" : dn && !cp_ace() ? "DONE" : dn ? "ACE +300" : "+150 CR", !ace_open(i) ? DIM : ad || dn ? GOOD : HI);
            }
            d_text(14, 104, cp_ace() ? "ACE MODE: ON. BONUS FOR ACE FLIGHTS" : "ACE MODE: OFF (WIN THE FINALE)", cp_ace() ? GOOD : HELP);
            help("A: GO   < >: LOG   B: BACK");
            break;
        }
        if (stw.page) {
            int i = nth_ent(f, stw.cur);
            if (i >= 0) {
                d_text(14, 34, crew_name[ent(i)->crew], HI);
                const char *t = st_text(node(ent(i)->node)->text);
                int row = 0;
                char l[40];
                for (const char *s = t; *s && row < 4; row++) {
                    int w = 0;
                    while (*s && *s != '\n' && w < 38)
                        l[w++] = *s++;
                    l[w] = 0;
                    if (*s == '\n')
                        s++;
                    d_text(14, 48 + row * 10, l, INK);
                }
            }
            help("B: BACK");
            break;
        }
        if (!n)
            d_text(14, 40, "NOTHING YET", INK);
        for (int i = stw.top; i < n && i < stw.top + ROWS; i++) {
            int e = nth_ent(f, i);
            p = d_cat(b, crew_name[ent(e)->crew]);
            p = d_cat(p, ": ");
            const char *t = st_text(node(ent(e)->node)->text);
            char *word = p;                              /* (its first row, up to the last whole word the list's row holds: 34 letters from x = 24) */
            for (int k = 0; t[k] && t[k] != '\n'; k++) {
                if (p - b >= 34) {
                    if (t[k] != ' ')
                        p = word;
                    break;
                }
                if (t[k] == ' ')
                    word = p;
                *p++ = t[k];
            }
            *p = 0;
            line(24, 34 + (i - stw.top) * 10, i == stw.cur, b);
        }
        if (stw.term == T_LOG)
            d_text(14, 108, cp_ace() ? "ACE MODE: ON" : "ACE MODE: OFF (WIN THE FINALE)", cp_ace() ? GOOD : HELP);
        help("A: READ   B: BACK");
        break;
    }
    }
}

/* the dialogue, over the lower picture: the speaker's name and three rows of 29 letters beside his portrait (stationdraw.c's
   st_draw_labels has drawn that, in the panel's left end, which is left as it is here), or the name of a thing looked at and three
   rows of 36; then on a row of its own, where no text reaches, what A does. While a note of the campaign's has the bottom row
   the panel stands over it */
static void talk_panel(void)
{
    const StNode *nd = node(stw.dnode);
    const int y = ST_TALK_Y(cp_note_visible()), x = stw.dcrew ? 60 : 12, wmax = stw.dcrew ? 29 : 36;
    const char *name = crew_name[stw.dcrew < 9 ? stw.dcrew : 0];
    if (!stw.dcrew && stw.near >> 5 == U_LOOK)
        name = st_text(st_uses(st_room(stw.room))[(stw.near & 31) - 1].label);
    d_fill(stw.dcrew ? 56 : 0, y, stw.dcrew ? 184 : 240, 56, PANEL);
    d_hline(2, 237, y, DIM);
    d_hline(2, 237, y + 55, DIM);
    d_vline(2, y, y + 55, DIM);
    d_vline(237, y, y + 55, DIM);
    d_text(x, y + 4, name, HI);
    const char *t = st_text(nd->text);
    char l[40];
    for (int row = 0; *t && row < 3; row++) {
        int w = 0;
        while (*t && *t != '\n' && w < wmax)
            l[w++] = *t++;
        l[w] = 0;
        if (*t == '\n')
            t++;
        d_text(x, y + 14 + row * 10, l, INK);
    }
    d_text(222, y + 42, nd->next ? ">>" : "OK", HELP);
}

void st_hud(void)
{
    /* The campaign overlay is drawn after this hook. Keep the 3D room as
       its backdrop, but suppress the room's own labels and interaction
       prompts while the modal menu owns input. Otherwise a crew label can
       be cut in half by the panel. st_sig already includes cp_sig, so both
       buffered pictures are redrawn when the menu closes. */
    if (s2f.paused || cp_quick_open())
        return;
    const int campaign_note = cp_note_visible();
    const StRoom *rm = st_room(stw.room);
    st_draw_labels();
    const char *title = st_text(rm->title);
    int tn = 0;
    while (title[tn])
        tn++;
    d_fill(4, 4, (TEXT_W * tn + 11) & ~3, 11, PANEL);   /* (on a tab, as the credits are: the orange name could not be read on the
                                                          trophy hall's tan or the quarters' grey, and the deck's stars ran into it) */
    d_text(8, 6, title, TITLE);
    if (!stw.term && !stw.dent) {
        char b[24], *p = d_cat(b, "CR ");
        p = num(p, sg_credits());
        int w = TEXT_W * (int)(p - b), x0 = (228 - w) & ~3;  /* (on a tab of the panels' colour: grey letters could not be read on a grey or a tan wall) */
        d_fill(x0, 4, 236 - x0, 11, PANEL);
        d_text(232 - w, 6, b, HELP);
        if (stw.near) {
            int k = (stw.near & 31) - 1;
            char t[32];
            if (stw.near >> 5 == U_TALK)
                d_cat(d_cat(t, "A: TALK TO "), crew_name[st_crews(rm)[k].crew]);
            else
                d_cat(d_cat(t, stw.near >> 5 == U_LOOK ? "A: LOOK AT " : "A: "), st_text(st_uses(rm)[k].label));
            d_fill(4, 126, TEXT_W * 32 + 4, 11, PANEL);
            d_text(8, 128, t, HI);
        } else if (!campaign_note) {
            d_text(8, 142, "L: MENU   B: BACK   R: RUN", HELP);
        }
    }
    if (stw.dent)
        talk_panel();
    else if (stw.term)
        screen();
    if (!campaign_note && news_up()) {
        int w = 0;
        while (stw.msg[w])
            w++;
        d_fill(4, 142, w * TEXT_W + 8, 12, PANEL);
        d_text(8, 144, stw.msg, INK);
    }
}

/* ---- the debug mailbox (stage2.h 32..47): 32 enter, 33 look (0 room 1 x 2 z 3 node 4 term | cur << 8 | page << 16 5 dialogue entry
   6 near 7 same 8 sprites hidden 9 the picture's hash 10 dialogue node 11 camera x 12 y 13 z 14 heard 0..31 15 heard 32..63 16 chat
   17 the keep's size of the state 18 cd | dwell << 8 19 sway | idle << 8 20 tab 21 story bytes 22 heard 64..95 23 heard 96..127
   24 the room's crew who are there now (bit i: its i-th record) 25 who is speaking 26 the camera's aim (height | depth << 16)
   27 pan 28 the walker's yaw 29 the chapter the station hangs over 30 people drawn whole: the conversation shot), 34 go to room arg (from the hub; the hub from the hangar), 35 x := arg, 36 z := arg,
   37 talk to crew arg, 38 clear what is heard, 39 open terminal arg & 255 (the crew files: at file arg >> 8 & 15, page arg >> 12),
   40 blob numbers (arg 0: nent | nroom << 16, 1 nnode, 2 ntext, 3 look0, 4 nfile, 5 nfig, 6 size), 41 an entry's id and node
   (arg = index), 42 the entry the crew member arg would say now, 43 the cond arg as the campaign holds it, 44 set flag arg,
   45 chapters open (arg & 15: all their acts done; arg & 16: none of them; arg & 32: and the campaign's own chapter is the last of
   them, which a running campaign's station then hangs over), 46 a challenge done, 47 contracts ---- */
int st_dbg(int cmd, int arg)
{
    switch (cmd) {
    case 32:
        return st_enter() ? stw.room : -1;
    case 33:
        switch (arg) {
        case 0: return stw.room;
        case 1: return stw.x;
        case 2: return stw.z;
        case 3: return stw.node;
        case 4: return stw.term | stw.cur << 8 | stw.page << 16;
        case 5: return stw.dent;
        case 6: return stw.near;
        case 7: return stw.same;
        case 8: return stw.hid;
        case 9: return (int)stw.sig;
        case 10: return stw.dnode;
        case 11: return stw.bx;
        case 12: return stw.by;
        case 13: return stw.bz;
        case 14: return cp_prog.spare[1] | cp_prog.spare[2] << 8 | cp_prog.spare[3] << 16 | cp_prog.spare[4] << 24;
        case 15: return cp_prog.spare[5] | cp_prog.spare[6] << 8 | cp_prog.spare[7] << 16 | cp_prog.spare[8] << 24;
        case 16: return stw.chat;
        case 17: return sizeof(StState);
        case 18: return stw.cd | stw.dwell << 8;
        case 19: return stw.sway | stw.idle << 8;
        case 20: return stw.tab;
        case 21: return cp_prog.story[2] | cp_prog.story[3] << 8 | cp_prog.story[4] << 16;
        case 22: return cp_prog.spare[10] | cp_prog.spare[11] << 8 | cp_prog.spare[12] << 16 | cp_prog.spare[13] << 24;
        case 23: return cp_prog.spare[14] | cp_prog.spare[15] << 8 | cp_prog.spare[16] << 16 | cp_prog.spare[17] << 24;
        case 24: {
            const StRoom *rm = st_room(stw.room);
            int m = 0;
            for (int i = 0; stw.room != R_HANGAR && i < rm->ncrew; i++)
                m |= cond_ok(st_crews(rm)[i].cond) << i;
            return m;
        }
        case 25: return stw.dcrew;
        case 26: return (u16)stw.bty | (u32)(u16)stw.btz << 16;
        case 27: return stw.pan;
        case 28: return stw.yaw;
        case 29: return cur_chap();
        case 30: return st_shot();
        }
        return -1;
    case 34:
        if (!st_ok() || arg < 0 || arg >= R_N)
            return -1;
        go_room(arg, arg == R_HUB ? R_HANGAR : R_HUB);   /* (into the hub as out of the hangar: the hub has no door to itself) */
        return stw.room;
    case 35: stw.x = arg; return stw.x;
    case 36: stw.z = arg; return stw.z;
    case 37: start_talk(arg); return stw.dent;
    case 38:
        for (int i = 1; i < 18; i++)
            if (i != CP_SPARE_EVA)
                cp_prog.spare[i] = 0;
        stw.chat = 0;
        return 0;
    case 39:
        term_enter(arg & 255);
        if (stw.term == T_FILES)
            stw.cur = (arg >> 8 & 15) < list_n() ? arg >> 8 & 15 : 0, stw.page = (arg >> 12 & 15) % 3;
        return stw.term;
    case 40:
        if (!st_ok())
            return -1;
        return arg == 1 ? hd()->nnode : arg == 2 ? hd()->ntext : arg == 3 ? hd()->look0 : arg == 4 ? hd()->nfile : arg == 5 ? hd()->nfig :
               arg == 6 ? (int)hd()->size : hd()->nent | hd()->nroom << 16;
    case 41: return arg >= 0 && arg < hd()->nent ? ent(arg)->id | ent(arg)->node << 16 : -1;
    case 42: return pick_entry(arg);
    case 43: return cond_ok(arg);
    case 44: cp_set(arg, 1); return cp_flag(arg);
    case 45: {
        int n = (arg & 15) < CP_CHAPS ? arg & 15 : CP_CHAPS - 1;
        cp_prog.chap_unlocked = n;
        for (int k = 0; k <= n; k++)
            cp_prog.acts[k] = arg & 16 ? 0 : 0xff;
        if (arg & 32)
            cp_prog.chap_cur = n;
        return cp_prog.chap_unlocked;
    }
    case 46: st_chal_done(arg & 255, arg >> 8); return cp_prog.story[2];
    case 47: cp_prog.contracts[arg & 15] = arg >> 8; return cp_prog.contracts[arg & 15];
    }
    return -1;
}
