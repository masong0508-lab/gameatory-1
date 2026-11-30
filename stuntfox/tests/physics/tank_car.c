/* Use the merged car's real wheel mounts and hull. Supply the dimensions read
   from the tank descriptor by merge.c, on the synthetic bridge with no props. */
#define MERGE
#include "../../src/car.c"

void car_scale(u16 scale[3])
{
    scale[0] = 341;
    scale[1] = scale[2] = 326;
}

int prop_live(s32 x, s32 z) { return 1; }
