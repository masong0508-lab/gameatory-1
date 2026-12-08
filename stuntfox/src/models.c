/* Model data. Units match the physics: the car is about 4 m long, the Arwing about 6 m, a
   person about 1.8 m tall. */
#include "model.h"
#include "palette.h"
#include "physics.h"

#define F3(m, fl, a, b, c) {3, m, fl, {a, b, c}}
#define F4(m, fl, a, b, c, d) {4, m, fl, {a, b, c, d}}
#define F6(m, fl, a, b, c, d, e, f) {6, m, fl, {a, b, c, d, e, f}}
#define N(a) (sizeof a / sizeof a[0])

/* The car: a low Blue Falcon style wedge with a canopy, fins and a jet. */
static const MVert car_v[] = {
    {-115, -38, 235}, {115, -38, 235}, {125, -38, -225}, {-125, -38, -225},
    {-105, 12, 140}, {105, 12, 140}, {118, 32, -225}, {-118, 32, -225},
    {-26, -38, 238}, {26, -38, 238}, {-24, 12, 140}, {24, 12, 140},
    {-55, 16, 95}, {55, 16, 95}, {0, 64, -40}, {-62, 28, -150}, {62, 28, -150},
    {100, 32, -165}, {100, 98, -245}, {100, 32, -235},
    {-100, 32, -165}, {-100, 98, -245}, {-100, 32, -235},
    {-70, -22, -229}, {70, -22, -229}, {70, 20, -229}, {-70, 20, -229},
};
static const MFace car_f[] = {
    F4(M_CAR, 0, 0, 8, 10, 4), F4(M_ACCENT, 0, 8, 9, 11, 10), F4(M_CAR, 0, 9, 1, 5, 11),
    F4(M_CAR, 0, 4, 5, 6, 7), F4(M_CAR, 0, 0, 4, 7, 3), F4(M_CAR, 0, 1, 2, 6, 5),
    F4(M_STEEL, 0, 3, 2, 6, 7), F4(M_GLOW, MF_GLOW, 23, 24, 25, 26), F4(M_STEEL, 0, 0, 1, 2, 3),
    F3(M_GLASS, 0, 12, 13, 14), F3(M_GLASS, 0, 13, 16, 14), F3(M_CAR, 0, 16, 15, 14), F3(M_GLASS, 0, 15, 12, 14),
    F3(M_ACCENT, MF_TWO, 17, 18, 19), F3(M_ACCENT, MF_TWO, 20, 21, 22),
};

/* The Arwing. */
static const MVert arwing_v[] = {
    {0, 0, 400}, {-75, 10, -60}, {75, 10, -60}, {0, 70, -80}, {0, -50, -60},
    {0, 34, 170}, {-28, 44, 40}, {28, 44, 40}, {0, 82, -20},
    {60, 0, 30}, {60, 0, -150}, {330, -30, -170}, {320, -30, -80},
    {-60, 0, 30}, {-60, 0, -150}, {-330, -30, -170}, {-320, -30, -80},
    {325, -30, -20}, {325, 125, -250}, {325, -30, -270}, {325, -85, -200},
    {-325, -30, -20}, {-325, 125, -250}, {-325, -30, -270}, {-325, -85, -200},
    {-42, 4, -82}, {42, 4, -82}, {0, 48, -94},
};
static const MFace arwing_f[] = {
    F3(M_SHIP, 0, 0, 1, 3), F3(M_SHIP, 0, 0, 3, 2), F3(M_STEEL, 0, 0, 4, 1), F3(M_STEEL, 0, 0, 2, 4),
    F3(M_STEEL, 0, 1, 2, 3), F3(M_STEEL, 0, 1, 4, 2), F3(M_GLOW, MF_GLOW, 25, 26, 27),
    F3(M_GLASS, 0, 5, 6, 8), F3(M_GLASS, 0, 5, 8, 7),
    F4(M_SHIP, MF_TWO, 9, 10, 11, 12), F4(M_SHIP, MF_TWO, 13, 14, 15, 16),
    F4(M_CAR, MF_TWO, 17, 18, 19, 20), F4(M_CAR, MF_TWO, 21, 22, 23, 24),
};

/* The station's sizes are physics.h's (the hub's box, the bay in it, what stands out of it); its tables below were made
   for these (by a design script, from boxes and patches: each face's corners run counter-clockwise seen from where it
   faces, MF_WIND) */
_Static_assert(HUB_HX == 1600 && HUB_HY == 500 && HUB_HZ == 1600 && BAY_HX == 800 && BAY_Y0 == -420 && BAY_Y1 == 140 &&
               BAY_Z0 == -900 && BAY_PAD_Z == 250, "models.c's station was made for physics.h's hub and bay");
_Static_assert(ST_TOWER_R == 1000 && ST_TOWER_Y == 1110 && ST_MAST_Y == 2450 && ST_WING_X == 3500 && ST_WING_Z == 430 &&
               ST_KEEL_Y == -780 && ST_KEEL_Z0 == -1500 && ST_KEEL_Z1 == -980, "... and for what stands out of the hub");

/* ---- the station: Fox Station from outside, and its hangar. space.c draws it in parts, by where the camera is:
   mdl_ring (and its spokes: it turns), mdl_hub (from afar: one box, the bay's mouth a lit panel in its front, the solar
   wings flat), mdl_tower (the drum on the deck: its top storey is the observation deck's glass), mdl_mast (and its
   beacon, steady), mdl_keel (the module under the hub); near, mdl_hubn (the hub with its mouth open and a band of windows
   round it) and the details drawn before what they lie on (mdl_hubd, mdl_towerd, mdl_ringd); in front of the mouth and
   inside, the hangar: mdl_bay (its shell, its back wall and ceiling), mdl_bayw (its side walls' panels and lights),
   mdl_bayf (the pad and the lines on its floor); spacegame.c's hangar_draw puts mdl_cart, mdl_pump and mdl_case on its
   floor. In a model the smaller faces come first: of two faces in one bucket the first drawn ends on top, and a face
   that carries others is MF_BACK (sorted by its farthest corner). */
/* hub: 30 corners, 13 faces, radius 3600 */
static const MVert hub_v[] = {
    {-1600, -500, -1600}, {1600, -500, -1600}, {1600, -500, 1600}, {-1600, -500, 1600}, {-1600, 500, -1600},
    {1600, 500, -1600}, {1600, 500, 1600}, {-1600, 500, 1600}, {-1600, 220, 1600}, {1600, 220, 1600},
    {-800, -500, 1600}, {-800, 220, 1600}, {800, -500, 1600}, {800, 220, 1600}, {1600, 500, -430}, {3500, 500, -430},
    {3500, 500, 430}, {1600, 500, 430}, {-3500, 500, -430}, {-1600, 500, -430}, {-1600, 500, 430}, {-3500, 500, 430},
    {1600, 420, -430}, {3500, 420, -430}, {3500, 420, 430}, {1600, 420, 430}, {-3500, 420, -430}, {-1600, 420, -430},
    {-1600, 420, 430}, {-3500, 420, 430},
};
static const MFace hub_f[] = {
    /* under, the deck, the sides and the back */
    F4(M_SHIP, MF_BACK | MF_WIND, 0, 1, 2, 3), F4(M_CONCRETE, MF_BACK | MF_WIND, 4, 7, 6, 5),
    F4(M_SHIP, MF_WIND, 0, 3, 7, 4), F4(M_SHIP, MF_WIND, 1, 5, 6, 2), F4(M_SHIP, MF_WIND, 0, 4, 5, 1),
    /* the front: the hull over the bay, the dark band, the mouth lit in it */
    F4(M_SHIP, MF_WIND, 8, 9, 6, 7), F4(M_STEEL, MF_WIND, 3, 10, 11, 8),
    F4(M_CREAM, MF_GLOW | MF_WIND, 10, 12, 13, 11), F4(M_STEEL, MF_WIND, 12, 2, 9, 13),
    /* the solar wings: their tops, their undersides */
    F4(M_CAR, MF_WIND, 14, 17, 16, 15), F4(M_CAR, MF_WIND, 18, 21, 20, 19), F4(M_STEEL, MF_WIND, 22, 23, 24, 25),
    F4(M_STEEL, MF_WIND, 26, 27, 28, 29),
};
/* hubn: 56 corners, 30 faces, radius 3600 */
static const MVert hubn_v[] = {
    {-800, -500, -900}, {800, -500, -900}, {800, -500, 1600}, {-800, -500, 1600}, {-1600, -500, -1600},
    {-800, -500, -1600}, {-1600, -500, 1600}, {800, -500, -1600}, {1600, -500, -1600}, {1600, -500, 1600},
    {-800, 500, -900}, {800, 500, -900}, {800, 500, 1600}, {-800, 500, 1600}, {-1600, 500, -1600}, {-800, 500, -1600},
    {-1600, 500, 1600}, {800, 500, -1600}, {1600, 500, -1600}, {1600, 500, 1600}, {-1600, 110, -1600},
    {-1600, 110, 1600}, {-1600, -110, -1600}, {-1600, 110, -520}, {-1600, -110, -520}, {-1600, 110, 520},
    {-1600, -110, 520}, {-1600, -110, 1600}, {1600, 110, -1600}, {1600, 110, 1600}, {1600, -110, -1600},
    {1600, 110, -520}, {1600, -110, -520}, {1600, 110, 520}, {1600, -110, 520}, {1600, -110, 1600},
    {-520, -110, -1600}, {-520, 110, -1600}, {520, -110, -1600}, {520, 110, -1600}, {-1600, 220, 1600},
    {1600, 220, 1600}, {-800, 220, 1600}, {800, 220, 1600}, {-800, 140, 1600}, {800, 140, 1600}, {800, -420, 1600},
    {-800, -420, 1600}, {1600, 500, -430}, {3500, 500, -430}, {3500, 500, 430}, {1600, 500, 430}, {-3500, 500, -430},
    {-1600, 500, -430}, {-1600, 500, 430}, {-3500, 500, 430},
};
static const MFace hubn_f[] = {
    /* under and the deck, each in four: the part right over (under) the bay, its two sides, the part behind it (so the bay, seen through the mouth, sorts behind the part that covers it) */
    F4(M_SHIP, MF_WIND, 0, 1, 2, 3), F4(M_SHIP, MF_BACK | MF_WIND, 4, 5, 3, 6),
    F4(M_SHIP, MF_BACK | MF_WIND, 7, 8, 9, 2), F4(M_SHIP, MF_BACK | MF_WIND, 5, 7, 1, 0),
    F4(M_CONCRETE, MF_BACK | MF_WIND, 10, 13, 12, 11), F4(M_CONCRETE, MF_BACK | MF_WIND, 14, 16, 13, 15),
    F4(M_CONCRETE, MF_BACK | MF_WIND, 17, 12, 19, 18), F4(M_CONCRETE, MF_BACK | MF_WIND, 15, 10, 11, 17),
    /* the left side, the right side, the back: hull, glass, a lit stretch, glass, hull */
    F4(M_SHIP, MF_WIND, 20, 21, 16, 14), F4(M_ROAD, MF_WIND, 22, 24, 23, 20),
    F4(M_ACCENT, MF_GLOW | MF_WIND, 24, 26, 25, 23), F4(M_ROAD, MF_WIND, 26, 27, 21, 25),
    F4(M_SHIP, MF_WIND, 4, 6, 27, 22), F4(M_SHIP, MF_WIND, 28, 18, 19, 29), F4(M_ROAD, MF_WIND, 30, 28, 31, 32),
    F4(M_ACCENT, MF_GLOW | MF_WIND, 32, 31, 33, 34), F4(M_ROAD, MF_WIND, 34, 33, 29, 35),
    F4(M_SHIP, MF_WIND, 8, 30, 35, 9), F4(M_SHIP, MF_WIND, 20, 14, 18, 28), F4(M_ROAD, MF_WIND, 22, 20, 37, 36),
    F4(M_ACCENT, MF_GLOW | MF_WIND, 36, 37, 39, 38), F4(M_ROAD, MF_WIND, 38, 39, 28, 30),
    F4(M_SHIP, MF_WIND, 4, 22, 30, 8),
    /* the front, round the mouth */
    F4(M_SHIP, MF_WIND, 40, 41, 19, 16), F4(M_STEEL, MF_WIND, 6, 3, 42, 40), F4(M_STEEL, MF_WIND, 2, 9, 41, 43),
    F4(M_STEEL, MF_BACK | MF_WIND, 44, 45, 43, 42), F4(M_STEEL, MF_BACK | MF_WIND, 3, 2, 46, 47),
    /* the wings' tops (they carry their frames) */
    F4(M_CAR, MF_BACK | MF_WIND, 48, 51, 50, 49), F4(M_CAR, MF_BACK | MF_WIND, 52, 55, 54, 53),
};
/* hubd: 40 corners, 14 faces, radius 3600 */
static const MVert hubd_v[] = {
    {-700, 165, 1604}, {700, 165, 1604}, {700, 195, 1604}, {-700, 195, 1604}, {-700, -475, 1604}, {700, -475, 1604},
    {700, -445, 1604}, {-700, -445, 1604}, {1640, 503, -14}, {3460, 503, -14}, {3460, 503, 14}, {1640, 503, 14},
    {2536, 503, -400}, {2564, 503, -400}, {2564, 503, 400}, {2536, 503, 400}, {-3460, 503, -14}, {-1640, 503, -14},
    {-1640, 503, 14}, {-3460, 503, 14}, {-2564, 503, -400}, {-2536, 503, -400}, {-2536, 503, 400}, {-2564, 503, 400},
    {1600, 420, 430}, {3500, 420, 430}, {3500, 500, 430}, {1600, 500, 430}, {1600, 420, -430}, {3500, 420, -430},
    {3500, 500, -430}, {1600, 500, -430}, {-3500, 420, 430}, {-1600, 420, 430}, {-1600, 500, 430}, {-3500, 500, 430},
    {-3500, 420, -430}, {-1600, 420, -430}, {-1600, 500, -430}, {-3500, 500, -430},
};
static const MFace hubd_f[] = {
    /* the lights over and under the mouth */
    F4(M_GLOW, MF_GLOW | MF_WIND, 0, 1, 2, 3), F4(M_GLOW, MF_GLOW | MF_WIND, 4, 5, 6, 7),
    /* the wings' frames (on their tops) */
    F4(M_SHIP, MF_WIND, 8, 11, 10, 9), F4(M_SHIP, MF_WIND, 12, 15, 14, 13), F4(M_SHIP, MF_WIND, 16, 19, 18, 17),
    F4(M_SHIP, MF_WIND, 20, 23, 22, 21),
    /* the wings' edges and undersides */
    F4(M_KERB, MF_WIND, 24, 25, 26, 27), F4(M_KERB, MF_WIND, 28, 31, 30, 29), F4(M_KERB, MF_WIND, 29, 30, 26, 25),
    F4(M_STEEL, MF_WIND, 28, 29, 25, 24), F4(M_KERB, MF_WIND, 32, 33, 34, 35), F4(M_KERB, MF_WIND, 36, 39, 38, 37),
    F4(M_KERB, MF_WIND, 36, 32, 35, 39), F4(M_STEEL, MF_WIND, 36, 37, 33, 32),
};
/* tower: 18 corners, 13 faces, radius 1600 */
static const MVert tower_v[] = {
    {500, 500, 866}, {1000, 500, 0}, {1000, 930, 0}, {500, 930, 866}, {500, 500, -866}, {500, 930, -866},
    {-500, 500, -866}, {-500, 930, -866}, {-1000, 500, 0}, {-1000, 930, 0}, {-500, 500, 866}, {-500, 930, 866},
    {1000, 1110, 0}, {500, 1110, 866}, {500, 1110, -866}, {-500, 1110, -866}, {-1000, 1110, 0}, {-500, 1110, 866},
};
static const MFace tower_f[] = {
    /* the drum: six walls */
    F4(M_SHIP, MF_WIND, 0, 1, 2, 3), F4(M_SHIP, MF_WIND, 1, 4, 5, 2), F4(M_SHIP, MF_WIND, 4, 6, 7, 5),
    F4(M_SHIP, MF_WIND, 6, 8, 9, 7), F4(M_SHIP, MF_WIND, 8, 10, 11, 9), F4(M_SHIP, MF_WIND, 10, 0, 3, 11),
    /* the observation deck's glass (it carries the lit stretches: mdl_towerd) */
    F4(M_ROAD, MF_BACK | MF_WIND, 3, 2, 12, 13), F4(M_ROAD, MF_BACK | MF_WIND, 2, 5, 14, 12),
    F4(M_ROAD, MF_BACK | MF_WIND, 5, 7, 15, 14), F4(M_ROAD, MF_BACK | MF_WIND, 7, 9, 16, 15),
    F4(M_ROAD, MF_BACK | MF_WIND, 9, 11, 17, 16), F4(M_ROAD, MF_BACK | MF_WIND, 11, 3, 13, 17),
    /* the roof */
    F6(M_SHIP, MF_BACK | MF_WIND, 13, 12, 14, 15, 16, 17),
};
/* towerd: 24 corners, 6 faces, radius 1600 */
static const MVert towerd_v[] = {
    {678, 980, 565}, {828, 980, 305}, {828, 1060, 305}, {678, 1060, 565}, {891, 980, -197}, {616, 980, -673},
    {616, 1060, -673}, {891, 1060, -197}, {150, 980, -870}, {-150, 980, -870}, {-150, 1060, -870}, {150, 1060, -870},
    {-616, 980, -673}, {-891, 980, -197}, {-891, 1060, -197}, {-616, 1060, -673}, {-828, 980, 305}, {-678, 980, 565},
    {-678, 1060, 565}, {-828, 1060, 305}, {-275, 980, 870}, {275, 980, 870}, {275, 1060, 870}, {-275, 1060, 870},
};
static const MFace towerd_f[] = {
    F4(M_ACCENT, MF_GLOW | MF_WIND, 0, 1, 2, 3), F4(M_ACCENT, MF_GLOW | MF_WIND, 4, 5, 6, 7),
    F4(M_ACCENT, MF_GLOW | MF_WIND, 8, 9, 10, 11), F4(M_ACCENT, MF_GLOW | MF_WIND, 12, 13, 14, 15),
    F4(M_ACCENT, MF_GLOW | MF_WIND, 16, 17, 18, 19), F4(M_ACCENT, MF_GLOW | MF_WIND, 20, 21, 22, 23),
};
/* mast: 14 corners, 6 faces, radius 2500 */
static const MVert mast_v[] = {
    {-80, 1110, 80}, {80, 1110, 80}, {36, 2250, 36}, {-36, 2250, 36}, {80, 1110, -80}, {36, 2250, -36},
    {-80, 1110, -80}, {-36, 2250, -36}, {0, 2450, 0}, {110, 2340, 0}, {0, 2230, 0}, {-110, 2340, 0}, {0, 2340, 110},
    {0, 2340, -110},
};
static const MFace mast_f[] = {
    /* the mast */
    F4(M_KERB, MF_WIND, 0, 1, 2, 3), F4(M_KERB, MF_WIND, 1, 4, 5, 2), F4(M_KERB, MF_WIND, 4, 6, 7, 5),
    F4(M_KERB, MF_WIND, 6, 0, 3, 7),
    /* the beacon: two lit diamonds across each other */
    F4(M_STUNT, MF_TWO | MF_GLOW, 8, 9, 10, 11), F4(M_STUNT, MF_TWO | MF_GLOW, 8, 12, 10, 13),
};
/* ringd: 32 corners, 8 faces, radius 6700 */
static const MVert ringd_v[] = {
    {3514, 822, 5121}, {5121, 822, 3514}, {5121, 878, 3514}, {3514, 878, 5121}, {5121, 822, -3514},
    {3514, 822, -5121}, {3514, 878, -5121}, {5121, 878, -3514}, {-3514, 822, -5121}, {-5121, 822, -3514},
    {-5121, 878, -3514}, {-3514, 878, -5121}, {-5121, 822, 3514}, {-3514, 822, 5121}, {-3514, 878, 5121},
    {-5121, 878, 3514}, {2851, 755, 5780}, {5780, 755, 2851}, {5780, 945, 2851}, {2851, 945, 5780},
    {5780, 755, -2851}, {2851, 755, -5780}, {2851, 945, -5780}, {5780, 945, -2851}, {-2851, 755, -5780},
    {-5780, 755, -2851}, {-5780, 945, -2851}, {-2851, 945, -5780}, {-5780, 755, 2851}, {-2851, 755, 5780},
    {-2851, 945, 5780}, {-5780, 945, 2851},
};
static const MFace ringd_f[] = {
    F4(M_ACCENT, MF_GLOW | MF_WIND, 0, 1, 2, 3), F4(M_ACCENT, MF_GLOW | MF_WIND, 4, 5, 6, 7),
    F4(M_ACCENT, MF_GLOW | MF_WIND, 8, 9, 10, 11), F4(M_ACCENT, MF_GLOW | MF_WIND, 12, 13, 14, 15),
    F4(M_ROAD, MF_BACK | MF_WIND, 16, 17, 18, 19), F4(M_ROAD, MF_BACK | MF_WIND, 20, 21, 22, 23),
    F4(M_ROAD, MF_BACK | MF_WIND, 24, 25, 26, 27), F4(M_ROAD, MF_BACK | MF_WIND, 28, 29, 30, 31),
};
/* keel: 12 corners, 6 faces, radius 1900 */
static const MVert keel_v[] = {
    {-220, -784, -1390}, {220, -784, -1390}, {220, -784, -1090}, {-220, -784, -1090}, {-650, -780, -1500},
    {-650, -780, -980}, {-650, -500, -980}, {-650, -500, -1500}, {650, -780, -1500}, {650, -780, -980},
    {650, -500, -980}, {650, -500, -1500},
};
static const MFace keel_f[] = {
    /* the light */
    F4(M_CREAM, MF_GLOW | MF_WIND, 0, 1, 2, 3),
    /* the module */
    F4(M_STEEL, MF_WIND, 4, 5, 6, 7), F4(M_STEEL, MF_WIND, 8, 11, 10, 9), F4(M_STEEL, MF_BACK | MF_WIND, 4, 8, 9, 5),
    F4(M_STEEL, MF_WIND, 4, 7, 11, 8), F4(M_STEEL, MF_WIND, 5, 9, 10, 6),
};
/* bay: 52 corners, 16 faces, radius 2100 */
static const MVert bay_v[] = {
    {-560, -420, -890}, {-300, -420, -890}, {-300, -130, -890}, {-560, -130, -890}, {-590, -130, -890},
    {-270, -130, -890}, {-270, -95, -890}, {-590, -95, -890}, {150, -110, -890}, {640, -110, -890}, {640, 30, -890},
    {150, 30, -890}, {-700, 70, -895}, {700, 70, -895}, {700, 100, -895}, {-700, 100, -895}, {-800, -215, -893},
    {800, -215, -893}, {800, -185, -893}, {-800, -185, -893}, {-800, -420, -895}, {800, -420, -895},
    {800, -215, -895}, {-800, -215, -895}, {-170, 135, -560}, {170, 135, -560}, {170, 135, -160}, {-170, 135, -160},
    {-170, 135, 520}, {170, 135, 520}, {170, 135, 920}, {-170, 135, 920}, {-800, 135, 1530}, {800, 135, 1530},
    {800, 135, 1600}, {-800, 135, 1600}, {-795, -420, 1530}, {-795, 140, 1530}, {-795, 140, 1600}, {-795, -420, 1600},
    {795, -420, 1530}, {795, 140, 1530}, {795, 140, 1600}, {795, -420, 1600}, {-800, -420, -900}, {800, -420, -900},
    {800, -420, 1600}, {-800, -420, 1600}, {-800, 140, -900}, {800, 140, -900}, {800, 140, 1600}, {-800, 140, 1600},
};
static const MFace bay_f[] = {
    /* the back wall: the door and its light, the booth window, the light strip, the stripe, the dado */
    F4(M_ROAD, MF_WIND, 0, 1, 2, 3), F4(M_CREAM, MF_GLOW | MF_WIND, 4, 5, 6, 7),
    F4(M_TEAL, MF_GLOW | MF_WIND, 8, 9, 10, 11), F4(M_CREAM, MF_GLOW | MF_WIND, 12, 13, 14, 15),
    F4(M_GLOW, MF_WIND, 16, 17, 18, 19), F4(M_STEEL, MF_BACK | MF_WIND, 20, 21, 22, 23),
    /* the ceiling lights */
    F4(M_CREAM, MF_GLOW | MF_WIND, 24, 25, 26, 27), F4(M_CREAM, MF_GLOW | MF_WIND, 28, 29, 30, 31),
    /* the mouth's lit frame: over it, either side */
    F4(M_CREAM, MF_GLOW | MF_WIND, 32, 33, 34, 35), F4(M_CREAM, MF_GLOW | MF_WIND, 36, 37, 38, 39),
    F4(M_CREAM, MF_GLOW | MF_WIND, 40, 43, 42, 41),
    /* the shell: floor, ceiling, left, right, back */
    F4(M_ROAD, MF_BACK | MF_WIND, 44, 47, 46, 45), F4(M_KERB, MF_BACK | MF_WIND, 48, 49, 50, 51),
    F4(M_SHIP, MF_BACK | MF_WIND, 44, 48, 51, 47), F4(M_SHIP, MF_BACK | MF_WIND, 45, 46, 50, 49),
    F4(M_SHIP, MF_BACK | MF_WIND, 44, 45, 49, 48),
};
/* bayw: 40 corners, 10 faces, radius 2100 */
static const MVert bayw_v[] = {
    {-795, 70, -800}, {-795, 100, -800}, {-795, 100, 1500}, {-795, 70, 1500}, {-795, -130, -720}, {-795, 10, -720},
    {-795, 10, 180}, {-795, -130, 180}, {-795, -130, 380}, {-795, 10, 380}, {-795, 10, 1280}, {-795, -130, 1280},
    {-793, -215, -900}, {-793, -185, -900}, {-793, -185, 1600}, {-793, -215, 1600}, {-795, -420, -900},
    {-795, -215, -900}, {-795, -215, 1600}, {-795, -420, 1600}, {795, 70, -800}, {795, 100, -800}, {795, 100, 1500},
    {795, 70, 1500}, {795, -130, -720}, {795, 10, -720}, {795, 10, 180}, {795, -130, 180}, {795, -130, 380},
    {795, 10, 380}, {795, 10, 1280}, {795, -130, 1280}, {793, -215, -900}, {793, -185, -900}, {793, -185, 1600},
    {793, -215, 1600}, {795, -420, -900}, {795, -215, -900}, {795, -215, 1600}, {795, -420, 1600},
};
static const MFace bayw_f[] = {
    /* left: the light strip, two panels, the stripe, the dado */
    F4(M_CREAM, MF_GLOW | MF_WIND, 0, 1, 2, 3), F4(M_KERB, MF_WIND, 4, 5, 6, 7), F4(M_KERB, MF_WIND, 8, 9, 10, 11),
    F4(M_GLOW, MF_WIND, 12, 13, 14, 15), F4(M_STEEL, MF_BACK | MF_WIND, 16, 17, 18, 19),
    /* right: the light strip, two panels, the stripe, the dado */
    F4(M_CREAM, MF_GLOW | MF_WIND, 20, 23, 22, 21), F4(M_KERB, MF_WIND, 24, 27, 26, 25),
    F4(M_KERB, MF_WIND, 28, 31, 30, 29), F4(M_GLOW, MF_WIND, 32, 35, 34, 33),
    F4(M_STEEL, MF_BACK | MF_WIND, 36, 39, 38, 37),
};
/* bayf: 24 corners, 5 faces, radius 1900 */
static const MVert bayf_v[] = {
    {0, -410, 680}, {372, -410, 465}, {372, -410, 35}, {0, -410, -180}, {-372, -410, 35}, {-372, -410, 465},
    {0, -415, 725}, {411, -415, 488}, {411, -415, 13}, {0, -415, -225}, {-411, -415, 12}, {-411, -415, 488},
    {-330, -415, 820}, {-306, -415, 820}, {-306, -415, 1540}, {-330, -415, 1540}, {306, -415, 820}, {330, -415, 820},
    {330, -415, 1540}, {306, -415, 1540}, {-760, -415, 1540}, {760, -415, 1540}, {760, -415, 1580},
    {-760, -415, 1580},
};
static const MFace bayf_f[] = {
    /* the pad: its top, its lit rim (a bigger one under it) */
    F6(M_STEEL, MF_BACK | MF_WIND, 0, 1, 2, 3, 4, 5), F6(M_GLOW, MF_GLOW | MF_BACK | MF_WIND, 6, 7, 8, 9, 10, 11),
    /* the way out: two lines to the mouth, the sill */
    F4(M_KERB, MF_WIND, 12, 15, 14, 13), F4(M_KERB, MF_WIND, 16, 19, 18, 17), F4(M_GLOW, MF_WIND, 20, 23, 22, 21),
};
/* cart: 24 corners, 14 faces, radius 150 */
static const MVert cart_v[] = {
    {-80, 20, -50}, {-80, 20, 50}, {-80, 95, 50}, {-80, 95, -50}, {80, 20, -50}, {80, 20, 50}, {80, 95, 50},
    {80, 95, -50}, {-70, 0, -40}, {-70, 0, 40}, {-70, 20, 40}, {-70, 20, -40}, {70, 0, -40}, {70, 0, 40},
    {70, 20, 40}, {70, 20, -40}, {-55, 95, -30}, {-55, 95, 30}, {-55, 135, 30}, {-55, 135, -30}, {5, 95, -30},
    {5, 95, 30}, {5, 135, 30}, {5, 135, -30},
};
static const MFace cart_f[] = {
    F4(M_GLOW, MF_WIND, 0, 1, 2, 3), F4(M_GLOW, MF_WIND, 4, 7, 6, 5), F4(M_KERB, MF_WIND, 3, 2, 6, 7),
    F4(M_GLOW, MF_WIND, 0, 3, 7, 4), F4(M_GLOW, MF_WIND, 1, 5, 6, 2), F4(M_ROAD, MF_WIND, 8, 9, 10, 11),
    F4(M_ROAD, MF_WIND, 12, 15, 14, 13), F4(M_ROAD, MF_WIND, 8, 11, 15, 12), F4(M_ROAD, MF_WIND, 9, 13, 14, 10),
    F4(M_STEEL, MF_WIND, 16, 17, 18, 19), F4(M_STEEL, MF_WIND, 20, 23, 22, 21),
    F4(M_CONCRETE, MF_WIND, 19, 18, 22, 23), F4(M_STEEL, MF_WIND, 16, 19, 23, 20),
    F4(M_STEEL, MF_WIND, 17, 21, 22, 18),
};
/* pump: 26 corners, 11 faces, radius 700 */
static const MVert pump_v[] = {
    {64, 150, -40}, {64, 190, -40}, {64, 190, 40}, {64, 150, 40}, {60, 0, -70}, {60, 0, 70}, {60, 230, 70},
    {60, 230, -70}, {-60, 230, -70}, {-60, 230, 70}, {-60, 0, -70}, {-60, 0, 70}, {55, 0, 90}, {55, 0, 300},
    {55, 150, 300}, {55, 150, 90}, {-55, 150, 90}, {-55, 150, 300}, {-55, 0, 90}, {-55, 0, 300}, {60, 6, -14},
    {300, 6, -14}, {300, 6, 14}, {60, 6, 14}, {620, 6, 70}, {620, 6, 98},
};
static const MFace pump_f[] = {
    /* the gauge (on the front) */
    F4(M_TEAL, MF_GLOW | MF_WIND, 0, 1, 2, 3),
    /* the cabinet */
    F4(M_KERB, MF_BACK | MF_WIND, 4, 7, 6, 5), F4(M_CONCRETE, MF_WIND, 8, 9, 6, 7), F4(M_KERB, MF_WIND, 10, 8, 7, 4),
    F4(M_KERB, MF_WIND, 11, 5, 6, 9),
    /* the tank */
    F4(M_CREAM, MF_WIND, 12, 15, 14, 13), F4(M_CREAM, MF_WIND, 16, 17, 14, 15), F4(M_CREAM, MF_WIND, 18, 16, 15, 12),
    F4(M_CREAM, MF_WIND, 19, 13, 14, 17),
    /* the hose: along the floor */
    F4(M_GLOW, MF_WIND, 20, 23, 22, 21), F4(M_GLOW, MF_WIND, 21, 22, 25, 24),
};
/* case: 16 corners, 7 faces, radius 200 */
static const MVert case_v[] = {
    {-100, 55, 62}, {100, 55, 62}, {100, 85, 62}, {-100, 85, 62}, {-100, 55, -62}, {100, 55, -62}, {100, 85, -62},
    {-100, 85, -62}, {-100, 0, -60}, {-100, 0, 60}, {-100, 140, 60}, {-100, 140, -60}, {100, 0, -60}, {100, 0, 60},
    {100, 140, 60}, {100, 140, -60},
};
static const MFace case_f[] = {
    /* its band (round the two long sides) */
    F4(M_GLOW, MF_WIND, 0, 1, 2, 3), F4(M_GLOW, MF_WIND, 4, 7, 6, 5),
    /* the case */
    F4(M_CONCRETE, MF_WIND, 8, 9, 10, 11), F4(M_CONCRETE, MF_WIND, 12, 15, 14, 13),
    F4(M_KERB, MF_WIND, 11, 10, 14, 15), F4(M_CONCRETE, MF_BACK | MF_WIND, 8, 11, 15, 12),
    F4(M_CONCRETE, MF_BACK | MF_WIND, 9, 13, 14, 10),
};

/* ---- end of the station */

/* The ring around the hub, built at start-up: 8 sides (the outer wall hull, the windows of the inner wall lit orange,
   the roof and the floor orange) and 4 box spokes from the tower's roof (a ridge on top). Over the deck and the bay's
   mouth: from in front, a little above or below, the lit mouth shows under it. Inside Payback (RAM is short) that
   start-up ran at build time, on this computer (tools/mkconst.py, the host build marked NORMALS_HOST): the
   ring's and the race gate's corners and faces are ROM const there, bit for bit what the code gives. */
#define RING_N 8
#define RING_RO ST_RING_RO         /* its outer wall's corners, from the middle (physics.h has the sizes: it is solid) */
#define RING_RI ST_RING_RI         /* its inner wall's */
#define RING_Y0 ST_RING_Y0         /* its floor */
#define RING_Y1 ST_RING_Y1         /* its roof */
#define RING_NV (RING_N * 4 + 24)
#define RING_NF (RING_N * 4 + 12)
#if defined(MERGE) && !defined(NORMALS_HOST)
#define CONST_TABLES
extern const MVert gen_ring_v[RING_NV], gen_gate_v[16];
extern const MFace gen_ring_f[RING_NF], gen_gate_f[8];
#define ring_v gen_ring_v
#define ring_f gen_ring_f
#define gate_v gen_gate_v
#define gate_f gen_gate_f
#else
#ifdef NORMALS_HOST
#define HOST_VISIBLE               /* (the dump program reads them) */
#else
#define HOST_VISIBLE static
#endif
HOST_VISIBLE MVert ring_v[RING_NV] EWRAM_BSS;
HOST_VISIBLE MFace ring_f[RING_NF] EWRAM_BSS;
#endif

/* An asteroid: a lumpy octahedron, radius 256. */
static const MVert rock_v[] = {
    {0, 256, 30}, {0, -230, -20}, {250, 10, 40}, {-260, -20, 10}, {30, 20, 250}, {-10, 40, -240},
    {150, 160, 150}, {-150, -140, -160},
};
static const MFace rock_f[] = {
    F3(M_STEEL, 0, 0, 2, 6), F3(M_CONCRETE, 0, 6, 2, 4), F3(M_STEEL, 0, 0, 6, 4), F3(M_BRICK, 0, 0, 5, 2),
    F3(M_STEEL, 0, 0, 3, 5), F3(M_CONCRETE, 0, 0, 4, 3), F3(M_STEEL, 0, 1, 2, 5), F3(M_BRICK, 0, 1, 7, 3),
    F3(M_CONCRETE, 0, 1, 5, 7), F3(M_STEEL, 0, 7, 5, 3), F3(M_BRICK, 0, 1, 4, 2), F3(M_STEEL, 0, 1, 3, 4),
};

/* A person: legs and body in their clothes' colour (M_CAR, painted per person) and a head. */
static const MVert ped_v[] = {
    {-34, 0, -20}, {34, 0, -20}, {34, 0, 20}, {-34, 0, 20},
    {-34, 180, -20}, {34, 180, -20}, {34, 180, 20}, {-34, 180, 20},
    {-18, 180, -18}, {18, 180, -18}, {18, 180, 18}, {-18, 180, 18},
    {-18, 228, -18}, {18, 228, -18}, {18, 228, 18}, {-18, 228, 18},
};
static const MFace ped_f[] = {
    F4(M_CAR, 0, 0, 1, 5, 4), F4(M_CAR, 0, 1, 2, 6, 5), F4(M_CAR, 0, 2, 3, 7, 6), F4(M_CAR, 0, 3, 0, 4, 7),
    F4(M_CAR, 0, 4, 5, 6, 7),
    F4(M_CREAM, 0, 8, 9, 13, 12), F4(M_CREAM, 0, 9, 10, 14, 13), F4(M_CREAM, 0, 10, 11, 15, 14),
    F4(M_CREAM, 0, 11, 8, 12, 15), F4(M_ROAD, 0, 12, 13, 14, 15),
};

/* A helicopter: cabin, tail boom and a two-blade rotor. */
static const MVert heli_v[] = {
    {-90, 0, -150}, {90, 0, -150}, {90, 0, 170}, {-90, 0, 170},
    {-90, 150, -120}, {90, 150, -120}, {90, 150, 110}, {-90, 150, 110},
    {0, 110, -140}, {0, 120, -480}, {0, 60, -140}, {0, 230, -500},
    {-30, 170, -30}, {30, 170, -30}, {30, 170, 30}, {-30, 170, 30},
    {-20, 172, -520}, {20, 172, -520}, {20, 172, 520}, {-20, 172, 520},
    {-520, 174, -20}, {520, 174, -20}, {520, 174, 20}, {-520, 174, 20},
    {-60, 90, 172}, {60, 90, 172}, {60, 140, 112}, {-60, 140, 112},
};
static const MFace heli_f[] = {
    F4(M_CAR, 0, 0, 1, 5, 4), F4(M_CAR, 0, 1, 2, 6, 5), F4(M_CAR, 0, 3, 0, 4, 7), F4(M_CAR, 0, 4, 5, 6, 7),
    F4(M_STEEL, 0, 0, 3, 2, 1), F4(M_CAR, 0, 2, 3, 7, 6), F4(M_GLASS, MF_TWO, 24, 25, 26, 27),
    F3(M_CAR, MF_TWO, 8, 9, 10), F3(M_CAR, MF_TWO, 8, 11, 9),
    F4(M_STEEL, MF_TWO, 12, 13, 14, 15), F4(M_ROAD, MF_TWO, 16, 17, 18, 19), F4(M_ROAD, MF_TWO, 20, 21, 22, 23),
};

/* A pirate raider: a dark dart with forward-swept blades and red fins. */
static const MVert raider_v[] = {
    {0, 0, 330}, {-70, 30, -170}, {70, 30, -170}, {0, -50, -170}, {0, 75, -120},
    {-50, 0, 40}, {-60, 0, -130}, {-400, -30, -260}, {50, 0, 40}, {60, 0, -130}, {400, -30, -260},
    {-400, -30, -260}, {-390, 90, -310}, {-380, -30, -170}, {400, -30, -260}, {390, 90, -310}, {380, -30, -170},
};
static const MFace raider_f[] = {
    F3(M_BRICK, 0, 0, 1, 4), F3(M_BRICK, 0, 0, 4, 2), F3(M_ROAD, 0, 0, 2, 3), F3(M_ROAD, 0, 0, 3, 1),
    F3(M_BRICK, 0, 1, 4, 2), F3(M_GLOW, MF_GLOW, 1, 2, 3),
    F3(M_ROAD, MF_TWO, 5, 6, 7), F3(M_ROAD, MF_TWO, 8, 9, 10),
    F3(M_STUNT, MF_TWO, 11, 12, 13), F3(M_STUNT, MF_TWO, 14, 15, 16),
};

/* The pirate carrier: a long armoured wedge with a bridge tower and two engines. */
static const MVert carrier_v[] = {
    {0, 0, 1700}, {0, 460, -500}, {-880, 0, -500}, {880, 0, -500}, {0, -320, -500},
    {-620, 260, -1400}, {620, 260, -1400}, {720, -220, -1400}, {-720, -220, -1400},
    {-130, 400, -800}, {130, 400, -800}, {0, 760, -1050},
    {-560, -120, -1404}, {-180, -120, -1404}, {-180, 120, -1404}, {-560, 120, -1404},
    {180, -120, -1404}, {560, -120, -1404}, {560, 120, -1404}, {180, 120, -1404},
};
static const MFace carrier_f[] = {
    F3(M_ROAD, 0, 0, 1, 2), F3(M_ROAD, 0, 0, 3, 1), F3(M_BRICK, 0, 0, 2, 4), F3(M_BRICK, 0, 0, 4, 3),
    F3(M_ROAD, 0, 1, 6, 5), F3(M_BRICK, 0, 1, 5, 2), F3(M_ROAD, 0, 2, 5, 8), F3(M_STEEL, 0, 2, 8, 4),
    F3(M_STEEL, 0, 4, 8, 7), F3(M_STEEL, 0, 4, 7, 3), F3(M_ROAD, 0, 3, 7, 6), F3(M_BRICK, 0, 3, 6, 1),
    F4(M_STEEL, 0, 5, 6, 7, 8),
    F3(M_STUNT, MF_TWO, 9, 10, 11), F3(M_GLOW, MF_TWO | MF_GLOW, 9, 11, 10),
    F4(M_GLOW, MF_GLOW, 12, 13, 14, 15), F4(M_GLOW, MF_GLOW, 16, 17, 18, 19),
};

/* a cargo pod: a striped canister */
static const MVert pod_v[] = {{0, 150, 0}, {0, -150, 0}, {120, 0, 0}, {-120, 0, 0}, {0, 0, 120}, {0, 0, -120}};
static const MFace pod_f[] = {
    F3(M_ACCENT, 0, 0, 2, 4), F3(M_STEEL, 0, 0, 4, 3), F3(M_ACCENT, 0, 0, 3, 5), F3(M_STEEL, 0, 0, 5, 2),
    F3(M_STEEL, 0, 1, 4, 2), F3(M_ACCENT, 0, 1, 3, 4), F3(M_STEEL, 0, 1, 5, 3), F3(M_ACCENT, 0, 1, 2, 5),
};

/* a fox medal: a gold coin, spinning */
#define HEXR(r, z) {0, r, z}, {(r) * 87 / 100, (r) / 2, z}, {(r) * 87 / 100, -(r) / 2, z}, \
                   {0, -(r), z}, {-(r) * 87 / 100, -(r) / 2, z}, {-(r) * 87 / 100, (r) / 2, z}
static const MVert medal_v[] = {HEXR(200, 0), HEXR(120, 14), HEXR(120, -14)};
static const MFace medal_f[] = {
    F6(M_ACCENT, MF_TWO | MF_GLOW, 0, 1, 2, 3, 4, 5), F6(M_GLOW, MF_TWO | MF_GLOW, 6, 7, 8, 9, 10, 11),
    F6(M_GLOW, MF_TWO | MF_GLOW, 12, 13, 14, 15, 16, 17),
};

/* a crate */
static const MVert crate_v[] = {
    {-110, 0, -110}, {110, 0, -110}, {110, 0, 110}, {-110, 0, 110},
    {-110, 220, -110}, {110, 220, -110}, {110, 220, 110}, {-110, 220, 110},
};
static const MFace crate_f[] = {
    F4(M_BRICK, 0, 4, 5, 6, 7), F4(M_CREAM, 0, 0, 1, 5, 4), F4(M_BRICK, 0, 1, 2, 6, 5),
    F4(M_CREAM, 0, 2, 3, 7, 6), F4(M_BRICK, 0, 3, 0, 4, 7),
};

/* a race gate: an eight-sided ring facing along z, in the paint of model_body */
#ifndef CONST_TABLES
HOST_VISIBLE MVert gate_v[16] EWRAM_BSS;
HOST_VISIBLE MFace gate_f[8] EWRAM_BSS;
#endif

/* a marker (marker.c): a ring on the ground (a coloured hexagon with a dark one in it, as decals) and a long diamond turning a cell over it,
   one model so it costs one placement */
#define PY 14
#define GY 1100
static const MVert beacon_v[] = {
    {-620, PY, 0}, {-310, PY, 537}, {310, PY, 537}, {620, PY, 0}, {310, PY, -537}, {-310, PY, -537},
    {-400, PY, 0}, {-200, PY, 346}, {200, PY, 346}, {400, PY, 0}, {200, PY, -346}, {-200, PY, -346},
    {0, GY + 440, 0}, {0, GY - 440, 0}, {250, GY, 0}, {0, GY, 250}, {-250, GY, 0}, {0, GY, -250},
};
static const MFace beacon_f[] = {
    F6(M_CAR, MF_TWO | MF_GLOW | MF_BACK, 0, 1, 2, 3, 4, 5), F6(M_ROAD, MF_TWO | MF_GLOW | MF_BACK, 6, 7, 8, 9, 10, 11),
    F3(M_CAR, 0, 12, 15, 14), F3(M_CAR, 0, 12, 16, 15), F3(M_CAR, 0, 12, 17, 16), F3(M_CAR, 0, 12, 14, 17),
    F3(M_CAR, 0, 13, 14, 15), F3(M_CAR, 0, 13, 15, 16), F3(M_CAR, 0, 13, 16, 17), F3(M_CAR, 0, 13, 17, 14),
};

/* an explosion's fireball (an octahedron of fire, scaled as it grows) */
static const MVert boom_v[] = {{0, 256, 0}, {0, -256, 0}, {256, 0, 0}, {-256, 0, 0}, {0, 0, 256}, {0, 0, -256}};
static const MFace boom_f[] = {
    F3(M_GLOW, MF_GLOW, 0, 2, 4), F3(M_ACCENT, MF_GLOW, 0, 4, 3), F3(M_GLOW, MF_GLOW, 0, 3, 5),
    F3(M_ACCENT, MF_GLOW, 0, 5, 2), F3(M_ACCENT, MF_GLOW, 1, 4, 2), F3(M_GLOW, MF_GLOW, 1, 3, 4),
    F3(M_ACCENT, MF_GLOW, 1, 5, 3), F3(M_GLOW, MF_GLOW, 1, 2, 5),
};

#if defined(MERGE) && !defined(NORMALS_HOST)
/* inside Payback, RAM is short: the normals were worked out at build time (tools/mkconst.py) */
extern const N3 gen_nbuf[];
#include "constlen.h"
#define nbuf ((N3 *)gen_nbuf)
#define model_init(md)
#else
static N3 nbuf[360] EWRAM_BSS;
#endif
#if defined(MERGE) && !defined(NORMALS_HOST)
/* the models too are ROM const: each one's normals are the next N(faces) of gen_nbuf, in this order (tests/s2/models.py
   compares them with what start-up built in RAM) */
enum {
    O_CAR, O_ARWING = O_CAR + N(car_f), O_HUB = O_ARWING + N(arwing_f), O_RING = O_HUB + N(hub_f),
    O_ROCK = O_RING + RING_NF, O_PED = O_ROCK + N(rock_f), O_HELI = O_PED + N(ped_f), O_BAY = O_HELI + N(heli_f),
    O_RAIDER = O_BAY + N(bay_f), O_CARRIER = O_RAIDER + N(raider_f), O_POD = O_CARRIER + N(carrier_f),
    O_MEDAL = O_POD + N(pod_f), O_CRATE = O_MEDAL + N(medal_f), O_GATE = O_CRATE + N(crate_f), O_BEACON = O_GATE + 8,
    O_BOOM = O_BEACON + N(beacon_f), O_HUBN = O_BOOM + N(boom_f), O_HUBD = O_HUBN + N(hubn_f), O_TOWER = O_HUBD + N(hubd_f),
    O_TOWERD = O_TOWER + N(tower_f), O_MAST = O_TOWERD + N(towerd_f), O_RINGD = O_MAST + N(mast_f),
    O_KEEL = O_RINGD + N(ringd_f), O_BAYW = O_KEEL + N(keel_f), O_BAYF = O_BAYW + N(bayw_f), O_CART = O_BAYF + N(bayf_f),
    O_PUMP = O_CART + N(cart_f), O_CASE = O_PUMP + N(pump_f)
};
_Static_assert(O_CASE + N(case_f) == GEN_NBUF_N, "models.c's list and tools/mkconst.py's differ in length");
#define MODEL(m, v, nv, f, nf, r, o) const Model m = {v, f, nv, nf, r, nbuf + (o)}
MODEL(mdl_car, car_v, N(car_v), car_f, N(car_f), 300, O_CAR);
MODEL(mdl_arwing, arwing_v, N(arwing_v), arwing_f, N(arwing_f), 450, O_ARWING);
MODEL(mdl_hub, hub_v, N(hub_v), hub_f, N(hub_f), 3600, O_HUB);
MODEL(mdl_ring, ring_v, RING_NV, ring_f, RING_NF, 6700, O_RING);
MODEL(mdl_rock, rock_v, N(rock_v), rock_f, N(rock_f), 270, O_ROCK);
MODEL(mdl_ped, ped_v, N(ped_v), ped_f, N(ped_f), 130, O_PED);
MODEL(mdl_heli, heli_v, N(heli_v), heli_f, N(heli_f), 560, O_HELI);
MODEL(mdl_bay, bay_v, N(bay_v), bay_f, N(bay_f), 2100, O_BAY);
MODEL(mdl_raider, raider_v, N(raider_v), raider_f, N(raider_f), 420, O_RAIDER);
MODEL(mdl_carrier, carrier_v, N(carrier_v), carrier_f, N(carrier_f), 1800, O_CARRIER);
MODEL(mdl_pod, pod_v, N(pod_v), pod_f, N(pod_f), 160, O_POD);
MODEL(mdl_medal, medal_v, N(medal_v), medal_f, N(medal_f), 210, O_MEDAL);
MODEL(mdl_crate, crate_v, N(crate_v), crate_f, N(crate_f), 170, O_CRATE);
MODEL(mdl_gate, gate_v, 16, gate_f, 8, 710, O_GATE);
MODEL(mdl_beacon, beacon_v, N(beacon_v), beacon_f, N(beacon_f), 1700, O_BEACON);
MODEL(mdl_boom, boom_v, N(boom_v), boom_f, N(boom_f), 260, O_BOOM);
MODEL(mdl_hubn, hubn_v, N(hubn_v), hubn_f, N(hubn_f), 3600, O_HUBN);
MODEL(mdl_hubd, hubd_v, N(hubd_v), hubd_f, N(hubd_f), 3600, O_HUBD);
MODEL(mdl_tower, tower_v, N(tower_v), tower_f, N(tower_f), 1600, O_TOWER);
MODEL(mdl_towerd, towerd_v, N(towerd_v), towerd_f, N(towerd_f), 1600, O_TOWERD);
MODEL(mdl_mast, mast_v, N(mast_v), mast_f, N(mast_f), 2500, O_MAST);
MODEL(mdl_ringd, ringd_v, N(ringd_v), ringd_f, N(ringd_f), 6700, O_RINGD);
MODEL(mdl_keel, keel_v, N(keel_v), keel_f, N(keel_f), 1900, O_KEEL);
MODEL(mdl_bayw, bayw_v, N(bayw_v), bayw_f, N(bayw_f), 2100, O_BAYW);
MODEL(mdl_bayf, bayf_v, N(bayf_v), bayf_f, N(bayf_f), 1900, O_BAYF);
MODEL(mdl_cart, cart_v, N(cart_v), cart_f, N(cart_f), 150, O_CART);
MODEL(mdl_pump, pump_v, N(pump_v), pump_f, N(pump_f), 700, O_PUMP);
MODEL(mdl_case, case_v, N(case_v), case_f, N(case_f), 200, O_CASE);
void models_init(void) {}
#else
Model mdl_car, mdl_arwing, mdl_hub, mdl_ring, mdl_rock, mdl_ped, mdl_heli;
Model mdl_bay, mdl_raider, mdl_carrier, mdl_pod, mdl_medal, mdl_crate, mdl_gate, mdl_beacon, mdl_boom;
Model mdl_hubn, mdl_hubd, mdl_tower, mdl_towerd, mdl_mast, mdl_ringd, mdl_keel, mdl_bayw, mdl_bayf, mdl_cart, mdl_pump, mdl_case;

static void setup(Model *md, const MVert *v, int nv, const MFace *f, int nf, int radius, N3 **nb)
{
    md->v = v;
    md->nv = nv;
    md->f = f;
    md->nf = nf;
    md->radius = radius;
    md->normal = *nb;
    *nb += nf;
    model_init(md);
}

#ifndef CONST_TABLES
static void tables_init(void)
{
    /* corners: the outer wall's top and bottom, the inner wall's top and bottom (8 each), then the spokes (6 each) */
    for (int i = 0; i < RING_N; i++) {
        s32 a = i * 65536 / RING_N + 4096, c = fcos(a), s = fsin(a);
        ring_v[i] = (MVert){(s16)((RING_RO * s) >> 14), RING_Y1, (s16)((RING_RO * c) >> 14)};
        ring_v[RING_N + i] = (MVert){(s16)((RING_RO * s) >> 14), RING_Y0, (s16)((RING_RO * c) >> 14)};
        ring_v[2 * RING_N + i] = (MVert){(s16)((RING_RI * s) >> 14), RING_Y1, (s16)((RING_RI * c) >> 14)};
        ring_v[3 * RING_N + i] = (MVert){(s16)((RING_RI * s) >> 14), RING_Y0, (s16)((RING_RI * c) >> 14)};
    }
    int nf = 0;
    for (int i = 0; i < RING_N; i++) {
        int j = (i + 1) % RING_N, ot = 0, ob = RING_N, it = 2 * RING_N, ib = 3 * RING_N;
        /* (the outer wall carries mdl_ringd's windows: sorted by its farthest corner) */
        ring_f[nf++] = (MFace)F4(M_SHIP, MF_BACK | MF_WIND, ot + i, ob + i, ob + j, ot + j);
        ring_f[nf++] = (MFace)F4(M_GLOW, MF_GLOW | MF_WIND, it + i, it + j, ib + j, ib + i);      /* the windows */
        ring_f[nf++] = (MFace)F4(M_GLOW, MF_WIND, ot + i, ot + j, it + j, it + i);
        ring_f[nf++] = (MFace)F4(M_GLOW, MF_WIND, ob + i, ib + i, ib + j, ob + j);
    }
    /* the spokes: from the tower's roof (over its middle, as they turn) down to the inner wall, a ridge along the top */
    int nv = 4 * RING_N;
    for (int k = 0; k < 4; k++) {
        s32 a = k * 16384, c = fcos(a), s = fsin(a);
        static const s16 at[6][3] = {          /* (from the middle, across, up) */
            {ST_SPOKE_R0, -ST_SPOKE_W, ST_SPOKE_Y0}, {ST_SPOKE_R0, ST_SPOKE_W, ST_SPOKE_Y0}, {RING_RI, ST_SPOKE_W, ST_SPOKE_Y1},
            {RING_RI, -ST_SPOKE_W, ST_SPOKE_Y1}, {ST_SPOKE_R0, 0, ST_SPOKE_Y0 + ST_SPOKE_H}, {RING_RI, 0, ST_SPOKE_Y1 + ST_SPOKE_H},
        };
        for (int n = 0; n < 6; n++)
            ring_v[nv + n] = (MVert){(s16)((s * at[n][0] + c * at[n][1]) >> 14), at[n][2],
                                     (s16)((c * at[n][0] - s * at[n][1]) >> 14)};
        ring_f[nf++] = (MFace)F4(M_STEEL, MF_WIND, nv, nv + 1, nv + 2, nv + 3);
        ring_f[nf++] = (MFace)F4(M_SHIP, MF_WIND, nv + 1, nv + 4, nv + 5, nv + 2);
        ring_f[nf++] = (MFace)F4(M_SHIP, MF_WIND, nv, nv + 3, nv + 5, nv + 4);
        nv += 6;
    }
    for (int i = 0; i < 8; i++) {
        s32 a = i * 8192, c = fcos(a), s = fsin(a);
        gate_v[i] = (MVert){(s16)((700 * s) >> 14), (s16)((700 * c) >> 14), 0};
        gate_v[8 + i] = (MVert){(s16)((560 * s) >> 14), (s16)((560 * c) >> 14), 0};
        int j = (i + 1) & 7;
        gate_f[i] = (MFace)F4(M_CAR, MF_TWO | MF_GLOW, i, j, 8 + j, 8 + i);
    }
}
#endif

void models_init(void)
{
#ifndef CONST_TABLES
    tables_init();
#endif
    N3 *nb = nbuf;
    setup(&mdl_car, car_v, sizeof car_v / sizeof car_v[0], car_f, sizeof car_f / sizeof car_f[0], 300, &nb);
    setup(&mdl_arwing, arwing_v, sizeof arwing_v / sizeof arwing_v[0], arwing_f, sizeof arwing_f / sizeof arwing_f[0], 450, &nb);
    setup(&mdl_hub, hub_v, N(hub_v), hub_f, N(hub_f), 3600, &nb);
    setup(&mdl_ring, ring_v, RING_NV, ring_f, RING_NF, 6700, &nb);
    setup(&mdl_rock, rock_v, sizeof rock_v / sizeof rock_v[0], rock_f, sizeof rock_f / sizeof rock_f[0], 270, &nb);
    setup(&mdl_ped, ped_v, sizeof ped_v / sizeof ped_v[0], ped_f, sizeof ped_f / sizeof ped_f[0], 130, &nb);
    setup(&mdl_heli, heli_v, sizeof heli_v / sizeof heli_v[0], heli_f, sizeof heli_f / sizeof heli_f[0], 560, &nb);
    setup(&mdl_bay, bay_v, N(bay_v), bay_f, N(bay_f), 2100, &nb);
    setup(&mdl_raider, raider_v, N(raider_v), raider_f, N(raider_f), 420, &nb);
    setup(&mdl_carrier, carrier_v, N(carrier_v), carrier_f, N(carrier_f), 1800, &nb);
    setup(&mdl_pod, pod_v, N(pod_v), pod_f, N(pod_f), 160, &nb);
    setup(&mdl_medal, medal_v, N(medal_v), medal_f, N(medal_f), 210, &nb);
    setup(&mdl_crate, crate_v, N(crate_v), crate_f, N(crate_f), 170, &nb);
    setup(&mdl_gate, gate_v, 16, gate_f, 8, 710, &nb);
    setup(&mdl_beacon, beacon_v, N(beacon_v), beacon_f, N(beacon_f), 1700, &nb);
    setup(&mdl_boom, boom_v, N(boom_v), boom_f, N(boom_f), 260, &nb);
    setup(&mdl_hubn, hubn_v, N(hubn_v), hubn_f, N(hubn_f), 3600, &nb);
    setup(&mdl_hubd, hubd_v, N(hubd_v), hubd_f, N(hubd_f), 3600, &nb);
    setup(&mdl_tower, tower_v, N(tower_v), tower_f, N(tower_f), 1600, &nb);
    setup(&mdl_towerd, towerd_v, N(towerd_v), towerd_f, N(towerd_f), 1600, &nb);
    setup(&mdl_mast, mast_v, N(mast_v), mast_f, N(mast_f), 2500, &nb);
    setup(&mdl_ringd, ringd_v, N(ringd_v), ringd_f, N(ringd_f), 6700, &nb);
    setup(&mdl_keel, keel_v, N(keel_v), keel_f, N(keel_f), 1900, &nb);
    setup(&mdl_bayw, bayw_v, N(bayw_v), bayw_f, N(bayw_f), 2100, &nb);
    setup(&mdl_bayf, bayf_v, N(bayf_v), bayf_f, N(bayf_f), 1900, &nb);
    setup(&mdl_cart, cart_v, N(cart_v), cart_f, N(cart_f), 150, &nb);
    setup(&mdl_pump, pump_v, N(pump_v), pump_f, N(pump_f), 700, &nb);
    setup(&mdl_case, case_v, N(case_v), case_f, N(case_f), 200, &nb);
}
#endif
