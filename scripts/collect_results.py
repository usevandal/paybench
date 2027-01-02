"""Copy what a result needs out of a Harbor jobs folder into `results/`.

    python scripts/collect_results.py <jobs dir> results/<name> [--transcripts]

For each trial: the grade and the call log as the company wrote them, and a trimmed
`result.json` (task, agent, model, tokens, cost, times, and the error if the run broke). With
`--transcripts`, also the agent's transcript, gzipped. Machine paths and Harbor's full config
are left out, and anything shaped like a key or token is replaced before a file is written.
`make_tables.py` reads the copy.

Transcripts are not committed: git ignores them. After collecting, `python scripts/transcripts.py
pack <dir>` writes one archive per run and lists it in `results/transcripts.json`, and the
archives are uploaded to the `transcripts` release.
"""

import gzip
import json
import re
import sys
from pathlib import Path

KEEP = ("task_name", "trial_name", "task_checksum", "agent_info", "agent_result", "started_at", "finished_at")
SECRET = re.compile(
    r"sk-ant-[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|AKIA[0-9A-Z]{16}"
    r"|xox[abp]-[A-Za-z0-9-]{10,}|Bearer\s+[A-Za-z0-9._-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----"
)
HOME = re.compile(r"/(?:Users|home)/[^/\s\"']+")


def scrub(text: str) -> str:
    return HOME.sub("~", SECRET.sub("[removed]", text))


def copy(jobs: Path, to: Path, transcripts: bool = False) -> int:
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
        (out / "result.json").write_text(scrub(json.dumps(slim, indent=2)) + "\n")
        for name in ("grade.json", "calls.json"):
            src = result.parent / "artifacts" / "out" / name
            if src.exists():
                (out / "artifacts" / "out" / name).write_text(scrub(src.read_text()))
        src = result.parent / "agent" / "transcript.jsonl"
        if transcripts and src.exists():
            # mtime=0 so the same transcript always makes the same bytes
            with (out / "transcript.jsonl.gz").open("wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as z:
                z.write(scrub(src.read_text()).encode())
        n += 1
    return n


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--transcripts"]
    jobs, to = Path(args[0]), Path(args[1])
    print(f"{copy(jobs, to, '--transcripts' in sys.argv)} trials copied to {to}")


if __name__ == "__main__":
    main()
