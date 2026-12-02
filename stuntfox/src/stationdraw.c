/* Fox Station's rooms on the screen (stage 2, S; station.h): a two-colour clear, the sky in the room's windows, then the room's
   parts as models seen from inside (no yaw in any camera: the D-pad means the same on every screen), the crew who are there, the
   pilot and his ship, and in 2D the names over the doors and the places. Flat shades only, no Payback tiles, no fog (merge.c sets
   that up before st_draw). A room and every person have their own colours: a 256-byte map (the blob's) stands in for the city's
   while their polygons are handed to the renderer, which maps a polygon's colour as it takes it. The 2D over it is station.c's
   st_hud. */
#include "stage2.h"
#include "station.h"
#include "render.h"
#include "palette.h"
#include "draw2d.h"
#include "campaign.h"
#include "spacegame.h"

#define PSCALE 384                 /* people are drawn 1.5 times their city size: the rooms are wide and the screen is small */
#define NEARC 500                  /* a crew member turns to the pilot when he comes this near */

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

/* somebody aboard (a crew number, or C_FOX), in one of his poses, in his own colours */
static void figure(int who, int pose, int x, int z, int yaw)
{
    const StHead *h = st_head();
    const StFig *f = (const StFig *)(st_blob + h->off_fig) + who;
    if (who >= h->nfig || !f->npose)
        return;
    const StPart *pt = (const StPart *)(st_blob + f->off_parts);
    if (pose >= f->npose)
        pose = 0;
    for (int i = 0; i < pose; i++)
        pt += f->nparts[i];
    M3 m;
    Place pl;
    myaw(&m, yaw);
    r_pmap = st_blob + f->off_pmap;
    if (model_place(&pl, v3(x, 0, z), &m, f->scale * PSCALE >> 8, 0, f->radius))
        parts_draw(pt, f->nparts[pose], &pl);
}

/* the way a crew member faces now: toward the pilot when he is near or they are talking (one of 16 ways, so that the picture
   settles while he stands), else as the room has it */
static int crew_yaw(const StCrew *c)
{
    s32 dx = stw.x - c->x, dz = stw.z - c->z;
    if ((stw.dent && stw.dcrew == c->crew) || dx * dx + dz * dz < NEARC * NEARC)
        return (fatan2(dx, dz) + 0x800) & 0xf000;
    return c->yaw;
}

/* the sky in each window: the box round the four corners of the hole in the back wall, a little over (the wall's own polygons
   are drawn after it and cover what is not hole) */
static void windows(const StRoom *rm)
{
    const StWin *w = (const StWin *)(st_blob + rm->off_win);
    for (int i = 0; i < rm->nwin; i++, w++) {
        int x0 = 32767, y0 = 32767, x1 = -32767, y1 = -32767, k;
        for (k = 0; k < 4; k++) {
            V3 c = r_cam(v3(k & 1 ? w->x1 : w->x0, k & 2 ? w->y1 : w->y0, rm->hz));
            if (c.z < 300)
                break;                                   /* (beside or behind the camera: none of a room's cameras stands so) */
            int x = 120 + fdiv(FOCAL * c.x, c.z), y = 80 - fdiv(FOCAL * c.y, c.z);
            x0 = x < x0 ? x : x0, x1 = x > x1 ? x : x1;
            y0 = y < y0 ? y : y0, y1 = y > y1 ? y : y1;
        }
        if (k < 4)
            continue;
        x0 = (x0 - 1) & ~3, x1 = (x1 + 5) & ~3, y0 -= 1, y1 += 2;
        x0 = x0 < 0 ? 0 : x0, x1 = x1 > 240 ? 240 : x1;
        y0 = y0 < 0 ? 0 : y0, y1 = y1 > 160 ? 160 : y1;
        if (x1 > x0 && y1 > y0)
            st_sky(x0, y0, x1, y1, st_more(rm)->skyx, st_more(rm)->skyy);
    }
}

void st_draw_room(void)
{
    const StRoom *rm = st_room(stw.room);
    const u8 *city = r_pmap;                             /* (the frame's own map: put back at the end) */
    d_fill(0, 0, 240, 80, 0x100 | rm->ceilc);
    d_fill(0, 80, 240, 80, 0x100 | rm->floorc);
    cam.pos = v3(stw.bx, stw.by, stw.bz);
    cam.m.f = v3(0, stw.bty - stw.by, stw.btz - stw.bz);
    cam.m.u = v3(0, ONE, 0);
    morth(&cam.m);                                       /* (not mirrored: the rooms are ours, and left is left) */
    windows(rm);
    model_body = M_CAR, model_legs = M_SKY, model_hull = M_SHIP;   /* (model_draw's three paints: here every slot is itself) */
    M3 id;
    Place pl;
    myaw(&id, 0);
    r_pmap = st_blob + rm->off_pmap;
    if (model_place(&pl, v3(0, 0, 0), &id, 256, 0, 9000))
        parts_draw((const StPart *)(st_blob + rm->off_parts), rm->nparts < ST_MAX_PARTS ? rm->nparts : ST_MAX_PARTS, &pl);
    const StCrew *c = st_crews(rm);
    for (int i = 0; i < rm->ncrew; i++)
        if (st_cond(c[i].cond))
            figure(c[i].crew, 0, c[i].x, c[i].z, crew_yaw(&c[i]));
    figure(C_FOX, stw.moving ? 1 + (stw.phase >> 3 & 1) : 0, stw.x, stw.z, stw.yaw);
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
    int x = 120 + fdiv(FOCAL * c.x, c.z), y = 80 - fdiv(FOCAL * c.y, c.z), n = 0;
    while (s[n])
        n++;
    if (x < 8 || x > 232 || y < 12 || y > 156)           /* (a name whose door is off the edge is left out, not piled on its neighbour) */
        return;
    x -= n * TEXT_W / 2;
    x = x > 238 - n * TEXT_W ? 238 - n * TEXT_W : x < 2 ? 2 : x;   /* (keep the whole name on screen) */
    d_text(x, y - 4, s, color);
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
    const StUse *u = st_uses(rm);
    int near = stw.near >> 5 == U_TERM || stw.near >> 5 == U_LOOK ? (stw.near & 31) - 1 : -1;
    for (int i = 0; i < rm->nuse; i++) {
        if (u[i].kind == U_LOOK) {                       /* something to look at: a small mark, bright when it is in reach */
            if (u[i].ly > 0)
                tag(v3(u[i].x, u[i].ly, u[i].z), "?", i == near ? COLOR(M_ACCENT, 3, 0) : COLOR(M_STEEL, 2, 0));
        } else if (u[i].ly >= 300)
            tag(v3(u[i].x, u[i].ly, u[i].z), st_text(u[i].label), i == near ? COLOR(M_ACCENT, 3, 0) : COLOR(M_CREAM, 3, 0));
    }
    const StCrew *c = st_crews(rm);
    for (int i = 0; i < rm->ncrew; i++)
        if (st_cond(c[i].cond))
            tag(v3(c[i].x, 450, c[i].z), st_crew_name[c[i].crew < 9 ? c[i].crew : 0],
                stw.near >> 5 == U_TALK && (stw.near & 31) == i + 1 ? COLOR(M_ACCENT, 3, 0) : COLOR(M_STEEL, 3, 0));
}
