"""Bayline's desk: one company, one day (or a few weeks to plan), graded from its records.

Written by Angad Singh Arora as `vandal_env`, and brought in as it was. Only the import path
changed. Ten trap families with honest twins (`tasks`), whole days of coupled traps (`mix`),
payment plans with a provable best answer (`planning`), a worker that proves each task fair
(`solve`), and the grader (`grade`).

The correct answers live in `World.truth`. In paybench this package runs only inside the
`company` container, so the agent's machine never holds it.
"""
