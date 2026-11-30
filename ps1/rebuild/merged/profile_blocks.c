/* Coverage callback for the owner's original-game seed generation. */
#include <stdint.h>

#define RAM_BYTES 0x1000000u

static unsigned char boot[RAM_BYTES / 4], level[RAM_BYTES / 4];
static int record_boot, record_level;

void set_scenario(int has_level)
{
    record_boot = 1;
    record_level = has_level;
}

void blocks(void *uc, uint64_t address, uint32_t size, void *user)
{
    unsigned ram = address & 0x1fffffffu;
    if (ram >= RAM_BYTES || (ram & 3))
        return;
    if (record_boot)
        boot[ram / 4] = 1;
    if (record_level)
        level[ram / 4] = 1;
}

const unsigned char *trace(int is_level)
{
    return is_level ? level : boot;
}
