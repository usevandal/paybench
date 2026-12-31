# Results

Raw material for every number in the docs. Each trial folder holds the grade and call log the
company wrote, and a trimmed Harbor `result.json` (tokens, cost, times, any error).

`dev/` holds calibration runs on the public dev split (seeds 0 to 4). They are for choosing
settings, not for headline claims.

Rebuild any table with:

    python scripts/summarise_runs.py results/dev/haiku-5-5/plans-shell
    python scripts/summarise_runs.py --merge results/dev/haiku-5-5/plans-tools-first results/dev/haiku-5-5/plans-tools-rerun

The commands that produced each folder are in `docs/takeover-log.md`, Phase 3.
