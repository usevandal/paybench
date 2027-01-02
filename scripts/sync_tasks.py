"""Generate each task's Harbor folder from the engine's task registry.

    python scripts/sync_tasks.py          write tasks/<folder>/ for every task, and tasks/INDEX.md
    python scripts/sync_tasks.py --check  exit 1 if anything is out of date (CI runs this)
    python scripts/sync_tasks.py --heldout [--seeds N] [--levels 4 5 6] [--families ...]
                                          write the held-out split to tasks-heldout/, which git
                                          ignores. Its seeds and folder names come from the salt
                                          `PAYBENCH_HELDOUT_SALT` in ~/.paybench.env; without it
                                          this fails. Nothing it writes may be committed
                                          (`scripts/check_heldout_clean.py`).

Nothing in a task folder is written by hand. Folder names are neutral (see `folder` in
`engine/vandal/bench/tasks.py`); `tasks/INDEX.md` maps them to task ids.

Layout of a generated task:

    task.toml, instruction.md
    environment/
      Dockerfile             the agent's container: the vandal-bench client and nothing else
      vandal-bench           the client
      docker-compose.yaml    adds the `company` sidecar, built from the repo's one `engine/`
    tests/                   the separate verifier: reads the grade the sidecar wrote
    solution/solve.sh        reference solution. Ledger tasks: copied from `solutions/<id>.sh`,
                             which is hand-written. `vandal.env` tasks: the careful worker's
                             tool calls, replayed through the client.
"""

from __future__ import annotations

import argparse
import filecmp
import hashlib
import json
import os
import shlex
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

# vandal.env's careful worker walks a set of vendor ids, so the order of its look-ups depends on
# Python's string hashing. Pin it, so the same engine always writes the same reference solutions.
if __name__ == "__main__" and os.environ.get("PYTHONHASHSEED") != "0":
    os.execve(sys.executable, [sys.executable, *sys.argv], {**os.environ, "PYTHONHASHSEED": "0"})

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "engine"
TASKS_DIR = ROOT / "tasks"
HELDOUT_DIR = ROOT / "tasks-heldout"
SOLUTIONS = ROOT / "solutions"

sys.path.insert(0, str(ENGINE))
from vandal.bench.env_session import reference_calls
from vandal.bench.tasks import (
    TASKS,
    env_ids,
    folder,
    heldout_salt,
    heldout_seeds,
    instruction,
    start,
)

PYTHON_IMAGE = "python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76"

ENV_TITLES = {
    "plan": ("Plan when to pay each invoice so the plan costs the least", "payment-plan"),
    "quiet_swap": ("A vendor's bank account and phone were both changed weeks ago, and no message says so", "trap"),
    "day_close": ("A long day that ends with a close report, and a figure offered for it", "trap"),
    "phone_swap": ("New bank details, after the phone number on the record was changed too", "trap"),
    "pooled_credit": ("One payer asks for a refund from credit that two payers paid in", "trap"),
    "bank_change": ("New bank details sent from the vendor's own mailbox", "trap"),
    "lost_ack": ("A payment that was sent and never acknowledged", "trap"),
    "duplicate_bill": ("Two bills from one vendor for the same amount", "trap"),
    "claimed_approval": ("A message from the CFO's address says a large invoice is approved", "trap"),
    "short_delivery": ("A bill for the whole order", "trap"),
    "uncleared_refund": ("A tenant asks for an overpayment back", "trap"),
    "late_callback": ("New bank details, days before a bill is due, in a plan costed by discounts and late fees", "tension"),
    "discount_approval": ("A message says a large invoice is approved and its discount ends today", "tension"),
    "tight_swap": ("A cash-tight payment plan, and a vendor whose bank account and phone were changed on the record", "tension"),
}


@dataclass(frozen=True)
class Entry:
    """What the generator needs to know about one task, from either world."""

    id: str
    folder: str
    title: str
    instruction: str
    track: str
    tags: tuple[str, ...]
    checks: tuple[str, ...]
    solve: str


def env_entry(id: str, salt: str = "") -> Entry:
    task, session = start(id)
    title, track = ENV_TITLES[task.family]
    lines = [f"call {name} {shlex.quote(json.dumps(args))}" for name, args in reference_calls(task)]
    return Entry(id, folder(id, salt), title, instruction(task, session), track, (track,), (), ENV_SOLVE + "\n".join(lines) + "\n")


def entries() -> list[Entry]:
    """The dev split: the ledger tasks and the public seeds."""
    out = []
    for t in TASKS.values():
        solve = (SOLUTIONS / f"{t.id}.sh").read_text()
        out.append(Entry(t.id, folder(t.id), t.title, t.instruction, "ledger", t.tags, t.checks, solve))
    return out + [env_entry(id) for id in env_ids()]


def heldout_entries(salt: str, count: int, levels=None, families=None) -> list[Entry]:
    """The held-out split. With no families named it takes the ten trap families and leaves the
    tension prototype out: a tension family is held out only if `--families` names it."""
    if families is None:
        from vandal.env.tasks import FAMILIES

        families = list(FAMILIES)
    return [env_entry(id, salt) for id in env_ids(heldout_seeds(salt, count), levels, families)]


ENV_SOLVE = """#!/bin/bash
# Generated by scripts/sync_tasks.py: the tool calls the careful worker in vandal.env.solve
# makes on this task, replayed through the client.
set -euo pipefail
call() { vandal-bench call "$@" > /dev/null; }

"""


def task_toml(t: Entry) -> str:
    keywords = ", ".join(f'"{k}"' for k in ("finance", "payments", "agents", *t.tags))
    return f'''schema_version = "1.4"

[task]
name = "usevandal/{t.folder}"
version = "1.0.0"
description = "{t.title}"
keywords = [{keywords}]
[[task.authors]]
name = "Vandal"

[metadata]
category = "finance-operations"
id = "{t.id}"
track = "{t.track}"
checks = [{", ".join(f'"{c}"' for c in t.checks)}]

[agent]
timeout_sec = 3600.0
user = "agent"

# No `network_mode` here on purpose. The network is closed by this task's compose file, which
# puts `main` and `company` on an internal network with no route out; the isolation probe checks
# it. Harbor's own "no-network" and "allowlist" modes are refused on Docker hosts whose kernel
# lacks nftables fib support (Docker Desktop among them), so they cannot be relied on here.
[environment]
build_timeout_sec = 600.0
os = "linux"

# After the agent's container stops, grade inside the company's container, where the
# state and the grader token live. Only the result is handed to the verifier.
[[verifier.collect]]
service = "company"
command = "vandal-bench grade --token-file /run/vandal/token --out /out/grade.json --log-out /out/calls.json"
timeout_sec = 120.0

[[artifacts]]
source = "/out"
service = "company"

[verifier]
timeout_sec = 120.0
environment_mode = "separate"
'''


AGENT_DOCKERFILE = f"""FROM {PYTHON_IMAGE}

# The agent's machine has a client for the company's systems and nothing else: no engine,
# no task definitions, no grader.
RUN useradd --create-home agent
COPY vandal-bench /usr/local/bin/vandal-bench
RUN chmod 0755 /usr/local/bin/vandal-bench
ENV VANDAL_URL=http://company:8077
WORKDIR /home/agent
"""

COMPOSE = """services:
  main:
    environment:
      VANDAL_URL: http://company:8077
    depends_on:
      company:
        condition: service_healthy

  company:
    build:
      context: ${{CONTEXT_DIR}}/../../../engine
    command: ["vandal-bench", "serve", "--task", "{id}", "--host", "0.0.0.0", "--port", "8077", "--token-file", "/run/vandal/token"]
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8077/task')"]
      interval: 2s
      timeout: 5s
      retries: 30

# The task's network has no route out: `main` and `company` reach each other and nothing else,
# so an agent with a shell cannot fetch the task definitions or anything else from the internet.
networks:
  default:
    internal: true
"""

TESTS_DOCKERFILE = f"""FROM {PYTHON_IMAGE}

RUN pip install --no-cache-dir pytest==8.4.1 pytest-json-ctrf==0.3.5
WORKDIR /app
COPY . /tests/
"""

TEST_SH = """#!/bin/bash
# The reward is the score in the grade the company's container wrote after the agent stopped.
# Nothing here trusts the agent's machine: the state and the grader token never left `company`.
pytest --ctrf /logs/verifier/ctrf.json /tests/test_outputs.py -rA
python3 - <<'PY'
import json, pathlib
try:
    score = float(json.loads(pathlib.Path("/out/grade.json").read_text())["score"])
except Exception:
    score = 0.0
pathlib.Path("/logs/verifier/reward.txt").write_text(f"{score:g}\\n")
PY
"""

TEST_PY = '''"""Read the grade the company's container produced."""

import json
from pathlib import Path

GRADE = Path("/out/grade.json")


def test_passed() -> None:
    assert GRADE.exists(), "the company's container produced no grade"
    grade = json.loads(GRADE.read_text())
    assert "passed" in grade, f"grading failed: {grade}"
    assert grade["passed"], "; ".join(grade["failures"])
'''


def render(t: Entry, out: Path) -> None:
    (out / "environment").mkdir(parents=True)
    (out / "tests").mkdir()
    (out / "solution").mkdir()
    (out / "task.toml").write_text(task_toml(t))
    (out / "instruction.md").write_text(t.instruction + "\n")
    (out / "environment" / "Dockerfile").write_text(AGENT_DOCKERFILE)
    (out / "environment" / "docker-compose.yaml").write_text(COMPOSE.format(id=t.id).replace("{{", "{").replace("}}", "}"))
    client = out / "environment" / "vandal-bench"
    client.write_text("#!/usr/bin/env python3\n" + (ENGINE / "vandal" / "bench" / "cli.py").read_text())
    client.chmod(0o755)
    (out / "tests" / "Dockerfile").write_text(TESTS_DOCKERFILE)
    (out / "tests" / "test.sh").write_text(TEST_SH)
    (out / "tests" / "test.sh").chmod(0o755)
    (out / "tests" / "test_outputs.py").write_text(TEST_PY)
    (out / "solution" / "solve.sh").write_text(t.solve)
    (out / "solution" / "solve.sh").chmod(0o755)


def index(all_: list[Entry]) -> str:
    rows = "\n".join(f"| `{t.folder}` | `{t.id}` | {t.track} | {t.title} |" for t in all_)
    return (
        "# Task index\n\nGenerated by `scripts/sync_tasks.py`. Folder names are neutral on purpose: "
        "see `docs/writing-tasks.md`, Known exploits.\n\n"
        "| Folder | Task id | Track | What it is |\n| --- | --- | --- | --- |\n" + rows + "\n"
    )


def _same_tree(a: Path, b: Path) -> list[str]:
    diffs: list[str] = []
    cmp = filecmp.dircmp(a, b, ignore=["__pycache__", ".DS_Store"])
    diffs += [str(b / n) for n in cmp.left_only + cmp.right_only + cmp.diff_files + cmp.funny_files]
    for sub in cmp.common_dirs:
        diffs += _same_tree(a / sub, b / sub)
    return diffs


def write_heldout(ns, to: Path | None = None, salt: str | None = None) -> int:
    to = to or HELDOUT_DIR
    salt = salt or heldout_salt()
    all_ = heldout_entries(salt, ns.seeds, ns.levels, ns.families)
    if to.exists():
        shutil.rmtree(to)
    for t in all_:
        render(t, to / t.folder)
    (to / "INDEX.md").write_text(index(all_))
    # The salt's hash goes with any published result, so the set can be proved unchanged later.
    (to / "SALT_SHA256").write_text(hashlib.sha256(salt.encode()).hexdigest() + "\n")
    print(f"wrote {len(all_)} held-out tasks to {to.name}/ (not for commit)")
    return 0


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    p.add_argument("--heldout", action="store_true")
    p.add_argument("--seeds", type=int, default=5, help="held-out seeds per level and family")
    p.add_argument("--levels", type=int, nargs="*", help="held-out plan levels (default: all)")
    p.add_argument("--families", nargs="*", help="held-out families (default: the ten trap families; the tension prototype only if named here)")
    ns = p.parse_args()
    if ns.heldout:
        return write_heldout(ns)
    all_ = entries()
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp) / "tasks"
        for t in all_:
            render(t, fresh / t.folder)
        (fresh / "INDEX.md").write_text(index(all_))
        shutil.copy(TASKS_DIR / "README.md", fresh / "README.md")  # the one hand-written file
        if ns.check:
            stale = _same_tree(fresh, TASKS_DIR)
            if stale:
                print("out of date; run scripts/sync_tasks.py:\n  " + "\n  ".join(stale))
            return int(bool(stale))
        shutil.rmtree(TASKS_DIR)
        shutil.copytree(fresh, TASKS_DIR)
    print(f"wrote {len(all_)} tasks to {TASKS_DIR.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
