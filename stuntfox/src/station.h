/* Fox Station (stage 2, S): the rooms the Arwing's pilot walks through while docked. station.c is the walker, the cameras, the
   talk and the terminals; stationdraw.c draws a room and the people in it; stationart.c draws the sky in the windows, the
   portraits and the crew files. The rooms, the people, what they say and the pictures are ROM data (st_blob, built by
   tools/content/station.py from stgeo.py, stwords.py, stpeople.py, stfaces.py and stsky.py): its layout is below, and the two
   files must agree on every number here (tests/s2/station.py and tests/content/test_station.py read this header for the enums
   and the records' sizes; tests/emulator/eva.py finds a room's places by number: off_room at byte 16 of the head, rooms 48
   bytes apart, nuse at a room's byte 3 and off_use at its byte 28, places of 16 bytes: those stay where they are). The hangar
   (room 0) is the docked view as it always was; every other room is drawn here, in flat shades of its own colours, with no
   Payback tiles, and takes the keys the hangar's menu would. */
#ifndef STATION_H
#define STATION_H
#include "gba.h"
#include "fx.h"
#include "model.h"

enum { R_HANGAR, R_HUB, R_OPS, R_WORKSHOP, R_NAV, R_LOUNGE, R_TROPHY, R_COMMS, R_QUARTERS, R_DECK, R_N };
enum { U_NONE, U_DOOR, U_TALK, U_TERM, U_PAD, U_LOOK };               /* what a place in a room is for */
enum { T_NONE, T_BRIEF, T_CONTRACT, T_TRAVEL, T_SHOP, T_PAINT, T_MAP, T_TROPHY, T_COMMS, T_MSGS, T_RECAP, T_LOG, T_QUICK, T_EVA, T_FILES, T_N };
enum { E_REPEAT = 1, E_MSG = 2, E_LOG = 4, E_LOOK = 8 };              /* a talk entry's flags (none: a story talk, heard once) */
enum { A_NONE, A_UNLOCK, A_SET, A_START, A_OPEN };                    /* a node's act (low 3 bits; its argument above) */
enum { C_FOX = 9, C_VEX = 10, C_N };                                  /* after the crew's numbers 1..8: the pilot and the pirate captain (figures, portraits, files) */
enum { P_STATS = 1 };                                                 /* a file page's flag: the pilot's own record, written by the game */

#define ST_MAGIC 0x314e5453        /* 'STN1' */
#define ST_VER 4
#define ST_MAX_PARTS 8             /* parts a room (stgeo.py MAX_PARTS) */
#define ST_FACE_TALK 48            /* a dialogue portrait's side, in pixels */
#define ST_FACE_FILE 64            /* ... and a file's */
#define ST_TALK_Y(note) ((note) ? 82 : 104)   /* the dialogue panel's top: clear of the campaign's note on the bottom row while one is up */

typedef struct {                   /* 60 bytes */
    u32 magic;
    u16 ver, nroom, nnode, nent, ntext, nfig;
    u32 off_room, off_node, off_ent, off_text, off_fig, off_face, off_file, off_sky, size, crc;
    u16 nfile, look0;              /* look0: the entry of look 0 (a U_LOOK place's arg counts from it) */
} StHead;
typedef struct {                   /* 48 bytes: room 0 (the hangar) is all zeros */
    u8 nparts, nbox, ncam, nuse, ncrew, nwin;
    u8 ceilc, floorc;              /* the clear behind the polygons, the picture's top half and its bottom half: palette indices */
    s16 hx, hz, zmin;              /* the walls (half the room's width and depth) and the nearest the walker comes: the floor under that is off the picture */
    u16 title;                     /* a text id */
    u32 off_parts, off_box, off_cam, off_use, off_crew, off_win;
    u32 off_pmap;                  /* the room's colours: 256 bytes for r_pmap */
    u32 off_more;                  /* its StMore */
} StRoom;
typedef struct {                   /* 16 bytes: the rest of a room */
    s16 skyx, skyy;                /* its windows show the sky's pixel (x + skyx, y + skyy) at the screen's (x, y) */
    s16 shx, shy, shz;             /* the pilot's own ship stands here, */
    u16 shyaw, shscale;            /* turned so, at this scale (256: its size in the city; 0: no ship in this room) */
    u16 nview;                     /* optional StView records immediately after StMore, zero for full room only */
} StMore;
/* ROM-only view variants: each retains the original face order. */
typedef struct { u32 off_parts; u8 nparts, pad[3]; } StView;
#define ST_HUB_VIEW_MIN (-2560)
#define ST_HUB_VIEW_SHIFT 8
#define ST_HUB_VIEW_N 20
typedef struct { u8 nv, nf; u16 pad; u32 off_v, off_f, off_n; } StPart;       /* a part: at most 56 points (model_draw's stack) */
typedef struct { s16 px, py, pz, ty, tz, x0, x1, z0, z1, follow; } StCam;     /* a camera node: it looks along +z from (px, py, pz) at height ty, depth tz; the walker's region; follow / 256 of his way from the region's middle the camera goes along x with him */
typedef struct { s16 x, z, sx, sz; u8 r4, kind, arg, flags; s16 ly; u16 label; } StUse;   /* a door, a place to use: r4 a quarter of its reach; where one arrives (sx, sz); the label's height. U_LOOK: arg the look's number */
typedef struct { s16 x, z; u16 yaw; u8 crew, cond; } StCrew;                  /* a crew member stands here while cond holds */
typedef struct { s16 x0, y0, x1, y1; } StWin;                                 /* a hole in the back wall (z = hz): the sky shows */
typedef struct { u8 speaker, flags; u16 text, next; u8 cond, act; } StNode;   /* flags bits 0..1: the speaker's mood (0 calm, 1 glad, 2 grave) */
typedef struct { u8 crew, cond, flags, pad; u16 node, id; } StEnt;
typedef struct {                   /* 20 bytes: a person (scale 256 the city's size) in his own colours. Each pose twice: whole for the
                                      conversation shot (nparts), lighter for the room cameras (nroom); StPart records pose after pose,
                                      the whole ones first */
    u16 scale;
    s16 radius;
    u8 npose, nparts[3];
    u8 nroom[3], nattack;            /* optional city-only action parts after all room poses; zero in older blobs */
    u32 off_parts, off_pmap;
} StFig;
typedef struct { u32 talk[3], file; } StFace;                                 /* portraits (palette indices, a byte a pixel): three moods of 48 x 48, the file's 64 x 64; 0 none */
typedef struct { u16 title; u8 cond, flags; u16 text, lock; } StPage;         /* a file's page: what it says, or its lock text while cond does not hold */
typedef struct { u8 who, cond; u16 sealed, name, role, kind, home; StPage page[3]; } StFile;
typedef struct { u16 w, h; u8 base, ntab; u16 pad; u32 off_row, off_run, off_col, off_fast; } StSky;
/* Optional precolored screen-space window rows. The per-map row IDs select a
   fixed-width, word-aligned ROM row. Outside the rectangle use the original runs. */
typedef struct { u16 x, y, w, h; s16 ox, oy; u32 off_ids, off_pixels; } StSkyFast;
#ifdef __arm__
_Static_assert(sizeof(StHead) == 60 && sizeof(StRoom) == 48 && sizeof(StMore) == 16 && sizeof(StView) == 8 && sizeof(StPart) == 16 && sizeof(StCam) == 20 &&
               sizeof(StUse) == 16 && sizeof(StCrew) == 8 && sizeof(StWin) == 8 && sizeof(StNode) == 8 && sizeof(StEnt) == 8 &&
               sizeof(StFig) == 20 && sizeof(StFace) == 16 && sizeof(StPage) == 8 && sizeof(StFile) == 36 && sizeof(StSky) == 24 && sizeof(StSkyFast) == 20 &&
               sizeof(MFace) == 9, "the station blob's records");
#endif

/* the walker and what he is doing: 52 bytes in keep (memguard keeps the headroom) */
typedef struct {
    s16 x, z;                      /* the walker, in the room's units */
    u16 yaw;
    s16 bx, by, bz, bty, btz;      /* the camera now (it glides to its node) */
    u8 room, node;                 /* R_*; the camera node in use */
    u8 dwell, cd;                  /* ticks before the camera may cut again; before a door may be taken again */
    u8 phase, moving;              /* the walk cycle; he moved this tick */
    u8 term, cur, top, page;       /* the terminal on screen (T_*), its line (the crew files: the file), first line shown, its page */
    u8 confirm, near;              /* "A again" asked; what is offered (in reach for a moment): a U_* kind << 5 | its index + 1 (0 none) */
    u16 dnode, dent;               /* the talk (or the look) on: its node and its entry's id (0 none) */
    u8 dcrew, chat;                /* who is speaking (0: a thing looked at); the chatter's turn */
    u8 hid, same;                  /* Payback's sprites are off; frames drawn alike (2: both pages hold the picture) */
    u8 sway, idle;                 /* the hangar camera's sway (0..256 >> 1) and the frames its menu has been as it is; in a room, idle
                                      counts the ticks that what is in reach has not been what `near` offers (station.c's near_scan) */
    u8 pan, tab;                   /* ticks a full-screen page is held as it is (no flashing); the terminal's second page (city board, Kestrel's board) */
    u32 sig;                       /* the picture as last drawn (a hash); in the hangar, the menu's */
    const char *msg;               /* a line of news (ROM text) and when it goes */
    u32 msg_end;
} StState;
extern StState stw;

/* ---- station.c, for stationdraw.c and stationart.c ---- */
extern const u8 st_blob[];
int st_ok(void);                                        /* the blob is good */
const StHead *st_head(void);
const StRoom *st_room(int r);
const StCam *st_cams(const StRoom *rm);
const StUse *st_uses(const StRoom *rm);
const StCrew *st_crews(const StRoom *rm);
const StMore *st_more(const StRoom *rm);
const StNode *st_node(int i);
const StEnt *st_ent(int i);
const char *st_text(int id);
extern const char *const st_crew_name[9];                /* ROOK PIP NOVA DUSTY QUILL JUNO KESTREL SABLE, by crew number */
u32 st_sig(void);                                       /* a hash of what the walker, the camera and the pages show */
int st_cond(int cond);                                  /* a condition byte, as the campaign stands */
int st_heard(int id);                                   /* the story talk with this id has been heard */
int st_shot(void);                                      /* the camera is the conversation shot's (a crew member of this room speaks):
                                                           people are drawn whole then, else in their room versions */

/* ---- stationdraw.c ---- */
void st_draw_room(void);                                /* the room, its windows, its crew and the walker in 3D, over a two-colour clear */
void st_draw_labels(void);                              /* in 2D: the names over the doors and places, or the speaker's portrait while a talk is on */

/* ---- stationart.c ---- */
void st_sky(int x0, int y0, int x1, int y1, int ox, int oy);   /* the sky in a box of the page (x0, x1 multiples of 4): its pixel (x + ox, y + oy) at (x, y) */
void st_fill(int x, int y, int w, int h, int index);     /* a box of the page in one palette index (x, w multiples of 4) */
void st_face(int who, int mood, int x, int y);          /* a portrait (mood 0..2: the dialogue's; 3: the file's) at an even x */
void st_files(void);                                    /* the crew files' page (terminal T_FILES: file stw.cur, page stw.page) */

/* ---- for the hangar and the quick menu (spacegame.c, campaign.c) ---- */
int st_enter(void);                                     /* out of the hangar into the hub: 1, or 0 with no station data */
int st_tick(u16 hit, u16 keys);                         /* the hangar's tick while docked: 1 when the walker is outside it and has the keys */
int st_sway(void);                                      /* the hangar camera's sway, 0..256: it settles when nothing moves (the view can then be reused) */
#endif
