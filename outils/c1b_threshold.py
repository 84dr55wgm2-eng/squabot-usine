"""Estimate break-even under balanced scenes from measured run and critical-lane durations."""
import argparse
import json
from math import ceil, isfinite

def crossover(n, slow, fast, slow_total, fast_total, slow_critical, fast_critical):
    values = (slow_total, fast_total, slow_critical, fast_critical)
    if not 1 <= slow < fast <= n or not all(isfinite(v) and v >= 0 for v in values):
        raise ValueError("invalid measurements")
    if slow_critical > slow_total or fast_critical > fast_total:
        raise ValueError("critical-lane duration above total")
    saved = ceil(n / slow) - ceil(n / fast)
    if saved <= 0:
        return None
    overhead_delta = (fast_total - fast_critical) - (slow_total - slow_critical)
    return {"overhead_delta_s": round(overhead_delta, 3),
            "scene_equivalents_saved": saved,
            "per_scene_break_even_s": round(max(0, overhead_delta / saved), 3)}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("scenes", type=int)
    p.add_argument("slow", type=int)
    p.add_argument("fast", type=int)
    for name in ("slow_total", "fast_total", "slow_critical", "fast_critical"):
        p.add_argument(name, type=float)
    args = p.parse_args()
    print(json.dumps(crossover(args.scenes, args.slow, args.fast, args.slow_total,
                              args.fast_total, args.slow_critical, args.fast_critical)))

if __name__ == "__main__":
    main()
