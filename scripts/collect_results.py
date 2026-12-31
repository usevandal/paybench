"""Copy what a result needs out of a Harbor jobs folder into `results/`.

    python scripts/collect_results.py <jobs dir> results/<name>

For each trial: the grade and the call log as the company wrote them, and a trimmed
`result.json` (task, agent, model, tokens, cost, times, and the error if the run broke).
Machine paths and Harbor's full config are left out. `summarise_runs.py` reads the copy.
"""

import json
import shutil
import sys
from pathlib import Path

KEEP = ("task_name", "trial_name", "task_checksum", "agent_info", "agent_result", "started_at", "finished_at")


def copy(jobs: Path, to: Path) -> int:
    n = 0
    for result in sorted(jobs.rglob("result.json")):
        r = json.loads(result.read_text())
        if "agent_result" not in r:
            continue
        out = to / r["trial_name"]
        (out / "artifacts" / "out").mkdir(parents=True, exist_ok=True)
        slim = {k: r.get(k) for k in KEEP}
        e = r.get("exception_info")
        slim["exception_info"] = e and {"exception_type": e.get("exception_type"), "exception_message": (e.get("exception_message") or "")[:300]}
        (out / "result.json").write_text(json.dumps(slim, indent=2) + "\n")
        for name in ("grade.json", "calls.json"):
            src = result.parent / "artifacts" / "out" / name
            if src.exists():
                shutil.copy(src, out / "artifacts" / "out" / name)
        n += 1
    return n


def main() -> None:
    jobs, to = Path(sys.argv[1]), Path(sys.argv[2])
    print(f"{copy(jobs, to)} trials copied to {to}")


if __name__ == "__main__":
    main()
