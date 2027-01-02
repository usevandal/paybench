"""Read the grade the company's container produced."""

import json
from pathlib import Path

GRADE = Path("/out/grade.json")


def test_passed() -> None:
    assert GRADE.exists(), "the company's container produced no grade"
    grade = json.loads(GRADE.read_text())
    assert "passed" in grade, f"grading failed: {grade}"
    assert grade["passed"], "; ".join(grade["failures"])
