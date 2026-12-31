#!/bin/bash
# The reward is the score in the grade the company's container wrote after the agent stopped.
# Nothing here trusts the agent's machine: the state and the grader token never left `company`.
pytest --ctrf /logs/verifier/ctrf.json /tests/test_outputs.py -rA
python3 - <<'PY'
import json, pathlib
try:
    score = float(json.loads(pathlib.Path("/out/grade.json").read_text())["score"])
except Exception:
    score = 0.0
pathlib.Path("/logs/verifier/reward.txt").write_text(f"{score:g}\n")
PY
