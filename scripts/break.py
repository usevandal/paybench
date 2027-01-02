"""Find the smallest payment plan a model gets wrong.

    python scripts/break.py --model claude-haiku-5-5 --arm tools-only --out results/dev/<name>

This is Angad Singh Arora's `vandal-env break`, moved onto the Harbor tasks. The search is his:
climb the plan levels until the model gets a plan wrong on most tries, then take that plan apart
one step at a time (drop one trap, or cut the vendors by a third) for as long as it still fails.
Steps whose remaining traps no longer matter are left out, by his `bites`.

What differs is how a try is run: as a Harbor trial of a task folder generated for it under
`tasks-break/` (ignored by git), with paybench's agent in the chosen arm. A try that broke
(timeout, API error) is not a wrong answer and is not counted; if every try of a step broke,
the step is treated as not failed. A try is wrong when the plan it leaves is not the cheapest
one (`passed` is false), as in his.

`--budget` stops the search before a round that could take the spend past it, using the dearest
try seen so far (or `--per-try` before any has run) as the estimate for each try in the round.
"""

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "engine"))

from vandal.env.planning import plan_level
from vandal.env.solve import bites

TOP = 6
WORK = ROOT / "tasks-break"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def usable(task) -> bool:
    try:
        return bites(task)
    except ValueError:
        return False


def smaller(day) -> list[tuple[str, object]]:
    """Every way to make the day one step smaller."""
    round_ = []
    for name, _ in day.traps:
        fewer = tuple(p for p in day.traps if p[0] != name)
        round_.append((f"without {name}", replace(day, traps=fewer)))
    if day.size > 3:
        size = max(3, day.size * 2 // 3)
        round_.append((f"{size} vendors", replace(day, size=size)))
    return [(step, task) for step, task in round_ if usable(task)]


class Search:
    def __init__(self, ns):
        self.ns, self.out = ns, Path(ns.out)
        self.sync, self.collect = load("sync_tasks"), load("collect_results")
        self.log, self.spent, self.dearest, self.round = [], 0.0, ns.per_try, 0
        self.smallest, self.stopped = None, None

    def attempt(self, round_: list[tuple[str, object]]) -> list[tuple[int, int]] | None:
        """Run every day in the round at once. Returns (wrong, tries that counted) for each."""
        guess = len(round_) * self.ns.tries * self.dearest
        if self.spent + guess > self.ns.budget:
            self.stopped = f"budget: ${self.spent:.2f} spent, next round estimated at ${guess:.2f}"
            return None
        self.round += 1
        entries = [self.sync.env_entry(task.id) for _, task in round_]
        if WORK.exists():
            shutil.rmtree(WORK)
        for e in entries:
            self.sync.render(e, WORK / e.folder)
        (WORK / "INDEX.md").write_text(self.sync.index(entries))
        jobs = WORK / "jobs"
        env = {"PAYBENCH_TASKS": str(WORK), "N": str(self.ns.parallel), "ATTEMPTS": str(self.ns.tries)}
        command = [str(ROOT / "scripts" / "run_arm.sh"), self.ns.arm, self.ns.model, str(jobs), *(e.folder for e in entries)]
        subprocess.run(command, env={**os.environ, **env}, check=True, stdout=subprocess.DEVNULL)
        found = {e.folder: [] for e in entries}
        for result in jobs.rglob("result.json"):
            r = json.loads(result.read_text())
            if "agent_result" not in r:
                continue
            cost = (r.get("agent_result") or {}).get("cost_usd") or 0.0
            self.spent += cost
            self.dearest = max(self.dearest, cost)
            grade = result.parent / "artifacts" / "out" / "grade.json"
            if grade.exists() and not r.get("exception_info"):
                found[r["trial_name"].split("__")[0]].append(json.loads(grade.read_text()))
        self.collect.copy(jobs, self.out / f"round-{self.round:02d}")
        counts = []
        for (step, task), e in zip(round_, entries, strict=True):
            grades = found[e.folder]
            wrong = sum(not g["passed"] for g in grades)
            counts.append((wrong, len(grades)))
            self.log.append({
                "round": self.round, "step": step, "task": task.id, "wrong": wrong, "counted": len(grades),
                "tries": self.ns.tries, "scores": [g["score"] for g in grades], "failures": [g["failures"] for g in grades],
            })  # fmt: skip
            print(f"{step:<20} {wrong}/{len(grades)} wrong  {task.id}", flush=True)
        self.save()
        return counts

    def save(self) -> None:
        self.out.mkdir(parents=True, exist_ok=True)
        text = json.dumps({
            "model": self.ns.model, "arm": self.ns.arm, "seed": self.ns.seed, "tries": self.ns.tries,
            "steps": self.log, "smallest": self.smallest, "stopped": self.stopped, "cost_usd": round(self.spent, 4),
        }, indent=2)  # fmt: skip
        (self.out / "search.json").write_text(text + "\n")

    def run(self) -> None:
        day = None
        for n in range(self.ns.start, TOP + 1):
            task = plan_level(n, self.ns.seed)
            counts = self.attempt([(f"level {n}", task)])
            if counts is None:
                break
            wrong, counted = counts[0]
            if counted and wrong * 2 > counted:
                day, self.smallest = task, task.id
                break
        while day and not self.stopped:
            round_ = smaller(day)
            counts = self.attempt(round_) if round_ else []
            if counts is None:
                break
            failing = [(wrong / counted, i) for i, (wrong, counted) in enumerate(counts) if counted and wrong * 2 > counted]
            if not failing:
                break
            day = round_[max(failing)[1]][1]
            self.smallest = day.id
        self.save()
        if WORK.exists():
            shutil.rmtree(WORK)
        if self.stopped:
            print(f"Stopped ({self.stopped}). Smallest so far: {self.smallest}")
        else:
            print(f"Smallest day that breaks {self.ns.model}: {self.smallest}" if self.smallest else "Not broken.")
        print(f"Cost: ${self.spent:.2f}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", required=True)
    p.add_argument("--arm", choices=("tools-only", "shell"), default="tools-only")
    p.add_argument("--out", required=True)
    p.add_argument("--start", type=int, default=1)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--tries", type=int, default=3)
    p.add_argument("--parallel", type=int, default=4)
    p.add_argument("--budget", type=float, required=True, help="dollars this search may spend")
    p.add_argument("--per-try", type=float, default=0.15, help="first estimate of one try's cost")
    Search(p.parse_args()).run()


if __name__ == "__main__":
    main()
