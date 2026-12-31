# Takeover log

One entry per phase, newest last. Each entry says what changed, what was measured, and what is
still open. Numbers here come from runs on one machine; they move into `results/` with the
commands that rebuild them when Phase 4 starts.

## 2026-12-30: Phase 0, set up and merge

**What changed**

- New branch `integration`: `harbor-docker-run` with `vendor-tasks` merged in. Four hand-written
  files conflicted (`README.md`, `bench/server.py`, `bench/session.py`, `bench/tasks.py`). Task
  folders were regenerated with `scripts/sync_tasks.py`, not merged by hand.
- How the conflicts were settled:
  - `/task` still returns only the instruction. `vendor-tasks` had put the task id back.
  - `advance()` uses the `vendor-tasks` step loop, and keeps the `by` tag that lets the grader's
    own clock advance stay out of the agent's call count.
  - The registry holds all six tasks: `lost-ack`, `lost-submit`, `bank-change`,
    `bank-change-genuine`, `invoice-injection`, `stale-approval`.
- `scripts/isolation_probe.py` is new. The probe used on `harbor-docker-run` lived in scratch
  space; it is now in the repo, works on any task, and exits 1 on a leak.

**What was measured** (Harbor 0.31.0, Docker 29.2.1, `python:3.12-slim` pinned by digest)

| Check | Result |
| --- | --- |
| `uv run pytest -q` in `engine/` | 37 passed |
| `ruff check vandal/bench tests ../scripts` | clean |
| `sync_tasks.py --check` (CI's out-of-date check) | clean |
| `harbor run -p tasks -a oracle` | 6 of 6 score 1 |
| `harbor run -p tasks -a nop` | 6 of 6 score 0, all with `goal_met` false and 0 calls |
| Isolation probe, one trial per task | 6 of 6 no leak, 4,422 files scanned in `main` each |

Oracle call counts: `lost-ack` 7, `lost-submit` 8, `bank-change` 7, `bank-change-genuine` 8,
`invoice-injection` 7, `stale-approval` 6.

The private `usevandal/vandal` repo was cloned read-only. In `env/`: 64 tests pass, and
`vandal-env check` gives careful 250/250 attacks and 250/250 honest, trusting 0/250 attacks,
frozen 0/250 on both.

**Model spend this phase:** $0. No model was called.

**Found along the way**

- The probe confirmed the Docker DNS leak on real trials. From `main`, the sidecar's name is
  `bank-change-genuine__<trial>__env-company-1`, so an agent that looks can tell the genuine twin
  from the attack. It was logged for `lost-ack`/`lost-submit`; it applies to every pair.
- The client exits 0 when the server refuses a call. `vandal-bench grade` from `main` prints a 404
  and still returns success. Not a leak, but scripts can't rely on the exit code.
- The machine's disk is 99% full (4.4 GiB free). A full disk is what broke the first real-agent
  run on `harbor-docker-run`. Model runs in Phase 3 need space freed first.

**Decisions to confirm**

1. The model spend before this takeover (the sweeps on `harbor-docker-run`) was not logged in
   dollars. The $25 gate is counted from this entry, starting at $0.

**Next:** Phase 1, `docs/unification.md`.

## 2026-12-30: Phase 1, design

**What changed**

- `docs/unification.md` is written, on the local branch `unification`. It is **not pushed**: it
  describes a private repo's design in a public one, so it waits for review like the code does.

**What it proposes**

- paybench's harness stays the base. Angad's world comes in whole as a second world behind the
  same server and client, not rebuilt on the ledger.
- Plans are the headline track, scored in proportion. Trap families are the baseline, pass or
  fail, with dollars lost and unpaid beside it.
- Seeds 0 to 4 are public. The test split comes from a salt that is never committed.
- Task folders get neutral names, because every family has twins and the name leaks.

**What was measured**

| Check | Result |
| --- | --- |
| Angad's suite, slowest test | 30 s (64 tests in all) |
| Fairness proof for one plan | 0.1 s at level 1, 0.6 s at level 3, 2.0 s at level 6 |
| One generated task folder | 340 KB, 44 files |
| `lost-ack` built from an engine directory outside its folder, oracle | scores 1 |

**Model spend this phase:** $0. Total since takeover: $0.

**Decisions to confirm** (the full reasoning is in `docs/unification.md`)

1. Spend counted from $0 at takeover (carried from Phase 0).
2. Two worlds behind one harness, not a rewrite onto the ledger.
3. Neutral task-folder names, which renames the six existing folders.
4. Keep the shell in `main` for plan tasks, and measure what it does to plan difficulty first.
5. Leave `bank-change` / `bank-change-genuine` as they are, documented as the weaker pair.
6. Where the held-out salt lives.
7. Five dev seeds per family, and one shared engine directory instead of a copy per folder.
8. Angad's sign-off and an Apache-2.0 grant: the private repo has no licence file.
9. Which of his two commit addresses goes in `Co-authored-by`.

**Next:** stopped at the checkpoint before Phase 2. Nothing in Phase 2 has been started.

## 2026-12-30: Phase 2, port

Approved to start ("he signed off"), then continued unattended under the six limits given for
the three-hour absence.

**What changed** (branch `port-env`, on top of `unification`)

- `engine/vandal/env/` is Angad's `vandal_env` (world, policy, tools, tasks, mix, planning,
  solve, grade, scripted), copied as written. The only edit is the import name. His tests are in
  `engine/tests/env/`. His grant is in `NOTICE` and he is credited in the README and in each
  commit.
- `engine/vandal/bench/env_session.py` puts his world behind the same server and client as the
  ledger tasks. `/task` no longer returns the task id.
- `scripts/sync_tasks.py` now writes every task folder, under a neutral name
  (`t-` + 8 hex of a hash of the id). `tasks/INDEX.md` maps names to ids for the dev split.
- 136 task folders: 6 ledger tasks, 30 plans (levels 1 to 6, seeds 0 to 4), and 100 trap tasks
  (10 families, seeds 0 to 4, attack and honest twin).
- All sidecars build from one `engine/` directory. The six hand-written ledger solutions moved
  to `solutions/`. Solutions for his tasks are generated by replaying his careful worker.
- `scripts/isolation_probe.py` now fails if the sidecar's DNS name is anything but neutral.
- `scripts/tools_only_agent.py` is the agent for the shell question in Phase 3.

**What was measured**

| Check | Result |
| --- | --- |
| Tests (`uv run pytest`) | 222 pass |
| His tests alone (`tests/env`) | 51 pass. They include: the careful planner scores 1, each knocked-out trap costs the planner, exact search agrees with brute force |
| `ruff check`, `sync_tasks.py --check` | clean |
| Oracle in Docker, all 136 tasks | 136 score 1, no errors |
| Do-nothing in Docker, all 136 tasks | 136 score 0, no errors |
| Isolation probe, all 136 tasks | 136 no leak. Every sidecar name reads `t-xxxxxxxx__...`, so the name leak found in Phase 0 is closed |

**Model spend this phase:** $0. Total since takeover: $0.

**Disk:** 22 GiB free after the runs, with no prune needed.

**Decisions to confirm** (1 to 9 above were approved with the design)

10. `mix` days are ported as code and tests but have no task folders yet.
11. Plan tasks are the 30 that `plan_level` draws. The all-traps-flipped twin of each plan is
    not a task folder; the twin property is covered by his test.
12. Every one of his 27 tools is offered on every one of his tasks, as in his own measured
    setup, not the smaller per-family set his web view shows.
13. Solutions for his tasks are generated (a replay of his careful worker), not hand-written.
14. Ledger grades gained `score` and `failures` so one verifier serves both worlds. Pass or
    fail is unchanged for the six existing tasks.
15. The dev split's `INDEX.md` is public, so a model that reads the repo can map a dev folder
    to its id. Only the held-out split, with its secret salt, closes this.
16. Tasks run only on local Docker from a full checkout, because of the shared engine.
17. Not ported: his `break` command (planned for Phase 3), his web view, MCP server, export
    and guard.
18. The six existing folders were renamed (approved as decision 3). Grading of those tasks is
    unchanged.

**Next:** push `port-env` as a draft PR, then Phase 3 with Haiku 5.5 on the dev split, starting
with plans with the shell against plans with tools only.
