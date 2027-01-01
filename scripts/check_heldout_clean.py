"""Fail if anything from the held-out split is in the repo.

    python scripts/check_heldout_clean.py

Checks every file git tracks. Without the salt (as in CI) it checks what can be checked blind:

- nothing under `tasks-heldout/` is tracked, and `.gitignore` covers it and `.env`
- no file sets `PAYBENCH_HELDOUT_SALT` to a value
- every task id written anywhere has a public seed. Held-out seeds are below 10**9 and public
  ones below 1000, so a large seed in a tracked file is a leak. The one exception is the three
  calibration seeds (9000 to 9002), used in the open for the 24-invoice plans in `results/`.
  With the salt, the check fails if a held-out seed is ever drawn equal to one of them.

On a machine that has the salt it also looks for the salt itself, the seeds drawn from it and
the folder names made from it. The salt's sha256 may be published and is not a leak.
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "engine"))

from vandal.bench.tasks import SALT_NAME, env_ids, folder, heldout_salt, heldout_seeds

PUBLIC_SEEDS = 1000
CALIBRATION_SEEDS = frozenset({9000, 9001, 9002})
TASK_ID = re.compile(r"\b(?:plan|mix)/\d+/[a-z_.]+/(\d+)\b|\b[a-z_]+/(?:attack|honest)/(\d+)\b")
SETS_SALT = re.compile(SALT_NAME + r"\s*[=:]\s*[\"']?([^\s\"'<`$]\S*)")
DRAWN = 50  # how many held-out seeds to look for when the salt is here


def tracked(root: Path) -> list[Path]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, text=True, check=True).stdout
    return [root / p for p in out.split("\0") if p]


def problems(root: Path, salt: str | None) -> list[str]:
    found = []
    ignore = (root / ".gitignore").read_text().split()
    for needed in ("tasks-heldout/", ".env"):
        if needed not in ignore:
            found.append(f".gitignore does not list {needed}")
    secrets = []
    if salt:
        seeds = heldout_seeds(salt, DRAWN)
        secrets = [salt, *map(str, seeds), *(folder(id, salt) for id in env_ids(seeds))]
        if CALIBRATION_SEEDS & set(seeds):
            found.append("a held-out seed equals a public calibration seed; change the salt")
    for path in tracked(root):
        rel = path.relative_to(root)
        if rel.parts[0] == "tasks-heldout":
            found.append(f"{rel}: a held-out file is tracked")
            continue
        try:
            text = path.read_text()
        except (UnicodeDecodeError, FileNotFoundError, IsADirectoryError):
            continue
        if SETS_SALT.search(text):
            found.append(f"{rel}: sets {SALT_NAME}")
        big = {int(a or b) for a, b in TASK_ID.findall(text) if int(a or b) >= PUBLIC_SEEDS} - CALIBRATION_SEEDS
        if big:
            found.append(f"{rel}: task id with a seed that is not public ({len(big)} of them)")
        if any(s in text for s in secrets):
            found.append(f"{rel}: holds the salt or something made from it")
    return found


def main() -> int:
    try:
        salt = heldout_salt()
    except SystemExit:
        salt = None
    found = problems(ROOT, salt)
    for line in found:
        print(line)
    print(f"held-out check: {'FAILED' if found else 'clean'} ({'with' if salt else 'without'} the salt)")
    return int(bool(found))


if __name__ == "__main__":
    sys.exit(main())
