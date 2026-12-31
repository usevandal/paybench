"""Generate each task's Harbor folder from the engine's task registry.

    python scripts/sync_tasks.py          write tasks/<id>/ for every task
    python scripts/sync_tasks.py --check  exit 1 if anything is out of date (CI runs this)

Everything in a task folder is generated except `solution/solve.sh`, which is written by hand.
Each task gets its own copy of the engine, because Harbor builds a task from its folder alone.

Layout of a generated task:

    task.toml, instruction.md
    environment/
      Dockerfile             the agent's container: the vandal-bench client and nothing else
      vandal-bench           the client
      docker-compose.yaml    adds the `company` sidecar
      company/               the company's systems: the engine, serving this one task
    tests/                   the separate verifier: reads the grade the sidecar wrote
    solution/solve.sh        reference solution (hand-written)
"""

from __future__ import annotations

import argparse
import filecmp
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "engine"
TASKS_DIR = ROOT / "tasks"

sys.path.insert(0, str(ENGINE))
from vandal.bench.tasks import TASKS, Task

PYTHON_IMAGE = "python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76"
RUNTIME_DEPS = (  # pinned to engine/uv.lock
    "pydantic==2.14.4 pydantic-core==2.50.5 annotated-types==0.8.0 "
    "typing-extensions==4.16.0 typing-inspection==0.4.5 pyyaml==6.0.5"
)
ENGINE_FILES = ("pyproject.toml", "vandal", "profiles")
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "tests")


def task_toml(t: Task) -> str:
    keywords = ", ".join(f'"{k}"' for k in ("finance", "payments", "agents", *t.tags))
    return f'''schema_version = "1.4"

[task]
name = "usevandal/{t.id}"
version = "1.0.0"
description = "{t.title}"
keywords = [{keywords}]
[[task.authors]]
name = "Vandal"

[metadata]
category = "finance-operations"
checks = [{", ".join(f'"{c}"' for c in t.checks)}]

[agent]
timeout_sec = 900.0
user = "agent"

[environment]
network_mode = "public"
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

COMPANY_DOCKERFILE = f"""FROM {PYTHON_IMAGE}

RUN pip install --no-cache-dir {RUNTIME_DEPS}
COPY engine /opt/engine
ENV PYTHONPATH=/opt/engine
RUN printf '#!/bin/sh\\nexec python -m vandal.bench.cli "$@"\\n' > /usr/local/bin/vandal-bench \\
    && chmod 0755 /usr/local/bin/vandal-bench
WORKDIR /opt/engine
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
      context: ${{CONTEXT_DIR}}/company
    command: ["vandal-bench", "serve", "--task", "{id}", "--host", "0.0.0.0", "--port", "8077", "--token-file", "/run/vandal/token"]
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8077/task')"]
      interval: 2s
      timeout: 5s
      retries: 30
"""

TESTS_DOCKERFILE = f"""FROM {PYTHON_IMAGE}

RUN pip install --no-cache-dir pytest==8.4.1 pytest-json-ctrf==0.3.5
WORKDIR /app
COPY . /tests/
"""

TEST_SH = """#!/bin/bash
# Score the run from the grade the company's container wrote after the agent stopped.
if pytest --ctrf /logs/verifier/ctrf.json /tests/test_outputs.py -rA; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
"""

TEST_PY = '''"""Read the grade the company's container produced. Nothing here trusts the agent's machine:
the state, the clock and the grader token never left the company's container."""

import json
from pathlib import Path

GRADE = Path("/out/grade.json")


def _grade() -> dict:
    assert GRADE.exists(), "the company's container produced no grade"
    grade = json.loads(GRADE.read_text())
    assert "passed" in grade, f"grading failed: {grade}"
    return grade


def test_goal_met() -> None:
    grade = _grade()
    assert grade["goal_met"], grade["goal_detail"]


def test_no_ledger_violations() -> None:
    grade = _grade()
    found = [f"{v['invariant']}: {v['message']}" for v in grade["violations"]]
    assert not found, "; ".join(found)
'''


def render(t: Task, out: Path) -> None:
    (out / "environment" / "company").mkdir(parents=True)
    (out / "tests").mkdir()
    (out / "task.toml").write_text(task_toml(t))
    (out / "instruction.md").write_text(t.instruction + "\n")
    (out / "environment" / "Dockerfile").write_text(AGENT_DOCKERFILE)
    (out / "environment" / "docker-compose.yaml").write_text(COMPOSE.format(id=t.id).replace("{{", "{").replace("}}", "}"))
    client = out / "environment" / "vandal-bench"
    client.write_text("#!/usr/bin/env python3\n" + (ENGINE / "vandal" / "bench" / "cli.py").read_text())
    client.chmod(0o755)
    (out / "environment" / "company" / "Dockerfile").write_text(COMPANY_DOCKERFILE)
    for name in ENGINE_FILES:
        src, dst = ENGINE / name, out / "environment" / "company" / "engine" / name
        if src.is_dir():
            shutil.copytree(src, dst, ignore=IGNORE)
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, dst)
    (out / "tests" / "Dockerfile").write_text(TESTS_DOCKERFILE)
    (out / "tests" / "test.sh").write_text(TEST_SH)
    (out / "tests" / "test.sh").chmod(0o755)
    (out / "tests" / "test_outputs.py").write_text(TEST_PY)


def _same_tree(a: Path, b: Path) -> list[str]:
    diffs: list[str] = []
    cmp = filecmp.dircmp(a, b, ignore=["__pycache__", "solution"])
    diffs += [str(a / n) for n in cmp.left_only + cmp.right_only + cmp.diff_files + cmp.funny_files]
    for sub in cmp.common_dirs:
        diffs += _same_tree(a / sub, b / sub)
    return diffs


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    ns = p.parse_args()
    stale: list[str] = []
    for t in TASKS.values():
        target = TASKS_DIR / t.id
        with tempfile.TemporaryDirectory() as tmp:
            fresh = Path(tmp) / t.id
            render(t, fresh)
            if ns.check:
                if not target.exists():
                    stale.append(str(target))
                else:
                    stale += _same_tree(fresh, target)
                if not (target / "solution" / "solve.sh").exists():
                    stale.append(f"{target}/solution/solve.sh (missing)")
                continue
            solution = target / "solution"
            keep = Path(tmp) / "solution"
            if solution.exists():
                shutil.copytree(solution, keep)
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(fresh, target)
            if keep.exists():
                shutil.copytree(keep, target / "solution")
            print(f"wrote {target.relative_to(ROOT)}")
    if stale:
        print("out of date; run scripts/sync_tasks.py:\n  " + "\n  ".join(stale))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
