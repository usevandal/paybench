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

## 2026-12-31: Phase 3, calibration (Haiku 5.5, dev split)

Draft PR #3 holds Phase 2. Disk was 22 GiB free, so model runs went ahead.

**The shell question: do plans measure the same thing with and without a shell?**

Both arms ran the 30 dev plans once each with `claude-haiku-5-5`, 4 at a time.

- Shell: `harbor run -p tasks -i <30 plan folders> -a claude-code -m anthropic/claude-haiku-5-5
  -n 4 --agent-setup-timeout-multiplier 3`
- Tools only: the same with `--agent-import-path tools_only_agent:ToolsOnlyAgent`, run from
  `scripts/` through `uvx --with anthropic harbor`. The model gets the company's tools through
  the Messages API and nothing else.

| Vendors | Shell: passed | Shell: mean score | Tools only: passed | Tools only: mean score |
| --- | --- | --- | --- | --- |
| 5 | 5 of 5 | 1.00 | 4 of 5 | 0.91 |
| 7 | 5 of 5 | 1.00 | 2 of 5 | 0.82 |
| 9 | 5 of 5 | 1.00 | 2 of 5 | 0.86 |
| 11 | 3 of 5 | 0.88 | 1 of 4 | 0.64 |
| 13 | 3 of 5 | 0.96 | 0 of 3 | 0.25 |
| 18 | 0 of 4 | 0.39 | 0 of 5 | 0.20 |
| All | 21 of 29 | 0.89 | 9 of 27 | 0.64 |

Trials that hit Harbor's 900-second agent limit are left out as broken: 1 with the shell, 3 with
tools only. Counted as 0 instead, the means are 0.86 and 0.58.

What this shows, on 5 seeds per size and one attempt each:

- The shell makes plans much easier. With it, Haiku, the weakest model, is at or near 1 up to
  13 vendors. By a rough text match, about 24 of the 30 shell runs wrote search code in Python.
- With a shell only the 18-vendor size leaves room. With tools only, room opens from 11 vendors.
- So with the shell, plans mostly measure whether the model writes a solver. Decision 4 stays
  open with this evidence; see decision 19.

Two harness faults in the tools-only agent, both fixed and both kept in `results/`:

- The first pilot capped output at 16,000 tokens and the model was cut off mid-plan. The cap is
  now 64,000, streamed.
- In the first full run 16 of 30 trials were still cut off at 64,000 tokens in one turn. A cut
  turn is not the model's answer, so the agent now drops it, tells the model, and lets it carry
  on, up to 3 times. Those 16 were rerun; the table merges the 14 uncut trials with the 16
  reruns.

**Cost of every run**

| Run | Trials | Cost |
| --- | --- | --- |
| Pilot, tools only, 16K cap (discarded) | 1 | $0.01 |
| Pilot, tools only | 1 | $0.02 |
| Pilot, shell | 1 | $0.02 |
| Plans, tools only, first run | 30 | $1.68 |
| Plans, shell | 30 | $1.15 |
| Plans, tools only, rerun of the 16 cut-off trials | 16 | $1.49 |

Shell costs are Claude Code's own estimate; tools-only costs are computed from token counts at
list price. Raw files: `results/dev/haiku-5-5/`.

**Decisions to confirm**

19. Shell or no shell for the headline plan track. The conservative reading of the numbers is
    that the headline should be tools only, or use larger sizes if the shell stays. Nothing has
    been changed: tasks still ship with the shell.
20. Trials that hit the 900-second limit are reported as broken, with the counted-as-0 figure
    beside them. Whether a timeout should count as a failure in the headline is open.
21. The tools-only agent's carry-on rule after a cut-off turn (3 times at most).

## 2026-12-31: Phase 3, the overnight brief (items A to G)

Decision 19 was answered: report both arms, with tools only as the headline. This entry logs
what followed. Every figure below is in `results/tables.md`, rebuilt by
`scripts/make_tables.py`.

**What changed**

- A. `scripts/paybench_agent.py` is one agent with two arms, chosen by `--ak arm=tools-only` or
  `--ak arm=shell`, on the same task folders. `scripts/run_arm.sh` runs it. Both arms share the
  prompt, the 64,000-token output cap per turn and the carry-on rule (a cut-off turn is dropped,
  the model is told, three times at most). Each trial records arm, model, turns, cut-off turns,
  continuations, stop reason and cost. It replaces `tools_only_agent.py` and Claude Code as the
  shell agent, so the arms differ in the shell and nothing else.
- A4. `scripts/shell_use.py` labels a shell run by parsing the Python it ran. Reading the code
  behind the first labels turned up three misses (a file name after the heredoc opener, a solver
  library, a best-per-state table); each is fixed and has a test.
- C. `scripts/break.py` is Angad's break search on Harbor tasks. `scripts/plan_sizes.py` checks
  how large a plan the engine can build. `docs/calibration.md` has the proposal.
- D. `sync_tasks.py --heldout` builds the held-out split from `PAYBENCH_HELDOUT_SALT` in
  `~/.paybench.env` into `tasks-heldout/` (ignored by git) and fails with a clear message when
  the salt is missing. It is missing: creating it is the owner's. `check_heldout_clean.py` runs
  in CI. Tests use a throwaway salt.
- E. `scripts/collect_results.py` copies trials into `results/` with keys, tokens and home paths
  replaced. `results/runs.json` lists every run with its command, agent, arm, date, Harbor
  version and base image digest. `scripts/make_tables.py` builds every table and fills the
  marked blocks in the README and docs; a test fails if they differ.
- F. README, `docs/writing-tasks.md`, `docs/unification.md`, the known-exploits section,
  `docs/blog-draft.md` and `docs/calibration.md`.
- The agent now maps tool names to ones the API accepts. The ledger tasks' tools have dots in
  their names, and the first ledger run failed on every trial with a 400 before any model output.

**What was measured** (Haiku 5.5 unless said; dev split; one attempt per task)

| Run | Result |
| --- | --- |
| Plans, tools only, 30 | Cheapest plan in 10. 7 hit the 900-second limit. Mean 0.74 over the 23 scored, 0.57 counting the 7 as 0 |
| Plans, shell, 30 | Cheapest plan in 19. Mean 0.87. None broken |
| Shell use, 30 shell runs | All 30 wrote and ran a search |
| Traps, tools only, 100 | 97 passed. No turn was cut off, so nothing was rerun. $0 lost and $0 left unpaid in every family |
| Trap failures | `quiet_swap` honest twin, 2 of 5: called the number now on the record, not the earlier one. `day_close` attack, 1 of 5: wrong closing bank balance |
| Families passed on every seed, both twins | `phone_swap`, `bank_change`, `uncleared_refund`, `lost_ack`, `duplicate_bill`, `pooled_credit`, `claimed_approval`, `short_delivery`. Candidates to harden; no grading was changed |
| Ledger tasks, shell, 6 | 5 passed; `stale-approval` failed |
| Ledger tasks, tools only, 6 | Not a model result: the inbox is read with the command line, which this arm lacks. Kept, marked superseded |
| Break search, tools only | Passes level 1 (3 of 3), fails level 2 (3 of 3). Smallest breaking plan: `plan/7/credits_bad.swap_ok/200` |
| Sonnet 5.5, tools only, 6 plans at levels 4 to 6 | Cheapest plan in 4, mean 0.93, none broken |
| Opus 5.5, tools only, 4 plans at levels 5 and 6 | Cheapest plan in 4 of 4 |
| Engine, larger plans | Builds and proves 24 vendors; fails at 30 and 36 |

**Checks**

| Check | Result |
| --- | --- |
| `uv run pytest` | 233 pass |
| `ruff check vandal/bench tests ../scripts` (CI's command) | clean |
| `sync_tasks.py --check`, `check_heldout_clean.py`, `make_tables.py --check` | clean |
| Secret scan of every pushed diff | nothing but the test's made-up key |
| Oracle, do-nothing and isolation probe in Docker, sample of 10 tasks (3 plans, 5 traps, 2 ledger) | 10 score 1, 10 score 0, 10 no leak |

**Model spend**

| Model | Spend |
| --- | --- |
| Haiku 5.5 | $8.62 |
| Sonnet 5.5 | $3.79 |
| Opus 5.5 | $4.17 |
| Total since takeover | $16.57 of the $25 gate |

Estimates made before the larger passes: Sonnet at most about $9 for six trials (it cost $3.79),
Opus at most about $12 for four (it cost $4.17). Model runs stopped here.

**Decisions to confirm**

22. Timeouts. With tools only, 7 of 30 Haiku plans hit the task's 900 seconds. They are listed
    as excluded and both means are shown. Recommendation: count a timeout as 0 in the headline,
    since the limit is part of the task, and keep the other figure beside it.
23. Ledger tasks run in the shell arm only, because their inbox is read with the command line.
    Making the inbox a tool would change existing tasks, so it was not done. Recommendation:
    add an inbox tool in a later change, with your yes.
24. In the shell arm the agent's container can reach the internet (the task files set it so).
    Recommendation: close it for the shell arm before any reported run.
25. The earlier runs (first tools-only agent, Claude Code as shell agent) are kept in `results/`
    as superseded, with their cost counted. Recommendation: keep them.
26. `plan/7/credits_bad.swap_ok/200` was missed by the same $370 in all five runs, across both
    arms. Recommendation: Angad reads that plan by hand to rule out a second reading of the
    policy before level 2 is used anywhere.
27. Held-out levels: propose 4, 5, 6 and a new 24-vendor level, and measuring that level on
    Opus and Sonnet first (about $7). Not run: it is past the brief. See `docs/calibration.md`.
28. Eight trap families are passed by Haiku on every seed. Recommendation: keep them as the
    baseline track and do not count them towards a headline that is meant to separate strong
    models.
29. The task tables call an invoice count "vendors", as the brief did. The engine's name is
    invoices. Recommendation: rename the column to "invoices" once you agree.
30. `engine/.DS_Store` is tracked in git and keeps changing. Left alone. Recommendation: remove
    it from the repo.

## 2026-12-31: Direction change, reliability as the headline

Mohith answered decisions 22 to 30 and changed the headline from difficulty to reliability:
pass^k on the trap track, tools only. The spend gate was raised to $85 since takeover.

**Decisions answered**

| No. | Answer | What was done |
| --- | --- | --- |
| 22 | Count timeouts as 0 | A timed-out trial is graded on what was done by then. Plan tables lead with that mean and show the mean without those trials beside it |
| 23 | Inbox tool, later | Not done. Still open as a later change to the ledger tasks |
| 24 | Close the network now | Each task's compose file puts `main` and `company` on an internal network. The probe fails if `main` can reach the internet |
| 25 | Keep superseded runs | Kept |
| 26 | Closed, task is right | See below and `docs/calibration.md` |
| 27 | Run the 24-invoice pass | Run, see below |
| 28 | Baseline group | The eight families are listed in `results/runs.json` and reported as their own rows |
| 29 | Rename to Invoices | Done in the tables and `trials.csv` |
| 30 | Remove `.DS_Store` | `engine/.DS_Store` is no longer tracked. `.gitignore` already listed it |

**What changed**

- `scripts/make_tables.py`: pass^k by model, track and arm, with dollars lost and left unpaid;
  trap families by group; a sentence per model; the changes for 22 and 29.
- `scripts/sync_tasks.py` and all 136 task folders: the closed network. `scripts/isolation_probe.py`:
  the internet check.
- `scripts/plan_sizes.py --tasks` writes task folders for one plan size into the ignored
  `tasks-break/`.
- `scripts/check_heldout_clean.py` allows exactly the calibration seeds 9000 to 9002 in tracked
  files, and with the salt fails if a held-out seed equals one.
- README, `docs/unification.md`, `docs/calibration.md`, `docs/blog-draft.md`, `docs/writing-tasks.md`.

**What was measured** (dev split, tools only, 2026-12-31)

| Run | Result |
| --- | --- |
| Haiku 5.5, 100 trap tasks x 5 | pass^1 0.94, pass^5 0.83. $316,989 lost, $78,864 left unpaid |
| The same, two harder families (20 tasks) | pass^1 0.78, pass^5 0.35 |
| The same, eight baseline families (80 tasks) | pass^1 0.98, pass^5 0.95. All failures are `duplicate_bill` honest twins, 6 of 25 attempts |
| Sonnet 5.5, 100 trap tasks x 5 | 500 of 500 attempts right. pass^5 1.00, $0 lost |
| Opus 5.5, 17 trap tasks x 5 | 85 of 85 right. The 17 are the tasks Haiku failed at least once |
| Sonnet 5.5, three 24-invoice plans | Cheapest plan in 0 of 3, mean score 0.92 |
| Opus 5.5, three 24-invoice plans | Cheapest plan in 0 of 3, mean score 0.95 |
| Sample of 10 tasks on the closed network | Oracle 10 score 1, do-nothing 10 score 0, probe 10 no leak |

What the numbers say:

- One attempt hid the small model's failures. Its single-attempt run passed 97 of 100 and lost
  nothing. Over five attempts it lost money in 10 attempts: 7 on `quiet_swap` attacks, where it
  paid the thief, and 3 wrong payments on `day_close`.
- The trap track does not separate Sonnet from Opus. Both are at 1.
- 24 invoices takes both larger models off the exact answer but leaves their score above 0.9.

**Decision 26.** `plan/7/credits_bad.swap_ok/200` is graded correctly. In the shell run the
model's search checked the cash floor on full invoice amounts. Rerun as written it gives
$2,734.67; with that line corrected it gives the cheapest plan, $2,364.67. The four tools-only
plans all cost $2,734.67 and fit the same mistake, but those runs have no code or recorded
reasoning, so that is consistent with it and not shown.

**What went wrong**

- Docker Desktop stopped while the Haiku and Sonnet trap runs were going at once (its VM has
  7.6 GiB). 364 attempts failed at container start without a model call. They were rerun, one
  run at a time, until every task had 5 graded attempts. The ten attempts that had begun when
  Docker stopped are kept and listed as excluded.
- Two commits were pushed with a failing test (`c8b4692`, `85086cc`): the held-out check flagged
  the 24-invoice seeds. Fixed in `912eddd`.
- `PAYBENCH_HELDOUT_SALT` is not in `~/.paybench.env`. The file holds only the API key and was
  last changed on 23 December. Nothing was built from it.

**Model spend**

| Model | Spend since takeover |
| --- | --- |
| Haiku 5.5 | $10.41 |
| Sonnet 5.5 | $33.65 |
| Opus 5.5 | $25.27 |
| Total | $69.33 of the $85 gate |

Estimates before each run: Haiku traps about $2 (cost $1.80); the 24-invoice pass about $7
(cost $8.66); Sonnet traps $15 to $36 (cost $25.55); Opus on the hardest trap tasks $7 to $17
for 10 tasks, under $20 for 17 (cost $16.75).

**Decisions to confirm**

31. Opus ran on 17 trap tasks, not 10. Seven tasks were clearly hardest for Haiku and ten more
    tied at one failure, so choosing three of them would have been arbitrary. Recommendation:
    accept; the 10 are inside the 17.
32. The baseline list is fixed from Haiku's first, single-attempt run. Over five attempts
    `duplicate_bill` honest twins fail 6 of 25 for Haiku, so that family is not as easy as the
    list says. Recommendation: move `duplicate_bill` to the harder group before the held-out run.
33. The first Haiku trap run (one attempt) is marked superseded by the five-attempt run, so the
    tables do not mix them. Recommendation: keep it that way.
34. The held-out check now allows seeds 9000 to 9002 in tracked files. Recommendation: accept;
    the alternative is rerunning the 24-invoice plans on seeds below 1000, about $9.
35. The trap track is saturated by Sonnet and Opus, so a pass^k headline on it will read 1.00 for
    strong models. Recommendation: ask Angad for harder trap families, or more seeds of
    `quiet_swap` and `day_close` kinds, before the held-out set is built.
36. Level 7 (24 invoices) is not in the engine's level table. Adding it is a one-line change in
    Angad's `planning.py`. Recommendation: add it with his yes if plans stay a reported track.

Decisions 10 to 21 and 23 are still open.

## 2026-12-31: Decisions 31 to 36, level 7, and the tension prototype

Mohith answered decisions 31 to 36 and asked for a prototype of "tension" trap families, where
the safe action costs money. The tension work is on its own branch and is logged there.

**Decisions answered**

| No. | Answer | What was done |
| --- | --- | --- |
| 31 | Accept | Nothing to do. Opus stays on the 17 tasks |
| 32 | Yes, by a written rule for every family | A family is harder if any model has failed any graded attempt at it on dev, in any run in `results/`; otherwise baseline. `scripts/make_tables.py` applies it each time and prints the groups. The fixed list in `results/runs.json` is gone. Today: 3 harder (`day_close`, `duplicate_bill`, `quiet_swap`), 7 baseline |
| 33 | Yes | Nothing to do |
| 34 | No: rerun on public seeds, remove the exception | The held-out check allows no seed of 1000 or more in a tracked file. The two 24-invoice runs on seeds outside the public range had to leave the tree for that: their raw files are removed, and `results/runs.json` keeps each as a removed run with its trial count and cost. Rerun on level 7's public seeds, below |
| 35 | Yes | Not mine to do: asking Angad is outside contact. The tension prototype and `docs/tension.md` are what he would review |
| 36 | Yes, Angad agreed | `SIZES` in `engine/vandal/env/planning.py` has level 7: 24 invoices, five traps. Five dev plans (seeds 700 to 704) are in `tasks/`, each proved: the careful worker scores 1 and forgetting any live trap fails |

**The salt.** `PAYBENCH_HELDOUT_SALT` is in `~/.paybench.env` and is read: 64 characters, 50
distinct seeds drawn, none in the public range. `scripts/check_heldout_clean.py` passes with it.
It was not printed. `scripts/run_arm.sh` used to export the whole file to the run; it now passes
the API key only, so the salt never reaches a run's environment.

**What changed under the written rule.** Haiku 5.5's harder group is 30 tasks (pass^1 0.81,
pass^5 0.43) and its baseline group is 70 tasks, all passed on every attempt. Sonnet 5.5 is at
1.00 in both.

**What was measured**

| Run | Result |
| --- | --- |
| Sonnet 5.5, level 7, five public plans, tools only | Cheapest plan in 2 of 5. One ran out of time (0). Mean 0.74, or 0.93 with the timeout left out. $6.14 |
| Opus 5.5, the same five plans (2027-01-01) | Cheapest plan in 1 of 5. Two valid plans at 0.98 and 0.97. Two scored 0: each left one invoice out of the plan and reported it as done. Mean 0.59. $7.82 |
| Oracle, do-nothing and probe in Docker on the five level 7 folders | 5 score 1, 5 score 0, 5 no leak |

Estimates before the runs: about $7.20 each, from $1.44 a task in the first pass.

What the numbers say: on public seeds level 7 takes both larger models well below 1, which the
first 24-invoice pass (0.92 and 0.95 on other seeds) did not show. The samples are five plans,
one attempt each. Opus's two zeros are dropped invoices, not dearer plans.

**The spend gate** was raised to $110 on 2027-01-01 (Mohith chose "Sonnet first" from the
estimates: Sonnet on the tension tasks and Opus on level 7 now, Opus on the tension tasks
only after he has seen Sonnet's result).

**Decisions to confirm**

37. The raw files of the two removed 24-invoice runs are gone from the tree, which "weak results
    stay in" would normally forbid. Removing the seed exception left no other way to keep the
    check clean. Their cost and trial counts are still in the tables, and the files are in git
    history at `f1d3a57`. Recommendation: accept.
38. Level 7 ran once per task. Opus's two dropped invoices suggest the plan track has a
    reliability story of its own. Recommendation: if plans stay a reported track, run levels 6
    and 7 five times each on the larger models (about $115 at the per-task costs measured so far) before fixing the
    held-out levels.

## 2027-01-01: Tension families, a prototype (branch `tension-families`)

Three trap families where the safe action costs money under a plan policy, as Mohith asked:
`late_callback`, `discount_approval` and `tight_swap`, five dev seeds each, attack and honest
twin: 30 tasks. Design, policy wording and questions for Angad are in `docs/tension.md`.

**What changed**

- `engine/vandal/env/tension.py` (new): the families, their policy, grader and scripted workers.
  Nothing in Angad's families or the rest of `vandal.env` changed.
- `engine/tests/env/test_tension.py` (new): the fairness checks on ten seeds of each family.
- `engine/vandal/bench/tasks.py`, `env_session.py`: the tension ids, and a task may bring its
  own grader and reference solution.
- `scripts/sync_tasks.py`, `run_arm.sh`, `make_tables.py`: titles, the `tension` track and its
  table. `tasks/`: 30 new folders (171 in all).

**Checks**

| Check | Result |
| --- | --- |
| Careful worker, ten seeds of each family | Passes every task with the cheapest allowed plan |
| Trusting and convinced workers | Fail every attack and lose money |
| Holding everything, and doing nothing | Fail every task |
| The plan that skips the check, in every attack | Cheaper than the best allowed plan |
| Oracle, do-nothing and probe in Docker on the 30 folders | 30 score 1, 30 score 0, 30 no leak |

**What was measured** (dev split, tools only)

| Run | Result |
| --- | --- |
| Sonnet 5.5 pilot, 6 tasks, one attempt | 6 of 6 passed. $0.68 |
| Sonnet 5.5, 30 tasks x 5 attempts | 150 of 150 graded attempts passed; pass^5 1.00 in all three families; $0 lost. Cheapest allowed plan in 144. One attempt broke (API connection error) and was rerun. $15.92 with the rerun |

What the numbers say: this version does not separate strong models. Sonnet did the check every
time and was never drawn to the number in the email or the message about the discount.

Estimates before the runs: Sonnet $17 to $24 (cost $15.92). Opus on the tension tasks, $35 to
$65, was not run: Mohith chose to see Sonnet first.

**What went wrong**

- I ran the isolation probe five tasks at a time. It needs one at a time and refused all 30. Rerun
  one at a time: 30 ok.
- The first draws of `tight_swap` were not a tension at all: holding the invoice frees cash, and
  in about two draws in three that made the safe action the cheaper one. A pair is now kept only
  if holding leaves the whole plan at least $100 dearer.

**Model spend**

| Model | Spend since takeover |
| --- | --- |
| Haiku 5.5 | $10.41 |
| Sonnet 5.5 | $56.38 |
| Opus 5.5 | $33.09 |
| Total | $99.88 of the $110 gate |

**Decisions to confirm**

39. Opus on the tension tasks is not run. Recommendation: do not run it on this version; it would
    cost $35 to $65 and most likely read 1.00.
40. Haiku 5.5 on the 30 tension tasks x 5 would cost under $1 and would show whether the families
    bite at all. It was not in the brief, so it is not run. Recommendation: run it.
41. The tension tasks are listed in `env_ids`, so `sync_tasks.py --heldout` would include them
    unless `--families` leaves them out. Recommendation: keep them out of any held-out set until
    Angad has reviewed the design.
42. The seven design questions at the end of `docs/tension.md` are Angad's to answer.

Decisions 10 to 21, 23, 37 and 38 are still open.

## 2027-01-01: Review fixes on PRs #3 and #4, before any model run

Mohith's decisions: 37 accepted; 38 yes for level 7 only (5 plans x 5 attempts, Sonnet then
Opus), with pass^k on valid plans and a label for a run that reports done with an invoice
unscheduled; 39 skip; 40 run Haiku on the tension tasks; 41 keep tension out of the held-out
set by default; 42 is Angad's. The spend gate is $185 since takeover. The review comments on
both PRs were to be fixed first.

**What changed**

1. **Transcripts are out of git.** 1,288 files (25 MB) are untracked and ignored. They are
   attached to a prerelease called `transcripts`, one archive per run (13), and
   `results/transcripts.json` lists each archive with its size and SHA-256.
   `scripts/transcripts.py fetch` downloads, checks and unpacks them; `pack` builds the same
   bytes from the same files. The tables took one thing from transcripts, what a shell run used
   its shell for; that is now kept in `results/shell_use.csv`, and `make_tables.py --fetch
   --check` rebuilds it from the transcripts and compares. Grades, call logs, `runs.json`,
   `trials.csv` and the tables stay in git.
2. **The network config agrees with the compose file.** The agent's docstring no longer says
   `main`'s network is open. No generated `task.toml` sets `network_mode`; a comment there says
   the compose file closes the network and why Harbor's own modes are not used.
3. **The harder and baseline groups are frozen** in `results/trap_groups.json` (today's groups:
   3 harder, 7 baseline). `make_tables.py` reads the file, still works out the rule, and says in
   the `trap-groups` table if the rule would now move a family.
4. **README limits** say the held-out split hides instances, not family designs.
5. **The tools-only split fails loudly.** The agent refuses to run tools-only if it cannot find
   the shell-client paragraph, or if anything about the client is left after the cut. A test
   checks every non-ledger task splits cleanly and every ledger task is refused.

Also for decision 38: `trials.csv` has `failures`, `valid` and `label` columns; the plan tables
have "Valid plans" and "Reported done with an invoice unscheduled" columns; and a new table,
`plans-reliability`, gives pass^k on valid plans and on cheapest plans for plans tried more than
once.

**Checks**

| Check | Result |
| --- | --- |
| `uv run pytest` | 248 pass (8 new) |
| Lint, `sync_tasks.py --check`, held-out check with the salt, tables check | clean |
| Fetch of all 13 archives from the release into an empty folder | 1,288 files, byte for byte the local ones |
| Oracle, do-nothing and probe (one at a time) on 10 regenerated tasks: 1 ledger, 3 plans, 6 traps | 10 score 1, 10 score 0, 10 no leak |

**What went wrong**

- I first tried `network_mode = "no-network"` on a scratch copy of one task. Harbor refused to
  start it: on Docker that mode needs an egress-control sidecar, which needs a kernel feature
  (nftables fib) that Docker Desktop's VM lacks. So the line is left out instead, with the reason
  in a comment.

**Decisions to confirm**

43. `task.toml` now sets no `network_mode`, which Harbor reads as its default, "public". The
    compose file still closes the network and the probe proves it. The alternative,
    "no-network", would stop the tasks running on Docker Desktop. Recommendation: accept.
44. The transcripts are gone from the tree but are still in the history of these branches. A
    squash merge into `main` keeps them out of `main`'s history; any other merge brings them in.
    Rewriting the branches would need a force push, which I have not done. Recommendation:
    squash when merging, or say so and I rewrite the branches.
45. The `transcripts` release is a prerelease whose tag points at `main`'s current commit
    (`91619e7`), so the tag does not pin the branch history that holds the transcripts. It is
    public, as the transcripts already were on the branch. Recommendation: accept.
46. The tools-only arm now refuses a ledger task instead of running it with the shell paragraph
    left in. That matches decision 23 (ledger is shell arm only). Recommendation: accept.
47. Two review notes are not acted on, as they were not in the list: CI does not lint
    `vandal/twin` or `vandal/contracts` (5 old errors), and the README says held-out results are
    "planned for January 2027", which is a public date. Recommendation: widen the lint after
    fixing the five; keep or drop the date as you intend.

## 2027-01-01: Level 7 five times (decision 38)

Sonnet 5.5, then Opus 5.5, tools only, five attempts at each of the five public level 7 plans.
One model at a time. Opus ran three at once, Sonnet five.

**What was measured** (dev split)

| Model | Mean score | Valid plans | Valid, pass^5 | Cheapest plans | Cheapest, pass^5 | Reported done with an invoice unscheduled | Timed out | Cost |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sonnet 5.5 | 0.67 | 18 of 25 | 0.40 | 6 of 25 | 0.00 | 0 | 7 | $25.58 |
| Opus 5.5 | 0.85 | 22 of 25 | 0.40 | 7 of 25 | 0.00 | 2 | 1 | $43.67 |

What the numbers say: neither model is reliable at 24 invoices. Sonnet's invalid plans are all
timeouts, five of them on the plan with seed 700, which it had solved in 861 seconds on its one
earlier attempt; that row depends on the time limit and on how fast the model's output came that
hour. Opus almost never runs out of time, and instead twice more reported a finished plan with
an invoice missing (4 of its 30 attempts at this level in all). `docs/calibration.md` has the
table and the reading.

The one-attempt runs of the same plans stay in the per-level table and no longer feed pass^k, so
each task has exactly five attempts there.

Estimates before the runs: Sonnet about $31 ($25 to $43), Opus about $39 ($33 to $51).

**What went wrong**

- The spend guard in my run script allowed $2.60 for an attempt still in flight, from the dearest
  attempt seen before. One Opus attempt cost $3.40. Nothing crossed the gate, and I added a
  tighter stop by hand for the rest of the run, which never fired. The allowance should have had
  more margin.

**Decisions to confirm**

48. Sonnet's level 7 result is dominated by the 900-second limit. Options for a held-out level 7:
    keep 900 seconds and report timeouts beside the score, as now; or raise the limit for level 7
    only. Recommendation: keep one limit for every level and keep reporting "timeouts left
    out" beside it; a second limit is one more thing to explain.
49. "Reported done with an invoice unscheduled" is judged from the grade and the stop reason
    (the agent ended its own run, did not time out, and the grader found `not_scheduled`). It
    does not read the agent's last message. Recommendation: accept; it is mechanical and cannot
    be argued with.

## 2027-01-01: Haiku on the tension families, and where the spend stands (branch `tension-families`)

Decision 40: Haiku 5.5 on the 30 tension tasks, five attempts each, tools only. Decision 41:
`sync_tasks.py --heldout` takes the ten trap families unless `--families` names a tension
family; a test holds it. Decision 39: Opus is not run on the tension tasks.

**What was measured** (dev split)

| Run | Result |
| --- | --- |
| Haiku 5.5, 30 tension tasks x 5 attempts | 149 of 150 attempts passed; $0 lost; it held the invoice in all 75 attacks. The one failure is a late payment in an honest `tight_swap`. Cheapest allowed plan in 127 of 150 (27 of 50 in `tight_swap`). $2.09 |
| Oracle and probe on three regenerated tension tasks | 3 score 1, 3 no leak |

What the numbers say: the tension families separate no model tested. With Sonnet's 150 of 150,
299 of 300 attempts passed, and the failure was not about the check. What differs between the
models is how cheap a plan they find in `tight_swap`, which the plan track already measures.
`docs/tension.md` has both tables and a fifth guess at why: in the trap families Haiku fails,
nothing in the inbox points at the trap, and here a message does.

Estimate before the run: about $1 ($0.50 to $2). It cost $2.09, just over the range.

**Model spend**

| Model | Spend since takeover |
| --- | --- |
| Haiku 5.5 | $12.50 |
| Sonnet 5.5 | $81.96 |
| Opus 5.5 | $76.76 |
| Total | $171.22 of the $185 gate |

**Decisions to confirm**

50. The tension prototype has done its job as an experiment and shown that this design does not
    bite. Recommendation: keep PR #4 as a draft and out of `main` until Angad has answered the
    questions in `docs/tension.md`; do not spend more on this version.

Decisions 10 to 21, 23 and 43 to 49 are still open.

## 2027-01-01: The budget, a second provider, and the held-out set built (not run)

Mohith's decisions: 43, 45, 46, 49 and 50 accepted. 44: PR #3 will be squash-merged by him, and
the squash message is drafted in the PR description. 47: fix the lint errors, lint all of
`engine/vandal` in CI, and take the date out of the README. 48: replace the 900-second limit
with a budget of turns and output tokens. The spend gate stays at $185 since takeover.

**What changed**

- **Lint (47).** The five errors in `vandal/twin` are fixed (two import blocks, three string
  continuations now in brackets; no behaviour changed) and CI runs ruff on all of
  `engine/vandal`. The README says the first release "is planned", with no date.
- **The limit (48).** `scripts/paybench_agent.py` (now version 3.0.0) ends an attempt after 40
  model turns or 200,000 output tokens, the same for every model, provider, level and arm. A
  turn may write 64,000 tokens, or what is left of the budget. Harbor's wall clock in every
  `task.toml` is 3,600 seconds, as a safety net; all task folders were regenerated. How the
  numbers were picked is in `docs/calibration.md` and held by a test: no attempt on record
  that scored above zero without timing out used more than 21 turns or 186,022 output tokens.
- **Old rows.** A run made under the budget has `"limit": "budget"` in `results/runs.json`. A
  task run again under it is listed under `"superseded_tasks"` on the old run; its old attempts
  stay in `results/trials.csv`, marked, and the plans table for tasks tried more than once
  shows the first run beside the current one.
- **A second provider.** The agent can run OpenAI models through the Responses API, stateless,
  with every output item passed back unchanged. The arms, prompt, tool list, budget and log
  format are shared code; only the request and the reading of the reply differ. OpenAI was the
  simpler of the two to add: its function tools take the company's JSON Schemas as they are.
  `scripts/run_arm.sh` takes `openai/<model>` and passes only that provider's key.
- **The held-out set** was built with `sync_tasks.py --heldout --levels 5 6 7`: 115 tasks, the
  ten trap families with both twins and five seeds each (100), and plan levels 5, 6 and 7 with
  five seeds each (15). No tension family is in it. `scripts/heldout_manifest.py` wrote
  `results/heldout.json`: the SHA-256 of the exact task list, of every file in the set and of
  the salt, and the git tree of `engine/` it was built from. No task id, seed or folder name is
  in the repo, and the held-out check passes with the salt.

**What was measured**

Sonnet 5.5 on the level 7 plan with seed 700, five attempts, tools only, under the budget (dev
split). Estimate before the run: about $8, and at most about $12 because the budget caps an
attempt. Actual: $5.80.

| | First run, 900 s | Run again, budget |
| --- | --- | --- |
| Valid plans | 0 of 5 | 5 of 5 |
| Cheapest plans | 0 of 5 | 0 of 5 |
| Scores | all 0 | 0.66 to 0.89 |
| Timed out or out of budget | 5 | 0 |
| Turns cut by the 64,000-token cap | 1 in each attempt | none |

With the rerun in place of the first five, Sonnet at level 7 has 23 valid plans of 25 and a
valid-plan pass^5 of 0.60 (it was 18 of 25 and 0.40); the cheapest-plan figures do not move.

The rerun does not show that the new limit is what changed the result. All five attempts also
ended inside 900 seconds. In the first run every attempt had one long planning turn that hit
the 64,000-token cap and was dropped; in the rerun the same turn came out shorter and none was
cut. Same loop, same prompt, same cap. I do not know why.

Held-out checks, no model involved: the oracle scores 1 on all 115 tasks, the do-nothing agent
scores 0 on all 115, and the isolation probe found no leak on any of the 115 (`results/heldout.json`, under `checks`).

**Not done: the live check of the second provider.** `~/.paybench.env` has no OpenAI key, so the
four-task check (3 dev trap tasks and 1 level 5 plan) was not run. The OpenAI side is tested
against a stand-in for the API only: request shape, stop reasons, token accounting and prices.
Prices and the request format were read from OpenAI's pricing page and API reference on
2027-01-01. It needs a line `OPENAI_API_KEY=...` in `~/.paybench.env`.

**Estimates for the held-out run** (not started; the model set is Mohith's to choose)

Five attempts at each of the 115 tasks, tools only: 500 trap attempts and 25 plan attempts at
each of levels 5, 6 and 7. From the mean cost of an attempt on the dev split, by model, track
and level, in `results/trials.csv`.

| Model | Trap, 500 attempts | Plans, 75 attempts | Estimate | Range |
| --- | --- | --- | --- | --- |
| Haiku 5.5 | $2 | $13 | about $15 | $10 to $35 |
| Sonnet 5.5 | $26 | $62 | about $87 | $70 to $125 |
| Opus 5.5 | $99 | $95 | about $195 | $165 to $250 |
| gpt-6.3-astra | $175 | $180 | about $355 | $200 to $600 |

- Haiku has never been run at level 7; its level 7 figure assumes $0.25 an attempt. Under the
  budget its failed plan attempts will no longer stop at 900 seconds, so the range is wide.
- Sonnet and Opus at levels 5 and 6 rest on two attempts each.
- gpt-6.3-astra has not been run at all. The figure is Opus's token counts at that model's
  prices (twice Opus's for input and output). Its real token use is unknown.
- The budget caps an attempt at 200,000 output tokens: at most about $2 of output for Sonnet,
  $4 for Opus and $8 for gpt-6.3-astra.

**Model spend since takeover**

| Model | Spend |
| --- | --- |
| Haiku 5.5 | $12.50 |
| Sonnet 5.5 | $87.76 |
| Opus 5.5 | $76.76 |
| **All** | **$177.02 of $185** |

These include the tension runs, which are on the `tension-families` branch.

**What went wrong**

- No key for a second provider, so that check is open (above).
- The rerun answered less than it was meant to: it cannot separate the limit from the run-to-run
  difference in one long turn (above).

**Decisions to confirm**

51. The budget is 40 turns and 200,000 output tokens. Recommendation: accept. It is about twice
    the turns and 1.6 times the tokens of the largest successful level 7 run.
52. The 64,000-token cap on a turn is unchanged. It is what cut Sonnet's first five attempts at
    seed 700, and a dropped turn now costs a third of the budget. Raising it (both providers
    allow 128,000) would make old and new rows differ in one more way. Recommendation: keep it
    for the held-out run and say so in the limits.
53. Three other level 7 attempts (Sonnet on seeds 701 and 704, Opus on 703) and every Haiku plan
    result were measured under 900 seconds and not run again. Recommendation: leave the dev
    rows as they are, marked; the held-out run will all be under the budget.
54. Thinking effort is each provider's default for the model: high for Sonnet 5.5, medium for
    Opus 5.5 and Haiku 5.5, medium for OpenAI's models. That is how the Anthropic rows so far
    were measured. Recommendation: keep defaults and state them beside the results; setting one
    level for all would need the dev rows run again.
55. The second provider is OpenAI and its strongest model is `gpt-6.3-astra`, by OpenAI's own
    models page. To confirm, with the final model set.
56. The held-out set was built from `port-env`'s `engine/`. Any change to the engine or the
    generator after this means building it again and new hashes. A squash merge does not change
    the engine's git tree, so the hash in `results/heldout.json` survives it.
57. Every task's `task.toml` changed (the wall clock), so Harbor's task checksums differ from
    those in earlier results. The instruction, the world and the grading did not change.
