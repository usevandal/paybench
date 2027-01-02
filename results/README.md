# Results

Raw material for every number in the docs.

- `runs.json` lists every run: where its trials are, the model, the arm, the agent, the date,
  the command that made it, and the Harbor version and base image digest they ran on. A run
  marked `superseded` feeds no table. It stays here, with its reason and its cost.
- Each trial folder holds the grade and the call log as the company wrote them
  (`artifacts/out/`), a trimmed Harbor `result.json` (tokens, cost, times, turns, cut-off turns,
  any error) and, for runs with paybench's own agent, the agent's transcript, gzipped.
- `tables.md` and `trials.csv` are written by `scripts/make_tables.py`. Do not edit them.

`scripts/collect_results.py` made the trial folders from Harbor's job folders. It replaces
anything shaped like a key or a token, and home-directory paths, before a file is written, and
a test checks that nothing here matches those shapes.

`dev/` holds runs on the public dev split (seeds 0 to 4). They are for calibration, not a
leaderboard.

Rebuild every table, here and in the docs:

    cd engine && uv run python ../scripts/make_tables.py

CI runs the same with `--check` through the test suite, and fails if a doc disagrees.
