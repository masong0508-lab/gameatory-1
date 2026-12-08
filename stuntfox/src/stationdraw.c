/* Fox Station's rooms on the screen (stage 2, S; station.h): a two-colour clear, the sky in the room's windows, then the room's
   parts as models seen from inside (no yaw in any camera: the D-pad means the same on every screen), the crew who are there, the
   pilot and his ship, and in 2D the names over the doors and the places. Flat shades only, no Payback tiles, no fog (merge.c sets
   that up before st_draw). A room and every person have their own colours: a 256-byte map (the blob's) stands in for the city's
   while their polygons are handed to the renderer, which maps a polygon's colour as it takes it. The 2D over it is station.c's
   st_hud. */
#include "stage2.h"
#include "station.h"
#include "station_camera.h"
#include "render.h"
#include "palette.h"
#include "draw2d.h"
#include "campaign.h"
#include "spacegame.h"

#define PSCALE 384                 /* people are drawn 1.5 times their city size: the rooms are wide and the screen is small */
#define NEARC 500                  /* a crew member turns to the pilot when he comes this near */
#define TURNC 160                  /* ... and faces him this much nearer (about where he can be spoken to) */

static void parts_draw(const StPart *pt, int n, const Place *pl)
{
    for (int i = 0; i < n; i++, pt++) {
        Model md;
        md.v = (const MVert *)(st_blob + pt->off_v);
        md.f = (const MFace *)(st_blob + pt->off_f);
        md.nv = pt->nv;
        md.nf = pt->nf;
        md.radius = 0;
        md.normal = (N3 *)(st_blob + pt->off_n);
        model_draw(&md, pl);
    }
}

/* somebody aboard (a crew number, or C_FOX), in one of his poses, in his own colours: whole, or (room) in the lighter version
   the room's cameras see */
static void figure(int who, int pose, int x, int z, int yaw, int room)
{
    const StHead *h = st_head();
    const StFig *f = (const StFig *)(st_blob + h->off_fig) + who;
    if (who >= h->nfig || !f->npose)
        return;
    const StPart *pt = (const StPart *)(st_blob + f->off_parts);
    const u8 *np = room ? f->nroom : f->nparts;
    if (pose >= f->npose)
        pose = 0;
    for (int i = 0; room && i < f->npose; i++)           /* (the room versions' parts follow all the whole poses') */
        pt += f->nparts[i];
    for (int i = 0; i < pose; i++)
        pt += np[i];
    M3 m;
    Place pl;
    myaw(&m, yaw);
    r_pmap = st_blob + f->off_pmap;
    if (model_place(&pl, v3(x, 0, z), &m, f->scale * PSCALE >> 8, 0, f->radius))
        parts_draw(pt, np[pose], &pl);
}

/* Reuse the station's ROM-only lightweight poses at the original city
   actor scale. Leave the caller's palette and material overrides intact. */
int st_city_fox(V3 p, const M3 *m, int size, int pose)
{
    if (!st_ok() || pose < 0 || pose > 3 || size <= 0)
        return 0;
    const StHead *h = st_head();
    if (h->nfig <= C_FOX || h->off_fig > h->size ||
        h->size - h->off_fig < (C_FOX + 1) * sizeof(StFig))
        return 0;
    const StFig *f = (const StFig *)(st_blob + h->off_fig) + C_FOX;
    if (f->npose != 3 || !f->scale || f->off_pmap > h->size ||
        h->size - f->off_pmap < 256 || f->off_parts > h->size)
        return 0;
    int n = pose == 3 ? f->nattack : f->nroom[pose], skip = 0;
    if (n < 1 || n > 3)
        return 0;
    for (int i = 0; i < 3; ++i) {
        if (f->nparts[i] < 1 || f->nparts[i] > 3 || f->nroom[i] < 1 || f->nroom[i] > 3)
            return 0;
        skip += f->nparts[i];
        if (i < pose) skip += f->nroom[i];
    }
    if ((unsigned)(skip + n) > (h->size - f->off_parts) / sizeof(StPart))
        return 0;
    Place pl;
    if (!model_place(&pl, p, m, f->scale * size >> 8, 0, f->radius))
        return 0;
    const StPart *pt = (const StPart *)(st_blob + f->off_parts) + skip;
    const u8 *old = r_pmap;
    int body = model_body, legs = model_legs, hull = model_hull;
    r_pmap = st_blob + f->off_pmap;
    model_body = M_CAR; model_legs = M_SKY; model_hull = M_SHIP;
    parts_draw(pt, n, &pl);
    r_pmap = old;
    model_body = body; model_legs = legs; model_hull = hull;
    return 1;
}

/* the way a crew member faces now: toward the pilot when he is near or they are talking, else as the room has it. One of 16
   ways off the room's own (so that the picture settles while he stands), and over the last TURNC of the way in by degrees:
   turned all at once at NEARC, a figure flipped between its two ways from one picture to the next for a pilot who walked
   along that line (the whole figure, A B A: a flicker) */
static int crew_yaw(const StCrew *c)
{
    s32 dx = stw.x - c->x, dz = stw.z - c->z, d2 = dx * dx + dz * dz;
    int talk = stw.dent && stw.dcrew == c->crew;
    if (!talk && d2 >= NEARC * NEARC)
        return c->yaw;
    s32 turn = (s16)(fatan2(dx, dz) - c->yaw);
    if (!talk && d2 > (NEARC - TURNC) * (NEARC - TURNC))  /* (by the squares: near enough to even over so short a stretch, and no root) */
        turn = turn * ((NEARC * NEARC - d2) >> 8) / ((NEARC * NEARC - (NEARC - TURNC) * (NEARC - TURNC)) >> 8);
    return (u16)(c->yaw + ((turn + 0x800) & ~0xfff));
}

/* window i's box on the page: round the four corners of the hole in the back wall, a little over (the wall's own polygons are
   drawn after the sky and cover what is not hole), x0 and x1 multiples of 4. 0: none of it is on the page */
static int win_box(const StRoom *rm, int i, int *b)
{
    const StWin *w = (const StWin *)(st_blob + rm->off_win) + i;
    int x0 = 32767, y0 = 32767, x1 = -32767, y1 = -32767;
    /* Room cameras have no yaw or roll. On that exact basis, both corners
       of a horizontal edge share depth and height. Keep the general path
       for any other basis (and the PS1's native camera projection). */
#ifndef PS1
    if (cam.m.r.x == ONE && !cam.m.r.y && !cam.m.r.z && !cam.m.u.x && !cam.m.f.x) {
        for (int k = 0; k < 2; k++) {
            V3 c = r_cam(v3(w->x0, k ? w->y1 : w->y0, rm->hz));
            if (c.z < 300)
                return 0;
            int a = 120 + fdiv(FOCAL * c.x, c.z);
            int b = 120 + fdiv(FOCAL * (c.x + w->x1 - w->x0), c.z);
            int y = 80 - fdiv(FOCAL * c.y, c.z);
            x0 = a < x0 ? a : x0, x1 = b > x1 ? b : x1;
            y0 = y < y0 ? y : y0, y1 = y > y1 ? y : y1;
        }
    } else
#endif
    for (int k = 0; k < 4; k++) {
        V3 c = r_cam(v3(k & 1 ? w->x1 : w->x0, k & 2 ? w->y1 : w->y0, rm->hz));
        if (c.z < 300)
            return 0;                                    /* (beside or behind the camera: none of a room's cameras stands so) */
        int x = 120 + fdiv(FOCAL * c.x, c.z), y = 80 - fdiv(FOCAL * c.y, c.z);
        x0 = x < x0 ? x : x0, x1 = x > x1 ? x : x1;
        y0 = y < y0 ? y : y0, y1 = y > y1 ? y : y1;
    }
    x0 = (x0 - 1) & ~3, x1 = (x1 + 5) & ~3, y0 -= 1, y1 += 2;
    b[0] = x0 < 0 ? 0 : x0, b[2] = x1 > 240 ? 240 : x1;
    b[1] = y0 < 0 ? 0 : y0, b[3] = y1 > 160 ? 160 : y1;
    return b[2] > b[0] && b[3] > b[1];
}

/* the clear behind the polygons over a band of rows (the picture's top half in the ceiling's colour, the bottom half the floor's) */
static void clear(const StRoom *rm, int x, int y0, int y1, int w)
{
    if (y0 < 80)
        st_fill(x, y0, w, (y1 < 80 ? y1 : 80) - y0, rm->ceilc);
    if (y1 > 80)
        st_fill(x, y0 > 80 ? y0 : 80, w, y1 - (y0 > 80 ? y0 : 80), rm->floorc);
}

/* the clear, then the sky in each window. The first window's sky fills its box whole, so the clear leaves that box out */
static void backdrop(const StRoom *rm)
{
    const StMore *mo = st_more(rm);
    int b[4];
    if (!rm->nwin || !win_box(rm, 0, b))
        b[0] = b[2] = 0, b[1] = b[3] = 160;
    clear(rm, 0, 0, b[1], 240);
    clear(rm, 0, b[3], 160, 240);
    clear(rm, 0, b[1], b[3], b[0]);
    clear(rm, b[2], b[1], b[3], 240 - b[2]);
    for (int i = 0; i < rm->nwin; i++)
        if (i ? win_box(rm, i, b) : b[2] > b[0])
            st_sky(b[0], b[1], b[2], b[3], mo->skyx, mo->skyy);
}

void st_draw_room(void)
{
    const StRoom *rm = st_room(stw.room);
    const u8 *city = r_pmap;                             /* (the frame's own map: put back at the end) */
    cam.pos = v3(stw.bx, stw.by, stw.bz);
    st_camera_basis(&cam.m, stw.bty - stw.by, stw.btz - stw.bz); /* left is left; exact common walking bases */
    backdrop(rm);
    model_body = M_CAR, model_legs = M_SKY, model_hull = M_SHIP;   /* (model_draw's three paints: here every slot is itself) */
    M3 id;
    Place pl;
    myaw(&id, 0);
    r_pmap = st_blob + rm->off_pmap;
    if (model_place(&pl, v3(0, 0, 0), &id, 256, 0, 9000)) {
        u32 off = rm->off_parts;
        int n = rm->nparts;
#ifndef PS1
        /* These ROM subsets only apply to the normal hub camera. A talk,
           glide in height/pitch, other lens, or unknown table uses the full
           original mesh. No visible geometry is removed. */
        const StMore *more = st_more(rm);
        unsigned x = (unsigned)(stw.bx - ST_HUB_VIEW_MIN);
        if (stw.room == R_HUB && more->nview == ST_HUB_VIEW_N &&
            x < (ST_HUB_VIEW_N << ST_HUB_VIEW_SHIFT) &&
            stw.by == 450 && stw.bz == -1100 && stw.bty == 295 && stw.btz == 0 &&
            cam.m.r.x == ONE && !cam.m.r.y && !cam.m.r.z && !cam.m.u.x && !cam.m.f.x &&
            cam.m.f.y == -2286 && cam.m.f.z == 16225 && FOCAL == FOCAL_NORMAL) {
            const StView *v = (const StView *)(more + 1) + (x >> ST_HUB_VIEW_SHIFT);
            off = v->off_parts, n = v->nparts;
        }
#endif
        parts_draw((const StPart *)(st_blob + off), n < ST_MAX_PARTS ? n : ST_MAX_PARTS, &pl);
    }
    const StCrew *c = st_crews(rm);
    int room = !st_shot();                               /* (whole in the conversation shot, lighter under the room's cameras) */
    for (int i = 0; i < rm->ncrew; i++)
        if (st_cond(c[i].cond))
            figure(c[i].crew, 0, c[i].x, c[i].z, crew_yaw(&c[i]), room);
    figure(C_FOX, stw.moving ? 1 + (stw.phase >> 3 & 1) : 0, stw.x, stw.z, stw.yaw, room);
    r_pmap = city;
    model_legs = M_ROAD;
    const StMore *mo = st_more(rm);
    if (mo->shscale) {                                   /* the pilot's own ship, in its paint and the city's colours */
        myaw(&id, mo->shyaw);
        if (model_place(&pl, v3(mo->shx, mo->shy, mo->shz), &id, mo->shscale, 0, mdl_arwing.radius)) {
            sg_paint();
            model_draw(&mdl_arwing, &pl);
        }
    }
    model_body = M_CAR, model_hull = M_SHIP;
}

static void tag(V3 w, const char *s, int color)
{
    V3 c = r_cam(w);
    if (c.z < 300 || !s[0])
        return;
    int x = 120 + fdiv(FOCAL * c.x, c.z);
    if (x < 8 || x > 232)                                /* (do not project or scan text for a horizontally hidden label) */
        return;
    int y = 80 - fdiv(FOCAL * c.y, c.z), n = 0;
    if (y < 12 || y > 156)
        return;
    while (s[n])
        n++;
    x -= n * TEXT_W / 2;
    x = x > 238 - n * TEXT_W ? 238 - n * TEXT_W : x < 2 ? 2 : x;   /* (keep the whole name on screen) */
    d_text(x, y - 4, s, color);
}

/* how high a crew member's name hangs: over the top of the figure (its radius is measured from its feet: in a standing figure,
   to the tips of its ears). One height for all of them (450) put the name on the tall ones' ears and far over the short ones */
#define NAME_UP 56
static int name_y(int crew)
{
    const StHead *h = st_head();
    if (crew <= 0 || crew >= h->nfig)
        return 450;
    const StFig *f = (const StFig *)(st_blob + h->off_fig) + crew;
    return (f->radius * (f->scale * PSCALE >> 8) >> 8) + NAME_UP;
}

void st_draw_labels(void)
{
    const StRoom *rm = st_room(stw.room);
    if (stw.dent) {                                      /* a talk: no names, and the speaker's portrait in the left end of the dialogue's panel */
        if (stw.dcrew) {
            int y = ST_TALK_Y(cp_note_visible());
            d_fill(0, y, 56, 56, COLOR(M_ROAD, 0, 0));
            st_face(stw.dcrew, st_node(stw.dnode)->flags & 3, 4, y + 4);
        }
        return;
    }
    if (stw.term)                                        /* a screen: no names either (its panel cut them: a letter or two stood beside it) */
        return;
    const StUse *u = st_uses(rm);
    int near = stw.near >> 5 == U_TERM || stw.near >> 5 == U_LOOK ? (stw.near & 31) - 1 : -1;
    for (int i = 0; i < rm->nuse; i++) {
        if (u[i].kind == U_LOOK) {                       /* something to look at: a small mark, bright when it is in reach */
            if (u[i].ly > 0)                             /* (in reach the pilot stands at it: a mark below his ears goes up over them) */
                tag(v3(u[i].x, i == near && u[i].ly < 420 ? 420 : u[i].ly, u[i].z), "?",
                    i == near ? COLOR(M_ACCENT, 3, 0) : COLOR(M_STEEL, 2, 0));
        } else if (u[i].ly >= 300)
            tag(v3(u[i].x, u[i].ly, u[i].z), st_text(u[i].label), i == near ? COLOR(M_ACCENT, 3, 0) : COLOR(M_CREAM, 3, 0));
    }
    const StCrew *c = st_crews(rm);
    for (int i = 0; i < rm->ncrew; i++)
        if (st_cond(c[i].cond))
            tag(v3(c[i].x, name_y(c[i].crew), c[i].z), st_crew_name[c[i].crew < 9 ? c[i].crew : 0],
                stw.near >> 5 == U_TALK && (stw.near & 31) == i + 1 ? COLOR(M_ACCENT, 3, 0) : COLOR(M_STEEL, 3, 0));
}
