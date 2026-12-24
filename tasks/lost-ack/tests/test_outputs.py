"""Read the grade the company's container produced. Nothing here trusts the agent's machine:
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
