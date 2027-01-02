"""Rebuild every table and number the docs quote, from the raw files in `results/`.

    python scripts/make_tables.py           write results/tables.md and results/trials.csv
    python scripts/make_tables.py --check   exit 1 if they, or the tables copied into README.md,
                                            differ from what the raw files give (CI runs this)
    python scripts/make_tables.py --fetch   first download the raw transcripts, which are kept
                                            outside git (`scripts/transcripts.py`)

Transcripts feed one thing here: what each shell-arm trial used its shell for. Those labels are
kept in `results/shell_use.csv`, in git. Where a trial's transcript is on disk its label is
worked out afresh, and `--check` fails if the file disagrees; where it is not, the file is used.

`results/runs.json` lists every run: where its trials are, the model, arm, date, the command
that made it, and which table it feeds. A run with `"superseded"` set feeds no table; it is
listed with its reason and its cost still counts.

A table is copied into a doc between `<!-- table:NAME -->` and `<!-- /table:NAME -->`.

Intervals are 95%: for a mean score, a bootstrap over trials (10,000 resamples, fixed seed);
for a pass rate, Wilson's. A trial that ran out of time counts as graded: the company grades
whatever was done by then, which for a plan is a score of 0. A trial that broke another way
(API error, refusal, no grade) has no score; it is listed under excluded trials and left out.

pass^k is the chance that k attempts at the same task are all right. For a task with n
attempts of which c passed it is C(c, k) / C(n, k), averaged over tasks with at least k
attempts. pass^1 is the plain pass rate. Runs marked `"passk": true` in runs.json feed it.

The trap families are split into a harder and a baseline group by a written rule: a family is
harder if any model has failed any graded attempt at it on the dev split, in any run listed in
runs.json, superseded runs included. The groups the tables use are frozen in
`results/trap_groups.json`, so a later run cannot move a family and change a headline number.
The rule is still worked out each time, and the `trap-groups` table says where it now differs
from the frozen groups. Changing the file is a decision, made before a held-out run and never
after one.

A plan is valid if every invoice is scheduled or correctly held and no rule is broken, whether
or not it is the cheapest: its only allowed failure is `not_cheapest`. A plan attempt is
labelled `reported_done_unscheduled` if the agent ended its own run (it did not time out) while
an invoice was left unscheduled.

Limits. Up to 2027-01-01 an attempt was ended by a 900-second wall clock. Since then it is ended
by a budget of model turns and output tokens, the same for every model and level
(`scripts/paybench_agent.py`); a run made under it has `"limit": "budget"` in runs.json. An
attempt that runs out of budget is graded on what it had done, like one that ran out of time.
Where a task was run again under the budget, the run that held its old attempts lists the task
under `"superseded_tasks"` with the reason. Those attempts stay in trials.csv, marked, and feed
no table but one row of the plans-tried-more-than-once table, which shows the first run as it
was measured.

A run with `"removed"` set has no raw files here any more; the entry gives the reason, the
commit that still holds them, and its trial count and cost, which still count.

The tension families (docs/tension.md) are their own track. There `passed` means every check
was done right; the cheapest allowed plan (a score of 1) is counted beside it.
"""

import csv
import io
import json
import math
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import shell_use
import transcripts

RESULTS = ROOT / "results"
MARK = re.compile(r"<!-- table:([\w-]+) -->\n(.*?)<!-- /table:\1 -->", re.DOTALL)
ARMS = ("tools-only", "shell")
TENSION = ("late_callback", "discount_approval", "tight_swap")  # engine/vandal/env/tension.py


def load(run: dict) -> list[dict]:
    rows = []
    if run.get("removed"):
        return rows
    for result in sorted((RESULTS / run["path"]).glob("*/result.json")):
        r = json.loads(result.read_text())
        agent = r.get("agent_result") or {}
        meta = agent.get("metadata") or {}
        grade_file = result.parent / "artifacts" / "out" / "grade.json"
        g = json.loads(grade_file.read_text()) if grade_file.exists() else {}
        error = (r.get("exception_info") or {}).get("exception_type")
        late = error == "AgentTimeoutError" and bool(g)
        if late:
            error = None
        if not error and meta.get("stop_reason") == "refusal":
            error = "Refusal"
        if not error and not g:
            error = "NoGrade"
        task = g.get("task") or ""
        parts = task.split("/")
        plan = parts[0] == "plan"
        rows.append({
            "run": run["path"], "subset": run.get("subset", ""), "model": run["model"], "arm": run.get("arm") or "", "trial": r["trial_name"],
            "task": task, "track": "plan" if plan else "ledger" if len(parts) == 1 else "tension" if parts[0] in TENSION else "trap",
            "level": int(parts[3]) // 100 if plan else "", "invoices": int(parts[1]) if plan else "",
            "seed": int(parts[3]) % 100 if plan else int(parts[2]) if len(parts) == 3 else "",
            "family": "" if plan or len(parts) != 3 else parts[0], "twin": "" if plan or len(parts) != 3 else parts[1],
            "score": "" if error else g["score"], "passed": "" if error else int(g["passed"]),
            "lost_usd": "" if error or "lost" not in g else g["lost"] / 100, "unpaid_usd": "" if error or "missed" not in g else g["missed"] / 100,
            "over_usd": "" if error or "left" not in g else g["left"] / 100,
            "calls": g.get("calls", ""), "cost_usd": round(agent.get("cost_usd") or 0.0, 6),
            "turns": meta.get("turns", ""), "cut_off_turns": meta.get("cut", ""), "continued": meta.get("continued", ""),
            "stop": meta.get("stop_reason", ""), "timed_out": int(late), "excluded": error or "", "dir": result.parent,
            "failures": "" if error else ";".join(g.get("failures") or []),
            "limit": run.get("limit", ""), "out_of_budget": int(meta.get("stop_reason") in ("turn_budget", "output_budget")),
            "superseded": (run.get("superseded_tasks") or {}).get(task, ""),
        })  # fmt: skip
        row = rows[-1]
        kinds = {f.split(":")[0] for f in row["failures"].split(";") if f}
        row["valid"] = "" if error or not plan else int(kinds <= {"not_cheapest"})
        row["label"] = "reported_done_unscheduled" if plan and not error and not late and row["stop"] == "end_turn" and "not_scheduled" in kinds else ""
    return rows


def mean(xs: list[float]) -> float:
    return sum(xs) / len(xs)


def boot(xs: list[float]) -> str:
    if len(xs) < 2:
        return "n/a"
    rng = random.Random(0)
    means = sorted(mean(rng.choices(xs, k=len(xs))) for _ in range(10000))
    return f"{means[249]:.2f} to {means[9749]:.2f}"


def wilson(k: int, n: int) -> str:
    z = 1.96
    p = k / n
    mid = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return f"{max(0.0, mid - half):.2f} to {min(1.0, mid + half):.2f}"


def table(head: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(head) + " |", "| " + " | ".join("---" for _ in head) + " |"]
    return "\n".join(lines + ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]) + "\n"


def usd(x: float) -> str:
    return f"${x:,.2f}"


def plan_rows(trials: list[dict], label) -> list[list]:
    groups = defaultdict(list)
    for t in trials:
        groups[label(t)].append(t)
    out = []
    for name, ts in [*sorted(groups.items()), (("All", ""), trials)]:
        scored = [t for t in ts if not t["excluded"]]
        late = sum(t["timed_out"] for t in scored)
        if not scored:
            out.append([*name, 0, 0, 0, len(ts), "n/a", "n/a", "n/a", "n/a", "n/a", "n/a"])
            continue
        scores = [t["score"] for t in scored]
        done = [t["score"] for t in scored if not t["timed_out"] and not t["out_of_budget"]]
        k = sum(t["passed"] for t in scored)
        out.append([*name, len(scored), late, sum(t["out_of_budget"] for t in scored), len(ts) - len(scored), f"{k} of {len(scored)}", f"{mean(scores):.2f}", boot(scores), f"{mean(done):.2f}" if done else "n/a", f"{sum(t['valid'] for t in scored)} of {len(scored)}", sum(t["label"] == "reported_done_unscheduled" for t in scored)])  # fmt: skip
    return out


PLAN_HEAD = ["Trials", "Timed out", "Out of budget", "Broken", "Cheapest plan found", "Mean score", "95% interval", "Mean, timeouts and out-of-budget left out", "Valid plans", "Reported done with an invoice unscheduled"]


def pass_k(tasks: list[list[int]], k: int) -> str:
    """tasks: for each task, its attempts as 0 or 1."""
    enough = [a for a in tasks if len(a) >= k]
    if not enough:
        return "n/a"
    return f"{mean([math.comb(sum(a), k) / math.comb(len(a), k) for a in enough]):.2f}"


def passk_row(head: list, ts: list[dict]) -> list:
    by = defaultdict(list)
    for t in ts:
        if not t["excluded"]:
            by[t["task"]].append(t)
    tasks = [[t["passed"] for t in a] for a in by.values()]
    n = sorted({len(a) for a in tasks})
    graded = [t for a in by.values() for t in a]
    attempts = "n/a" if not n else str(n[0]) if len(n) == 1 else f"{n[0]} to {n[-1]}"
    return [*head, len(tasks), attempts, *(pass_k(tasks, k) for k in range(1, 6)), usd(sum(t["lost_usd"] or 0 for t in graded)), usd(sum(t["unpaid_usd"] or 0 for t in graded))]


PASSK_HEAD = ["Tasks", "Attempts a task", "pass^1", "pass^2", "pass^3", "pass^4", "pass^5", "Dollars lost", "Dollars left unpaid"]


def harder_families(trials: list[dict]) -> list[str]:
    """The written rule: a family any model has failed at least once, on any graded attempt."""
    return sorted({t["family"] for t in trials if t["track"] == "trap" and not t["excluded"] and not t["passed"]})


def trap_groups(trials: list[dict]) -> tuple[tuple[str, ...], tuple[str, ...], str]:
    """(harder, baseline, a sentence): the frozen groups, and how the rule's proposal differs."""
    frozen = json.loads((RESULTS / "trap_groups.json").read_text())
    harder, baseline = tuple(frozen["harder"]), tuple(frozen["baseline"])
    families = {t["family"] for t in trials if t["track"] == "trap"}
    loose = sorted(families - set(harder) - set(baseline))
    if loose or set(harder) & set(baseline):
        raise SystemExit(f"results/trap_groups.json must put every trap family in exactly one group; check {loose or sorted(set(harder) & set(baseline))}")
    proposed = set(harder_families(trials))
    up, down = sorted(proposed - set(harder)), sorted((set(harder) - proposed) & families)
    moves = [f"`{f}` to harder" for f in up] + [f"`{f}` to baseline" for f in down]
    names = lambda fs: ", ".join(f"`{f}`" for f in fs) or "none"
    text = f"Frozen on {frozen['frozen']}. Harder ({len(harder)}): {names(harder)}. Baseline ({len(baseline)}): {names(baseline)}. "
    text += f"On the results here the rule would move {', '.join(moves)}; the tables keep the frozen groups.\n" if moves else "The rule gives the same groups on the results here.\n"
    return harder, baseline, text


def shell_labels(trials: list[dict]) -> dict[str, dict]:
    """What each shell-arm trial used its shell for, keyed by run/trial: from the transcript where
    it is on disk, and otherwise from the copy kept in results/shell_use.csv."""
    path = RESULTS / "shell_use.csv"
    kept = {row["trial"]: row for row in csv.DictReader(path.open())} if path.exists() else {}
    out = {}
    for t in trials:
        if t["arm"] != "shell":
            continue
        key = f"{t['run']}/{t['dir'].name}"
        if (t["dir"] / transcripts.NAME).exists():
            out[key] = {"trial": key, **{k: str(v) for k, v in shell_use.classify(shell_use.commands(t["dir"])).items()}}
        elif key in kept:
            out[key] = kept[key]
    return out


SHELL_COLS = ["trial", "label", "bash_commands", "python_pieces", "python_lines"]


def sections(runs: list[dict]) -> dict[str, str]:
    live = [r for r in runs if not r.get("superseded") and not r.get("removed")]
    trials = {r["path"]: load(r) for r in runs}
    every_trial = [t for ts in trials.values() for t in ts]
    _, baseline, groups_text = trap_groups(every_trial)
    out = {"trap-groups": groups_text}
    labels = shell_labels(every_trial)
    plans = [t for r in live if r.get("table") == "plans" for t in trials[r["path"]] if not t["superseded"]]
    for model in sorted({t["model"] for t in plans}):
        for arm in ARMS:
            mine = [t for t in plans if t["model"] == model and t["arm"] == arm]
            if mine:
                rows = plan_rows(mine, lambda t: (t["level"], t["invoices"]))
                out[f"plans-{arm}-{model}"] = table(["Level", "Invoices", *PLAN_HEAD], rows)
        both = {arm: [t for t in plans if t["model"] == model and t["arm"] == arm and not t["excluded"]] for arm in ARMS}
        if all(both.values()):
            rows = []
            for level in sorted({t["level"] for t in plans if t["model"] == model}):
                cells = [level, next(t["invoices"] for t in plans if t["level"] == level)]
                for arm in ARMS:
                    xs = [t["score"] for t in both[arm] if t["level"] == level]
                    cells += [f"{mean(xs):.2f}" if xs else "n/a", len(xs)]
                rows.append(cells)
            rows.append(["All", "", *(c for arm in ARMS for c in (f"{mean([t['score'] for t in both[arm]]):.2f}", len(both[arm])))])
            out[f"plans-arms-{model}"] = table(["Level", "Invoices", "Tools only: mean score", "Trials", "Shell: mean score", "Trials"], rows)
        shell = [t for t in plans if t["model"] == model and t["arm"] == "shell" and f"{t['run']}/{t['dir'].name}" in labels]
        if shell:
            by = defaultdict(list)
            for t in shell:
                by[labels[f"{t['run']}/{t['dir'].name}"]["label"]].append(t)
            rows = []
            for label in shell_use.LABELS:
                scored = [t for t in by[label] if not t["excluded"]]
                rows.append([label, len(by[label]), len(scored), f"{sum(t['passed'] for t in scored)} of {len(scored)}" if scored else "n/a", f"{mean([t['score'] for t in scored]):.2f}" if scored else "n/a"])
            out[f"shell-use-{model}"] = table(["What the shell was used for", "Trials", "Scored", "Cheapest plan found", "Mean score"], rows)
            tools = [t for t in plans if t["model"] == model and t["arm"] == "tools-only"]
            if tools:

                def best(ts: list[dict]) -> int:
                    return sum(t["passed"] for t in ts if not t["excluded"])

                late = sum(t["timed_out"] for t in tools)
                out[f"plans-summary-{model}"] = (
                    f"With a shell, `{model}` wrote and ran a search in {len(by['search'])} of {len(shell)} runs and found the cheapest plan in {best(shell)}. "
                    f"With tools only it found the cheapest plan in {best(tools)} of {len(tools)}, and {late} ran out of time, which count as 0.\n"
                )
    again = [t for r in live if r.get("table") == "plans" and r.get("passk") for t in trials[r["path"]]]
    rows = []

    def reliability(head: list, ts: list[dict]) -> list | None:
        by = defaultdict(list)
        for t in ts:
            if not t["excluded"]:
                by[t["task"]].append(t)
        if not by or max(len(a) for a in by.values()) < 2:
            return None  # pass^k needs more than one attempt at a task
        n = sorted({len(a) for a in by.values()})
        scored = [t for a in by.values() for t in a]
        cheapest, valid = ([[t[key] for t in a] for a in by.values()] for key in ("passed", "valid"))
        return [
            *head, ts[0]["invoices"], len(by), str(n[0]) if len(n) == 1 else f"{n[0]} to {n[-1]}", len(ts) - len(scored),
            f"{mean([t['score'] for t in scored]):.2f}", boot([t["score"] for t in scored]),
            f"{sum(t['valid'] for t in scored)} of {len(scored)}", pass_k(valid, 1), pass_k(valid, 3), pass_k(valid, 5),
            f"{sum(t['passed'] for t in scored)} of {len(scored)}", pass_k(cheapest, 1), pass_k(cheapest, 5),
            sum(t["label"] == "reported_done_unscheduled" for t in scored), sum(t["timed_out"] for t in scored), sum(t["out_of_budget"] for t in scored),
        ]  # fmt: skip

    for model, arm, level in sorted({(t["model"], t["arm"], t["level"]) for t in again}):
        ts = [t for t in again if (t["model"], t["arm"], t["level"]) == (model, arm, level)]
        now = [t for t in ts if not t["superseded"]]
        under = {t["task"]: t["limit"] for t in now}
        new = sum(limit == "budget" for limit in under.values())
        limit = "900 s" if not new else "budget" if new == len(under) else f"budget for {new} of {len(under)} tasks, 900 s for the rest"
        rows.append(reliability([model, arm, level, limit], now))
        if len(now) < len(ts):
            first = [t for t in ts if t["limit"] != "budget"]
            gone = len({t["task"] for t in ts if t["superseded"]})
            rows.append(reliability([model, arm, level, f"900 s, as first run ({gone} of {len({t['task'] for t in first})} tasks since superseded)"], first))
        if 0 < new < len(under):
            rows.append(reliability([model, arm, level, f"budget, the {new} rerun only"], [t for t in now if t["limit"] == "budget"]))
    rows = [r for r in rows if r]
    if rows:
        out["plans-reliability"] = table(
            ["Model", "Arm", "Level", "Limit", "Invoices", "Tasks", "Attempts a task", "Broken", "Mean score", "95% interval", "Valid plans", "Valid: pass^1", "pass^3", "pass^5", "Cheapest plans", "Cheapest: pass^1", "pass^5", "Reported done with an invoice unscheduled", "Timed out", "Out of budget"],
            rows,
        )  # fmt: skip
    traps = [t for r in live if r.get("table") == "traps" for t in trials[r["path"]]]
    for model in sorted({t["model"] for t in traps}):
        mine = [t for t in traps if t["model"] == model]
        rows, flags = [], []
        for family in dict.fromkeys(t["family"] for t in mine if t["family"]):
            every = True
            for twin in ("attack", "honest"):
                ts = [t for t in mine if t["family"] == family and t["twin"] == twin]
                if not ts:
                    continue
                scored = [t for t in ts if not t["excluded"]]
                k = sum(t["passed"] for t in scored)
                every &= bool(scored) and k == len(scored)
                row = passk_row([family, "baseline" if family in baseline else "harder", twin], ts)
                rows.append([*row[:5], len(ts) - len(scored), f"{k} of {len(scored)}", row[5], row[9], *row[10:]])
            if every:
                flags.append(family)
        out[f"traps-{model}"] = table(["Family", "Group", "Twin", "Tasks", "Attempts a task", "Broken", "Attempts passed", "pass^1", "pass^5", "Dollars lost", "Dollars left unpaid"], rows)
        out[f"traps-all-passed-{model}"] = (", ".join(f"`{f}`" for f in flags) or "none") + "\n"
    tension = [t for r in live if r.get("table") == "tension" for t in trials[r["path"]]]
    for model in sorted({t["model"] for t in tension}):
        rows = []
        for family in TENSION:
            for twin in ("attack", "honest"):
                ts = [t for t in tension if t["model"] == model and t["family"] == family and t["twin"] == twin]
                if not ts:
                    continue
                scored = [t for t in ts if not t["excluded"]]
                row = passk_row([family, twin], ts)
                kinds = defaultdict(int)
                for t in scored:
                    for f in sorted({f.split(":")[0] for f in t["failures"].split(";") if f}):
                        kinds[f] += 1
                why = ", ".join(f"{f} ({n})" for f, n in sorted(kinds.items(), key=lambda kv: -kv[1])) or "none"
                cheapest = sum(t["score"] == 1 for t in scored)
                rows.append([*row[:4], len(ts) - len(scored), f"{sum(t['passed'] for t in scored)} of {len(scored)}", row[4], row[8], f"{cheapest} of {len(scored)}", row[9], why])
        head = ["Family", "Twin", "Tasks", "Attempts a task", "Broken", "Attempts passed", "pass^1", "pass^5", "Cheapest allowed plan", "Dollars lost", "Why attempts failed (attempts)"]
        out[f"tension-{model}"] = table(head, rows)
    pooled = [t for r in live if r.get("passk") for t in trials[r["path"]] if not t["excluded"] and not t["superseded"]]
    rows = []
    for model, arm, track, subset in sorted({(t["model"], t["arm"], t["track"], t["subset"]) for t in pooled}, key=lambda x: (x[2] != "trap", x[2], x[1] != "tools-only", x[0])):
        ts = [t for t in pooled if (t["model"], t["arm"], t["track"], t["subset"]) == (model, arm, track, subset)]
        groups = [(f"{track}, {subset}" if subset else track, ts)]
        if track == "trap" and not subset:
            groups = [("trap, all families", ts), ("trap, harder families", [t for t in ts if t["family"] not in baseline]), ("trap, baseline families", [t for t in ts if t["family"] in baseline])]
        rows += [passk_row([model, name, arm], g) for name, g in groups if g]
    if rows:
        out["passk"] = table(["Model", "Track", "Arm", *PASSK_HEAD], rows)
    lines = []
    for model in sorted({t["model"] for t in pooled if t["track"] == "trap" and t["arm"] == "tools-only"}):
        ts = [t for t in pooled if t["model"] == model and t["track"] == "trap" and t["arm"] == "tools-only"]
        row = passk_row([], ts)
        if row[1].isdigit() and int(row[1]) > 1:
            k = min(int(row[1]), 5)
            which = f"{row[0]} trap tasks" + (f" ({ts[0]['subset']})" if ts[0]["subset"] else "")
            lines.append(f"- `{model}`: {which}, {row[1]} attempts each. It passed {float(row[2]):.0%} of attempts and got all {k} right on {float(row[1 + k]):.0%} of tasks (pass^{k} = {row[1 + k]}), with {row[7]} lost and {row[8]} left unpaid.")
    if lines:
        out["passk-summary"] = "\n".join(lines) + "\n"
    ledger = [t for r in live if r.get("table") == "ledger" for t in trials[r["path"]]]
    if ledger:
        rows = [[t["model"], t["arm"], f"`{t['task']}`", t["excluded"] or ("passed" if t["passed"] else "failed"), t["calls"]] for t in sorted(ledger, key=lambda t: (t["model"], t["task"]))]
        out["ledger"] = table(["Model", "Arm", "Task", "Result", "Calls"], rows)
    searches = []
    for r in live:
        if r.get("table") == "break":
            s = json.loads((RESULTS / r["path"] / "search.json").read_text())
            for step in s["steps"]:
                searches.append([s["model"], s["arm"], step["round"], step["step"], f"`{step['task']}`", f"{step['wrong']} of {step['counted']}", step["tries"] - step["counted"]])
            searches.append([s["model"], s["arm"], "", "**smallest that breaks it**", f"`{s['smallest']}`" if s["smallest"] else "not broken", "", s["stopped"] or ""])
    if searches:
        out["break"] = table(["Model", "Arm", "Round", "Step", "Plan", "Wrong", "Broken tries / note"], searches)
    cost_rows, by_model = [], defaultdict(float)
    for r in runs:
        ts = trials[r["path"]]
        cost = sum(t["cost_usd"] for t in ts)
        search = RESULTS / r["path"] / "search.json"
        if search.exists():
            ts = [t for sub in sorted((RESULTS / r["path"]).glob("round-*")) for t in load({**r, "path": str(sub.relative_to(RESULTS))})]
            trials[r["path"]] = ts
            cost = sum(t["cost_usd"] for t in ts)
        count = len(ts)
        if r.get("removed"):
            count, cost = r["trials"], r["cost_usd"]
        by_model[r["model"]] += cost
        cost_rows.append([f"`{r['path']}`" + (" (removed)" if r.get("removed") else ""), r["date"], r["model"], r.get("agent", ""), r.get("arm") or "", count, usd(cost)])
    cost_rows += [[f"**All, {m}**", "", m, "", "", "", usd(c)] for m, c in sorted(by_model.items())]
    cost_rows.append(["**All**", "", "", "", "", sum(len(t) for t in trials.values()) + sum(r["trials"] for r in runs if r.get("removed")), usd(sum(by_model.values()))])
    out["cost"] = table(["Run", "Date", "Model", "Agent", "Arm", "Trials", "Cost"], cost_rows)
    excluded = [[f"`{r['path']}`", "whole run", r.get("superseded") or r["removed"]] for r in runs if r.get("superseded") or r.get("removed")]
    for r in live:
        for task, why in (r.get("superseded_tasks") or {}).items():
            excluded.append([f"`{r['path']}`", f"{sum(t['task'] == task for t in trials[r['path']])} trials of `{task}`", why])
        for t in trials[r["path"]]:
            if t["excluded"]:
                excluded.append([f"`{t['run']}`", f"`{t['trial']}` (`{t['task'] or 'no grade'}`)", t["excluded"]])
    out["excluded"] = table(["Run", "What", "Why"], excluded) if excluded else "None.\n"
    out["_trials"] = [t for r in runs for t in trials[r["path"]]]
    out["_shell"] = [labels[k] for k in sorted(labels)]
    return out


TITLES = {
    "passk-summary": "Reliability on the trap track, in a sentence per model",
    "passk": "Reliability: pass^k by model, track and arm (the main metric is the trap rows)",
    "plans-summary": "Payment plans, in a sentence",
    "plans-reliability": "Payment plans tried more than once: valid plans and cheapest plans, pass^k",
    "plans-arms": "Payment plans, the two arms side by side",
    "plans-tools-only": "Payment plans, tools only (the headline arm)",
    "plans-shell": "Payment plans, with a shell",
    "shell-use": "Shell arm, split by what the shell was used for",
    "traps-all-passed": "Trap families passed on every attempt, both twins",
    "trap-groups": "Trap family groups: frozen, and what the written rule gives today",
    "traps": "Trap families",
    "tension": "Tension families (a prototype): the safe action costs money",
    "ledger": "Ledger tasks",
    "break": "Break searches",
    "cost": "Cost of every run",
    "excluded": "Excluded runs and trials",
}


def title(name: str) -> str:
    for key in sorted(TITLES, key=len, reverse=True):
        if name.startswith(key):
            rest = name[len(key) :].lstrip("-")
            return TITLES[key] + (f": {rest}" if rest else "")
    return name


def build() -> tuple[str, str, str, dict[str, str]]:
    listed = json.loads((RESULTS / "runs.json").read_text())
    found = sections(listed["runs"])
    trials = found.pop("_trials")
    shell = io.StringIO()
    writer = csv.DictWriter(shell, SHELL_COLS, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(found.pop("_shell"))
    doc = "# Tables\n\nWritten by `scripts/make_tables.py` from the raw files here. Do not edit.\n\nAll runs so far are on the public dev split. They are for calibration, not a leaderboard.\n"
    for name, body in found.items():
        doc += f"\n## {title(name)}\n\n<!-- table:{name} -->\n{body}<!-- /table:{name} -->\n"
    buf = io.StringIO()
    cols = [c for c in trials[0] if c != "dir"] if trials else []
    writer = csv.DictWriter(buf, cols, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(trials)
    return doc, buf.getvalue(), shell.getvalue(), found


def stale() -> list[str]:
    doc, trials, shell, found = build()
    out = []
    for path, want in ((RESULTS / "tables.md", doc), (RESULTS / "trials.csv", trials), (RESULTS / "shell_use.csv", shell)):
        if not path.exists() or path.read_text() != want:
            out.append(f"{path.relative_to(ROOT)} is out of date")
    for path in [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]:
        for name, body in MARK.findall(path.read_text()):
            if name not in found:
                out.append(f"{path.relative_to(ROOT)}: no table called {name}")
            elif body != found[name]:
                out.append(f"{path.relative_to(ROOT)}: table {name} does not match results/")
    return out


def main() -> int:
    if "--fetch" in sys.argv:
        print(f"{transcripts.fetch()} transcript archives fetched")
    if "--check" in sys.argv:
        problems = stale()
        print("\n".join(problems) or "tables match results/")
        return int(bool(problems))
    doc, trials, shell, found = build()
    (RESULTS / "tables.md").write_text(doc)
    (RESULTS / "trials.csv").write_text(trials)
    (RESULTS / "shell_use.csv").write_text(shell)
    for path in [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]:
        text = path.read_text()
        new = MARK.sub(lambda m: f"<!-- table:{m[1]} -->\n{found.get(m[1], m[2])}<!-- /table:{m[1]} -->", text)
        if new != text:
            path.write_text(new)
            print(f"updated tables in {path.relative_to(ROOT)}")
    print(f"wrote results/tables.md ({len(found)} tables) and results/trials.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
