"""Summarise Harbor job folders: score, pass rate and cost by track and level.

    python scripts/summarise_runs.py <jobs dir> [<jobs dir> ...]
    python scripts/summarise_runs.py --merge <jobs dir> <jobs dir>   # one table for all of them

With --merge, a trial whose model was cut off by the output cap (`stop_reason: max_tokens`) is
left out, since its rerun is in the other folder.

Each trial's grade comes from its `artifacts/out/grade.json`, its cost from Harbor's
`result.json`. A trial with no grade (the run broke) is counted as broken, not as a wrong answer.
"""

import json
import sys
from collections import defaultdict
from pathlib import Path


def trials(jobs: Path):
    for result in sorted(jobs.rglob("result.json")):
        r = json.loads(result.read_text())
        if "agent_result" not in r:  # the job's own summary
            continue
        grade = result.parent / "artifacts" / "out" / "grade.json"
        g = json.loads(grade.read_text()) if grade.exists() else None
        yield r, g


def group(task: str) -> str:
    parts = task.split("/")
    if parts[0] == "plan":
        return f"plan, {parts[1]} vendors"
    return "/".join(parts[:2]) if len(parts) > 1 else task


def table(name: str, found: list) -> None:
    rows, broken, cost = defaultdict(list), 0, 0.0
    for r, g in found:
        cost += (r.get("agent_result") or {}).get("cost_usd") or 0.0
        if g is None or r.get("exception_info"):
            broken += 1
            continue
        rows[group(g["task"])].append(g)
    print(f"\n{name}\n")
    print("| Group | Trials | Passed | Mean score | Mean calls |")
    print("| --- | --- | --- | --- | --- |")
    every = []
    for label, gs in sorted(rows.items(), key=lambda kv: (len(kv[0]), kv[0])):
        every += gs
        score = sum(g["score"] for g in gs) / len(gs)
        calls = sum(g["calls"] for g in gs) / len(gs)
        print(f"| {label} | {len(gs)} | {sum(g['passed'] for g in gs)} | {score:.2f} | {calls:.0f} |")
    if every:
        total = sum(g["score"] for g in every)
        print(f"| all | {len(every)} | {sum(g['passed'] for g in every)} | {total / len(every):.2f} | |")
        print(f"\nBroken trials, not scored: {broken}. With them counted as 0: {total / (len(every) + broken):.2f}")
    print(f"Cost: ${cost:.2f}")


def cut(r: dict) -> bool:
    return ((r.get("agent_result") or {}).get("metadata") or {}).get("stop_reason") == "max_tokens"


def main() -> None:
    args = sys.argv[1:]
    if args and args[0] == "--merge":
        found = [(r, g) for jobs in args[1:] for r, g in trials(Path(jobs)) if not cut(r)]
        table(" + ".join(args[1:]), found)
        return
    for jobs in args:
        table(jobs, list(trials(Path(jobs))))


if __name__ == "__main__":
    main()
