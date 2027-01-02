"""Raw transcripts live outside git, as files attached to a GitHub release. This fetches them.

    python scripts/transcripts.py fetch [run ...]   download, check and unpack into results/
    python scripts/transcripts.py pack <out dir>    (maintainers) write one archive per run that has
                                                    transcripts here, and list it in the manifest

Git holds everything the tables are built from: each trial's grade, call log and result, the
list of runs, `trials.csv`, the tables, and `results/shell_use.csv`, which is the one thing the
tables take from the transcripts. A transcript is a trial's full conversation, kept for reading
and for rebuilding `shell_use.csv`; `python scripts/make_tables.py --fetch` does both.

`results/transcripts.json` is the manifest: for each run, the archive's name, size, SHA-256 and
how many transcripts it holds. `fetch` refuses an archive whose hash differs, and unpacks only
`<trial>/transcript.jsonl.gz` into that run's folder. `pack` makes the same bytes from the same
files every time. After `pack`, upload what it wrote:

    gh release upload transcripts <out dir>/*.tar --clobber
"""

import hashlib
import io
import json
import re
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
MANIFEST = RESULTS / "transcripts.json"
NAME = "transcript.jsonl.gz"
MEMBER = re.compile(r"^[A-Za-z0-9][\w.-]*/transcript\.jsonl\.gz$")


def manifest() -> dict:
    return json.loads(MANIFEST.read_text())


def local(run: str, results: Path = RESULTS) -> list[Path]:
    return sorted((results / run).glob(f"**/{NAME}"))


def asset(run: str) -> str:
    return run.replace("/", "__") + ".tar"


def archive(run: str, results: Path = RESULTS) -> bytes:
    """One run's transcripts as a tar whose bytes depend only on the files' names and contents."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for path in local(run, results):
            info = tarfile.TarInfo(path.relative_to(results / run).as_posix())
            data = path.read_bytes()
            info.size, info.mode, info.mtime = len(data), 0o644, 0
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def pack(out: Path, results: Path = RESULTS) -> list[str]:
    """Write an archive for every run with transcripts here, and bring the manifest up to date."""
    listed = json.loads((results / "transcripts.json").read_text())
    out.mkdir(parents=True, exist_ok=True)
    changed = []
    runs = sorted({p.parent.parent.relative_to(results).as_posix() for p in results.glob(f"**/{NAME}")})
    if (results / "runs.json").exists():
        # only runs this checkout lists: files left on disk from another branch are not its to pack
        known = {r["path"] for r in json.loads((results / "runs.json").read_text())["runs"]}
        runs = [run for run in runs if run in known]
    for run in runs:
        data = archive(run, results)
        entry = {"asset": asset(run), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "transcripts": len(local(run, results))}
        if listed["runs"].get(run) != entry:
            listed["runs"][run] = entry
            changed.append(run)
        (out / entry["asset"]).write_bytes(data)
    listed["runs"] = dict(sorted(listed["runs"].items()))
    (results / "transcripts.json").write_text(json.dumps(listed, indent=1) + "\n")
    return changed


def fetch(runs: list[str] | None = None, results: Path = RESULTS, base: str | None = None) -> int:
    """Download and unpack the runs named (default: all). Returns how many archives were fetched."""
    listed = json.loads((results / "transcripts.json").read_text())
    base = (base or listed["base"]).rstrip("/")
    fetched = 0
    for run in runs or sorted(listed["runs"]):
        entry = listed["runs"].get(run)
        if entry is None:
            raise SystemExit(f"{run}: no transcripts listed in results/transcripts.json")
        if len(local(run, results)) == entry["transcripts"]:
            continue
        with urllib.request.urlopen(f"{base}/{entry['asset']}") as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise SystemExit(f"{entry['asset']}: the download does not match the hash in the manifest")
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            for member in tar.getmembers():
                if not member.isfile() or not MEMBER.match(member.name):
                    raise SystemExit(f"{entry['asset']}: unexpected entry {member.name!r}")
                to = results / run / member.name
                to.parent.mkdir(parents=True, exist_ok=True)
                to.write_bytes(tar.extractfile(member).read())
        fetched += 1
    return fetched


def main() -> int:
    match sys.argv[1:]:
        case ["fetch", *runs]:
            print(f"{fetch(runs)} archives fetched into results/")
        case ["pack", out]:
            changed = pack(Path(out))
            print(f"archives written to {out}; {len(changed)} new or changed in the manifest")
            for run in changed:
                print(f"  {run}")
        case _:
            print(__doc__)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
