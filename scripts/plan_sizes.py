"""Can the engine build, and prove fair, plans larger than level 6? No model calls.

    cd engine && uv run python ../scripts/plan_sizes.py ../results/dev/sizes/build-times.json

For each size it builds two plans with all five traps (three live), on seeds outside every
split, and runs the proof: the careful worker passes and forgetting any live trap fails. The
seconds are this machine's and no test checks them.
"""

import json
import sys
import time
from pathlib import Path

from vandal.env.planning import PLAN_TRAPS, Plan
from vandal.env.solve import prove

SIZES = (18, 24, 30, 36)
SEEDS = (9000, 9001)


def main() -> None:
    out = []
    for size in SIZES:
        for seed in SEEDS:
            task = Plan(size, tuple((name, i % 2 == 0) for i, name in enumerate(PLAN_TRAPS)), seed)
            start = time.time()
            try:
                proof = prove(task)
                ok = proof["careful"]["passed"] and not any(g["passed"] for g in proof["forgets"].values())
                note = ""
            except (ValueError, IndexError) as e:
                ok, note = None, f"{type(e).__name__}: {str(e)[:80]}"
            row = {"size": size, "seed": seed, "fair_and_bites": ok, "seconds": round(time.time() - start, 1), "note": note}
            out.append(row)
            print(row, flush=True)
    Path(sys.argv[1]).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
