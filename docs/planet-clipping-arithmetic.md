# Lossless planet clipping arithmetic

The terrain horizon fix preserved footprints that intersect the horizon even
when all their corners are outside it. Its new intersections used `fdiv` for
each 12-bit interpolation fraction. The renderer already calculated the same
exact fraction for view clipping, using a reciprocal table and correction on
GBA. Terrain now shares that helper as `r_cut12`.

This change preserves the footprint, interpolation rounding, projection,
submission order, colours, vertex counts, horizon distance and detail settings.
It adds no mutable global or frame scratch storage. It does not address the
remaining visual coarseness of terrain viewed from above.

## Target implementations

| Target and caller | Before | After |
| --- | --- | --- |
| GBA terrain horizon intersection | Signed division through `fdiv` and the BIOS | Existing exact reciprocal helper in IWRAM |
| GBA view and sky clipping | Exact reciprocal helper in IWRAM | Same arithmetic and compiled helper size, exposed under a shared name |
| Native PS1 terrain horizon intersection | Signed hardware division through `fdiv` | Unsigned hardware division through the shared helper |
| Native PS1 view and sky clipping | Reciprocal normalization, multiplication and correction | Unsigned hardware division under the existing `PS1` conditional |

The PS1 specialization is ordinary native integer arithmetic. The GBA keeps its
existing reciprocal implementation; the optimization does not alter hardware
timing settings or remove rendered content.

## Exactness and bounds

The public helper requires `0 <= n <= d < 2^19` and `d != 0`, and returns the
integer quotient `(n << 12) / d`. Both zero and one endpoint fractions are
valid: `n == 0` returns zero and `n == d` returns 4096.

Terrain and ordinary polygon clipping repeatedly shift the signed plane
distances until each absolute value is at most 262143. The fast large-polygon
cutter scales their absolute-value mask instead; an odd negative distance may
round to -262144 while the positive distance becomes 262143. Its largest
possible sum is therefore 524287, still below `2^19`. The explicit regression
case `n = 262144, d = 524287` covers that distinction. A crossing always retains
at least one negative distance, so arithmetic right shifts cannot reduce its
denominator to zero.

At these bounds, the shifted numerator is less than `2^31`. The GBA estimate
uses the existing 64-bit multiply, followed by exact integer corrections; its
bounded quotient and correction products fit 32 bits. Native PS1 division has
the same nonnegative quotient. Neither path changes how signed endpoints are
normalized or how coordinates are interpolated afterward.

The old private helper's comment allowed `d < 2^20`, which was wider than its
callers' actual range. The shared declaration documents the proven caller
range instead.

## Verification

Run the focused, ROM-free regression tests from the repository root:

```sh
python -m unittest discover -s stuntfox/tests/build -p 'test_clip_fraction.py' -v
python -m unittest discover -s stuntfox/tests/build -p 'test_planet_*.py' -v
```

`test_clip_fraction.py` links the production renderer as a separate translation
unit and checks 8,915,964 quotients per platform path against independent
64-bit integer division. Coverage includes exhaustive small denominators,
every legal denominator at endpoint and midpoint boundaries, and deterministic
varied plane-distance pairs. The same arithmetic cases were also run under
undefined-behaviour sanitization.

The terrain tests run both target branches. They retain the existing enclosing,
intersecting, wholly outside, interior fast-path and conservative horizon
rounding cases. A new ordered geometry hash covers every polygon colour,
vertex count and projected coordinate in the existing 300-view fixture.
Its output remains 9.63 polygons per view on average, 24 at peak, and 1,116
peak pool bytes. A private independent 8,192-view position/attitude sweep also
matched the baseline's ordered output exactly; it reached 42 polygons and
1,420 pool bytes without exceeding the existing bounds. The limb tests retain
their 4,096-angle visibility, winding and screen-bound checks.

The performance regression test was observed failing on the baseline with
11 generic division calls from 11 terrain cuts, then passing with exact
intersection coordinates and zero generic division calls.

## Bounded cost measurements

These measurements compare the baseline at `bab491d6` with this arithmetic
change. They are function and compiler measurements, not whole-game frame-rate
claims.

The 300-view synthetic terrain fixture made 8,286 terrain intersection calls
(27.62 per view) and 5,200 view-clipping fraction calls. A ROM-free mGBA 0.10.5
microbenchmark replayed those recorded terrain arguments with production ARM
compiler flags, Thumb call wrappers, the reciprocal table in ROM and the helper
in IWRAM. The original helper's 212 machine-code bytes matched the private
benchmark's helper exactly.

With `WAITCNT = 0x4317`, the terrain quotient path averaged 320.67 emulated
cycles through `fdiv`, versus 136.26 through the reciprocal helper: 57.5% less
for that operation, or 5,093.59 emulated cycles per fixture view. A second run
at the default wait-state setting also improved. The benchmark uses mGBA's
replacement BIOS; it is not Pizza Boy A or hardware acceptance. The GBA
renderer already used the reciprocal helper before this change, so its
existing quotient calls contribute **no additional GBA speed gain**.

On native MIPS-I, an isolated replay of the 5,200 renderer fractions executed
279,253 instructions in the old reciprocal helper and 26,000 in the direct
helper. These are retired-instruction counts, not clock cycles: integer
division has latency that the instruction counter does not model.

Clang 18's production ARM options left both complete object files' `llvm-size`
text, data and BSS totals unchanged. The GBA helper remains 212 bytes. Compiling
the actual shared sources for MIPS-I with the native headers and `-Oz` reduced
the helper from 272 to 20 bytes; the renderer object's text total decreased by
816 bytes and the planet object's by four bytes, with unchanged data/BSS.
These object measurements precede the PS1 guest-memory rewriting and final
link. The final platform build, placement checks, memory guard, emulator
regressions and flicker checks remain the integration gates.
