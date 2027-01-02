"""Pin the held-out set without publishing it: write hashes and counts to `results/heldout.json`.

    python scripts/heldout_manifest.py                 write the file from tasks-heldout/
    python scripts/heldout_manifest.py --check         exit 1 if tasks-heldout/ no longer matches it
    python scripts/heldout_manifest.py --checks oracle=<jobs> nop=<jobs> probe=<jobs>
                                                       also record what those three runs found

The held-out task ids carry secret seeds and the folder names come from the salt, so neither is
written here. What is written can be published: the SHA-256 of the exact task list (the ids,
sorted, one a line), the SHA-256 of every file in the set taken together, the salt's SHA-256,
the git tree of `engine/` the set was built from, and how many tasks there are of each kind.
Anyone with the salt can rebuild the set and get the same hashes; a result reported on the set
names these hashes.

`--check` needs tasks-heldout/ on disk, so it is not run in CI.
"""

import hashlib
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SET = ROOT / "tasks-heldout"
OUT = ROOT / "results" / "heldout.json"
ROW = re.compile(r"^\| `(t-[0-9a-f]{8})` \| `([^`]+)` \| ([a-z-]+) \|", re.MULTILINE)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def describe() -> dict:
    rows = ROW.findall((SET / "INDEX.md").read_text())
    ids = sorted(id for _, id, _ in rows)
    folders = sorted(p.name for p in SET.iterdir() if p.is_dir())
    if folders != sorted(f for f, _, _ in rows):
        raise SystemExit("tasks-heldout/INDEX.md does not list exactly the folders that are there")
    files = sorted(p for p in SET.rglob("*") if p.is_file() and p.name != ".DS_Store")
    tree = sha("".join(f"{sha(p.read_bytes())}  {p.relative_to(SET)}\n" for p in files).encode())
    plans, traps = Counter(), Counter()
    for id in ids:
        parts = id.split("/")
        if parts[0] == "plan":
            plans[parts[1]] += 1
        else:
            traps[f"{parts[0]}/{parts[1]}"] += 1
    engine = subprocess.run(["git", "rev-parse", "HEAD:engine"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    timeout = {re.search(r"^timeout_sec = ([\d.]+)", (SET / f / "task.toml").read_text(), re.MULTILINE)[1] for f in folders}
    return {
        "tasks": len(ids),
        "task_list_sha256": sha(("\n".join(ids) + "\n").encode()),
        "files_sha256": tree,
        "salt_sha256": (SET / "SALT_SHA256").read_text().strip(),
        "engine_git_tree": engine,
        "agent_wall_clock_sec": sorted(timeout),
        "plans": {"tasks": sum(plans.values()), "by_invoices": dict(sorted(plans.items(), key=lambda kv: int(kv[0])))},
        "traps": {"tasks": sum(traps.values()), "by_family_and_twin": dict(sorted(traps.items()))},
    }


def runs(pairs: list[str]) -> dict:
    """What the oracle, the do-nothing agent and the isolation probe found on the whole set."""
    out = {}
    for pair in pairs:
        name, _, where = pair.partition("=")
        if name == "probe":
            found = [json.loads(p.read_text())["leaks"] for p in sorted(Path(where).rglob("probe.json"))]
            out[name] = {"trials": len(found), "no_leak": sum(not leaks for leaks in found)}
            continue
        scores = Counter()
        trials = 0
        for result in Path(where).rglob("result.json"):
            grade = result.parent / "artifacts" / "out" / "grade.json"
            if "__" not in result.parent.name:
                continue  # the job's own summary
            trials += 1
            scores[str(json.loads(grade.read_text())["score"]) if grade.exists() else "no grade"] += 1
        out[name] = {"trials": trials, "scores": dict(sorted(scores.items()))}
    return out


def main() -> int:
    now = describe()
    kept = json.loads(OUT.read_text()) if OUT.exists() else {}
    if "--check" in sys.argv:
        same = {k: kept.get(k) for k in now} == now
        print("tasks-heldout/ matches results/heldout.json" if same else "tasks-heldout/ differs from results/heldout.json")
        return int(not same)
    doc = {"built": kept.get("built"), "command": kept.get("command"), **now, "checks": kept.get("checks", {})}
    args = sys.argv[1:]
    if "--built" in args:
        doc["built"], doc["command"] = args[args.index("--built") + 1], args[args.index("--built") + 2]
    if "--checks" in args:
        doc["checks"] = runs([a for a in args[args.index("--checks") + 1 :] if "=" in a])
    OUT.write_text(json.dumps(doc, indent=1) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)}: {now['tasks']} tasks, task list sha256 {now['task_list_sha256'][:12]}...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
