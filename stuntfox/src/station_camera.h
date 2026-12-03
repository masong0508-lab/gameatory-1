/* Exact fixed-point bases for the two settled station camera pitches.
   Retain the general normalization during dialogue and camera glides. */
#ifndef STATION_CAMERA_H
#define STATION_CAMERA_H
#include "fx.h"
static inline void st_camera_basis(M3 *m, s32 dy, s32 dz)
{
    if (dz == 1100 && (dy == -155 || dy == -280)) {
        const s32 up = dy == -155 ? 16225 : 15878;
        const s32 tilt = dy == -155 ? 2286 : 4041;
        m->r = v3(ONE, 0, 0);
        m->u = v3(0, up, tilt);
        m->f = v3(0, -tilt, up);
    } else {
        m->f = v3(0, dy, dz);
        m->u = v3(0, ONE, 0);
        morth(m);
    }
}
#endif
