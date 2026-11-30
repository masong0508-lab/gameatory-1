# PS1 native ROM lookup lower bound

The stock PS1 profile of the `8d12771` runtime sampled 600 frames across
idle, walking, turning, and resumed play. Of 26 PC samples in
`sf_native_of`, 21 had a target below the first key in the 210-entry native
ROM table and took eight failed probes. Four were in-range misses and one was
a hit. No sampled target was above the last key. PC samples measure time spent
in the routine and can overrepresent long misses. The lookup guard builds
on the compact-provenance follow-up at `98d711f`.

- After clearing the guest instruction-state bit, return a miss when the
  generated ROM table is nonempty and the key is below its first entry. The
  generator's sorted table and the existing binary search handle the rest.
- Preserve the separate IWRAM lookup and freshness rules and the original
  Payback hot, stub, cold, and interpreter fallbacks. Keep the 48-page cache,
  12,288-byte PS1 stack, linker limits, and generated content.
- Check the production lookup against an independent reference on empty,
  singleton, and multi-entry tables with both state bits. Include the first
  and last keys, keys on either side, and gaps. Confirm that changing the
  comparison to `<=` fails the test. Refresh the source manifest, run the
  ROM-free gates, and compare code, initialized data, and BSS with the
  LLVM 18 MIPS-I runtime flags.
- Build fresh PS1 media with matched guest inputs. To accept a speed gain,
  compare native flips per second and frame intervals in paired cold boots at
  the same stationary pose, map, heading, camera, and start clock, at stock
  and 400% CPU. Keep PC sampling off for throughput runs. Use guest ticks,
  changed frames and cache/CD counters to check comparability, and replay
  movement, pause/resume and vehicle transitions for regressions. A gain
  within repeat variability is inconclusive.
