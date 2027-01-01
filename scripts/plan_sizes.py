"""Can the engine build, and prove fair, plans larger than level 6? No model calls.

    cd engine && uv run python ../scripts/plan_sizes.py ../results/dev/sizes/build-times.json
    cd engine && uv run python ../scripts/plan_sizes.py --tasks ../tasks-break 24 9000 9001 9002

The second form writes Harbor task folders for plans of one size into a folder git ignores, so
a model can be run on them: `PAYBENCH_TASKS=tasks-break scripts/run_arm.sh ... payment-plan`.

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


def plan(size: int, seed: int) -> Plan:
    return Plan(size, tuple((name, i % 2 == 0) for i, name in enumerate(PLAN_TRAPS)), seed)


def write_tasks(where: Path, size: int, seeds: list[int]) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import sync_tasks

    entries = []
    for seed in seeds:
        task = plan(size, seed)
        proof = prove(task)
        assert proof["careful"]["passed"] and not any(g["passed"] for g in proof["forgets"].values()), task.id
        entries.append(sync_tasks.env_entry(task.id))
    for e in entries:
        sync_tasks.render(e, where / e.folder)
        print(e.folder, e.id)
    (where / "INDEX.md").write_text(sync_tasks.index(entries))


def main() -> None:
    if sys.argv[1] == "--tasks":
        return write_tasks(Path(sys.argv[2]), int(sys.argv[3]), [int(s) for s in sys.argv[4:]])
    out = []
    for size in SIZES:
        for seed in SEEDS:
            task = plan(size, seed)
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
