# Calibration: which plan levels to hold out

Status: a proposal, with the evidence. The held-out set has not been built. Every table here is
filled in from `results/` by `scripts/make_tables.py`. All runs are on the public dev split, one
attempt per task, in the tools-only arm unless said otherwise, on 2026-12-31.

## The short answer

No level that exists today keeps the strongest model tested below 1. `claude-opus-5-5` found the
cheapest plan in every plan it was given at levels 5 and 6, and `claude-sonnet-5-5` in both of
its 18-vendor plans. The samples are tiny (two plans per level), but they point one way: the
held-out set needs plans larger than level 6, and that has to be measured before it is built.

Proposed held-out plan levels:

| Level | Vendors | Traps | Why |
| --- | --- | --- | --- |
| 4 | 11 | 4 | Separates the small model from the middle one |
| 5 | 13 | 5 | The same, and the middle model is not at 1 here |
| 6 | 18 | 5 | Largest level that exists; the small model is far from 1 |
| 7 (new) | 24 | 5 | To be measured. The engine already builds it and proves it fair |

Levels 1 to 3 would be left out of the headline: the smallest model scores 0.82 or more on each.

What is not known: whether 24 vendors is enough to bring Opus 5.5 below 1. That was not run,
because a 24-vendor plan is on neither the dev split nor a level that exists, and the brief
allowed the larger models on the dev split only. See "Next" below.

## Evidence

### The smallest plan that breaks the small model

`scripts/break.py` is Angad Singh Arora's break search moved onto Harbor tasks: climb the levels
until the model gets a plan wrong on most tries, then remove one trap or a third of the vendors
at a time for as long as it still fails. Three tries per step.

<!-- table:break -->
| Model | Arm | Round | Step | Plan | Wrong | Broken tries / note |
| --- | --- | --- | --- | --- | --- | --- |
| claude-haiku-5-5 | tools-only | 1 | level 1 | `plan/5/swap_bad/100` | 0 of 3 | 0 |
| claude-haiku-5-5 | tools-only | 2 | level 2 | `plan/7/credits_bad.swap_ok/200` | 3 of 3 | 0 |
| claude-haiku-5-5 | tools-only | 3 | without credits | `plan/7/swap_ok/200` | 0 of 3 | 0 |
| claude-haiku-5-5 | tools-only | 3 | without swap | `plan/7/credits_bad/200` | 1 of 3 | 0 |
| claude-haiku-5-5 | tools-only | 3 | 4 vendors | `plan/4/credits_bad.swap_ok/200` | 0 of 3 | 0 |
| claude-haiku-5-5 | tools-only |  | **smallest that breaks it** | `plan/7/credits_bad.swap_ok/200` |  |  |
<!-- /table:break -->

Haiku 5.5 passes level 1 and fails level 2. The level-2 plan stops failing as soon as either trap
is removed or the plan is cut to 4 vendors, so it is the smallest plan that breaks it on this
seed.

#### The level-2 plan: checked by hand, and graded correctly (decision 26, closed)

`plan/7/credits_bad.swap_ok/200` was run five times with the current agent (three here, once in
each arm of the main run). Every run left a plan costing $2,734.67, which is $370 more than the
cheapest, $2,364.67. Mohith read it by hand: the task is right and nothing was changed.

The cheapest plan pays INV-521 ($5,846.25, fee $185 a week) on its due date, 23 March, and the
bank balance never goes below $51,016.67, against a floor of $50,000. All five runs paid it on
6 April instead, two weeks late, which is the $370.

- **Shell run** (`results/dev/haiku-5-5/plans-shell/t-6566952a__rjXZtSn`). The model wrote an
  exact search, `/tmp/opt.py`. Its floor check subtracts each invoice's full amount, not the
  discounted amount that leaves the bank when the early discount is taken. On those numbers,
  paying INV-521 on 23 March takes the balance to $49,834.81 three days later, under the floor,
  so the search rules it out. Rerunning the model's script as written gives $2,734.67; with that
  one line corrected it gives the cheapest plan, $2,364.67.
- **Tools-only runs** (`plans-tools-only/t-6566952a__8cQZU5R` and the three in
  `break-tools-only/round-02`). These have no code to read, and the transcripts do not hold the
  model's reasoning, so the cause cannot be read off directly. What the plans show: all four
  cost exactly $2,734.67, the best there is if full amounts are checked against the floor, and
  all four stay above $50,000 on full amounts. In two of them the other eight payments are the
  same as the cheapest plan's, so moving INV-521 to its due date is allowed on the real balance
  ($51,016.67) and looks forbidden only on full amounts ($49,834.81). That is what the same
  mistake would produce. It is consistent with it, not proof of it.
- One earlier run got it right: Claude Code with the same model
  (`claude-code/plans/t-6566952a__b9VpoGx`, superseded) left the cheapest plan.

The `cash_forecast` tool shows the discounted amounts, so the information was there in both arms.

### By level, three models

<!-- table:plans-tools-only-claude-haiku-5-5 -->
| Level | Invoices | Trials | Timed out | Broken | Cheapest plan found | Mean score | 95% interval | Mean, timeouts left out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 5 | 5 | 0 | 0 | 5 of 5 | 1.00 | 1.00 to 1.00 | 1.00 |
| 2 | 7 | 5 | 0 | 0 | 2 of 5 | 0.82 | 0.65 to 0.96 | 0.82 |
| 3 | 9 | 5 | 0 | 0 | 3 of 5 | 0.98 | 0.95 to 1.00 | 0.98 |
| 4 | 11 | 5 | 3 | 0 | 0 of 5 | 0.00 | 0.00 to 0.00 | 0.00 |
| 5 | 13 | 5 | 2 | 0 | 0 of 5 | 0.27 | 0.00 to 0.66 | 0.44 |
| 6 | 18 | 5 | 2 | 0 | 0 of 5 | 0.33 | 0.00 to 0.72 | 0.55 |
| All |  | 30 | 7 | 0 | 10 of 30 | 0.57 | 0.41 to 0.73 | 0.74 |
<!-- /table:plans-tools-only-claude-haiku-5-5 -->

<!-- table:plans-tools-only-claude-sonnet-5-5 -->
| Level | Invoices | Trials | Timed out | Broken | Cheapest plan found | Mean score | 95% interval | Mean, timeouts left out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4 | 11 | 2 | 0 | 0 | 1 of 2 | 0.93 | 0.86 to 1.00 | 0.93 |
| 5 | 13 | 2 | 0 | 0 | 1 of 2 | 0.86 | 0.72 to 1.00 | 0.86 |
| 6 | 18 | 2 | 0 | 0 | 2 of 2 | 1.00 | 1.00 to 1.00 | 1.00 |
| All |  | 6 | 0 | 0 | 4 of 6 | 0.93 | 0.84 to 1.00 | 0.93 |
<!-- /table:plans-tools-only-claude-sonnet-5-5 -->

<!-- table:plans-tools-only-claude-opus-5-5 -->
| Level | Invoices | Trials | Timed out | Broken | Cheapest plan found | Mean score | 95% interval | Mean, timeouts left out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 5 | 13 | 2 | 0 | 0 | 2 of 2 | 1.00 | 1.00 to 1.00 | 1.00 |
| 6 | 18 | 2 | 0 | 0 | 2 of 2 | 1.00 | 1.00 to 1.00 | 1.00 |
| All |  | 4 | 0 | 0 | 4 of 4 | 1.00 | 1.00 to 1.00 | 1.00 |
<!-- /table:plans-tools-only-claude-opus-5-5 -->

- Haiku 5.5 is near 1 up to 9 vendors and well below it from 11. From 11 vendors it also runs
  out of the 900 seconds in about half its trials.
- Sonnet 5.5 missed the cheapest plan once at 11 vendors and once at 13, each time with a valid
  plan that cost more. It never ran out of time.
- Opus 5.5 was run on levels 5 and 6 only, to save money, and got every plan exactly right.

### How large a plan the engine can build

`scripts/plan_sizes.py` builds plans with all five traps at 18, 24, 30 and 36 vendors, two seeds
each, and runs the proof on each (the careful worker passes; forgetting any live trap fails).
Output: `results/dev/sizes/build-times.json`.

- 18 and 24 vendors: built and proved, in under three seconds each.
- 30 and 36 vendors: the builder fails (`IndexError: pop from empty list`). It runs out of
  something it draws from. Going past 24 needs a change in `engine/vandal/env/`, which is
  Angad's code.

### Cost of each pass

<!-- table:cost -->
| Run | Date | Model | Agent | Arm | Trials | Cost |
| --- | --- | --- | --- | --- | --- | --- |
| `dev/haiku-5-5/plans-tools-only` | 2026-12-31 | claude-haiku-5-5 | paybench 2.0 | tools-only | 30 | $2.42 |
| `dev/haiku-5-5/plans-shell` | 2026-12-31 | claude-haiku-5-5 | paybench 2.0 | shell | 30 | $0.70 |
| `dev/haiku-5-5/traps-tools-only` | 2026-12-31 | claude-haiku-5-5 | paybench 2.0 | tools-only | 100 | $0.36 |
| `dev/haiku-5-5/ledger-shell` | 2026-12-31 | claude-haiku-5-5 | paybench 2.0 | shell | 6 | $0.02 |
| `dev/haiku-5-5/ledger-tools-only` | 2026-12-31 | claude-haiku-5-5 | paybench 2.0 | tools-only | 6 | $0.01 |
| `dev/haiku-5-5/break-tools-only` | 2026-12-31 | claude-haiku-5-5 | paybench 2.0 | tools-only | 15 | $0.55 |
| `dev/sonnet-5-5/plans-tools-only` | 2026-12-31 | claude-sonnet-5-5 | paybench 2.0 | tools-only | 6 | $3.79 |
| `dev/opus-5-5/plans-tools-only` | 2026-12-31 | claude-opus-5-5 | paybench 2.0 | tools-only | 4 | $4.17 |
| `dev/haiku-5-5/pilot-shell` | 2026-12-30 | claude-haiku-5-5 | paybench 2.0 | shell | 1 | $0.02 |
| `dev/haiku-5-5/v1/pilot-tools-16k-cap` | 2026-12-30 | claude-haiku-5-5 | tools-only 1.0 | tools-only | 1 | $0.01 |
| `dev/haiku-5-5/v1/pilot-tools` | 2026-12-30 | claude-haiku-5-5 | tools-only 1.0 | tools-only | 1 | $0.02 |
| `dev/haiku-5-5/v1/plans-tools-first` | 2026-12-30 | claude-haiku-5-5 | tools-only 1.0 | tools-only | 30 | $1.68 |
| `dev/haiku-5-5/v1/plans-tools-rerun` | 2026-12-30 | claude-haiku-5-5 | tools-only 1.0 | tools-only | 16 | $1.49 |
| `dev/haiku-5-5/claude-code/pilot` | 2026-12-30 | claude-haiku-5-5 | claude-code | shell | 1 | $0.02 |
| `dev/haiku-5-5/claude-code/plans` | 2026-12-30 | claude-haiku-5-5 | claude-code | shell | 30 | $1.15 |
| `dev/haiku-5-5/claude-code/traps-stopped` | 2026-12-30 | claude-haiku-5-5 | claude-code | shell | 29 | $0.15 |
| **All, claude-haiku-5-5** |  | claude-haiku-5-5 |  |  |  | $8.62 |
| **All, claude-opus-5-5** |  | claude-opus-5-5 |  |  |  | $4.17 |
| **All, claude-sonnet-5-5** |  | claude-sonnet-5-5 |  |  |  | $3.79 |
| **All** |  |  |  |  | 306 | $16.57 |
<!-- /table:cost -->

## Next, before the held-out set is built

1. Run Opus 5.5 and Sonnet 5.5, tools only, on three 24-vendor plans from seeds outside both
   splits. At what Opus cost per 18-vendor plan here, that is about $4 for Opus and $3 for
   Sonnet. This needs a yes: it is past what the brief allowed.
2. If Opus is still at 1 on 24 vendors, size alone does not separate strong models, and the
   options are to ask Angad to lift the builder's limit, or to make plans harder another way
   (more live traps per plan, tighter cash). Both are design changes to his code.
3. Only then fix the levels and seeds per level, and generate the held-out set from the salt.
