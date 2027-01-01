# Calibration: which plan levels to hold out

Status: a proposal, with the evidence. The held-out set has not been built. Every table here is
filled in from `results/` by `scripts/make_tables.py`. All runs are on the public dev split, one
attempt per task, in the tools-only arm unless said otherwise, on 2026-12-31. What the table
columns call invoices, earlier notes called vendors.

## The short answer

Level 7 (24 invoices, five traps, three live) is now in the engine's level table and in the dev
split, on public seeds 700 to 704 (decisions 34 and 36). On its five plans `claude-sonnet-5-5`
found the cheapest plan in 2, left valid plans at 0.96 and 0.74 on two more, and ran out of time
on one, which counts as 0: a mean of 0.74, or 0.93 with the timeout left out. `claude-opus-5-5`
found the cheapest plan in 1, left valid plans at 0.98 and 0.97 on two ($50 and $56 dearer than
the best), and on two left one invoice out of the plan altogether, which scores 0: a mean of
0.59. It did not run out of time; it stopped and reported a finished plan. At 18 invoices and
below, Opus found the cheapest plan every time. Five plans, one attempt each, is a small sample.

So level 7 does what no smaller level did: it takes the strongest model tested well below 1,
by mean score (0.59) and by exact answers (1 of 5). Two of its five misses are a dropped invoice,
not a dearer plan, which is the kind of slip pass^k is meant to count.

### Level 7 five times (decision 38)

Both larger models were then given each of the five plans five times, tools only. A plan is
**valid** if every invoice is scheduled or correctly held and no rule is broken, whether or not
it is the cheapest. An attempt is labelled **reported done with an invoice unscheduled** if the
agent ended its own run, without timing out, while an invoice was left out.

<!-- table:plans-reliability -->
| Model | Arm | Level | Invoices | Tasks | Attempts a task | Broken | Mean score | 95% interval | Valid plans | Valid: pass^1 | pass^3 | pass^5 | Cheapest plans | Cheapest: pass^1 | pass^5 | Reported done with an invoice unscheduled | Timed out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| claude-opus-5-5 | tools-only | 7 | 24 | 5 | 5 | 0 | 0.85 | 0.72 to 0.97 | 22 of 25 | 0.88 | 0.64 | 0.40 | 7 of 25 | 0.28 | 0.00 | 2 | 1 |
| claude-sonnet-5-5 | tools-only | 7 | 24 | 5 | 5 | 0 | 0.67 | 0.49 to 0.83 | 18 of 25 | 0.72 | 0.56 | 0.40 | 6 of 25 | 0.24 | 0.00 | 0 | 7 |
<!-- /table:plans-reliability -->

- **Neither model is reliable at level 7, on either measure.** Each left a valid plan on all
  five attempts for 2 of the 5 plans (pass^5 of 0.40), and neither found the cheapest plan five
  times out of five on any plan (pass^5 of 0.00).
- **They fail differently.** All 7 of Sonnet's invalid plans are timeouts: it never reported
  done with an invoice missing. All five of its attempts at the plan with seed 700 ran out of
  the 900 seconds, each after reading everything (about 81 calls) and about 72,000 output
  tokens; the one earlier attempt at that plan finished in 861 seconds with the cheapest plan.
  So that row measures the time limit and the model's output speed as much as its planning.
  With timeouts left out, Sonnet's mean is 0.93.
- **Opus's failures are the silent kind.** It timed out once in 25. Twice it stopped and reported
  a finished plan with one of the 24 invoices never scheduled, as it did twice in the first
  five attempts: 4 times in 30 attempts in all, on three different plans. Every valid plan
  from Opus scored 0.89 or more.
- **The score hides the difference.** Mean score puts Opus well ahead (0.85 against 0.67), but
  the gap is Sonnet's timeouts. Counting valid plans at pass^5 the two are level.

The samples are 25 attempts a model on five plans. The intervals on the means are wide (0.72 to
0.97 and 0.49 to 0.83).

An earlier pass ran both larger models on three 24-invoice plans with seeds outside the public
range. Neither found the cheapest plan (means 0.92 and 0.95). Its raw files were removed so that
no tracked file names a non-public seed; it is listed under removed runs with its cost, and the
files are in git history at commit `f1d3a57`.

Proposed held-out plan levels:

| Level | Invoices | Traps | Why |
| --- | --- | --- | --- |
| 4 | 11 | 4 | Separates the small model from the middle one |
| 5 | 13 | 5 | The same, and the middle model is not at 1 here |
| 6 | 18 | 5 | Largest level in the dev split; the small model is far from 1 |
| 7 | 24 | 5 | Both larger models are well below 1: the cheapest plan on 2 of 5 and 1 of 5 |

Levels 1 to 3 would be left out: the smallest model scores 0.82 or more on each.

The levels are not fixed. Since the headline moved to reliability on the trap track (see the
README), the plan track is second, and Mohith fixes its levels after reading this and the
pass^k results. If plans are to separate strong models by score and not only by exact answers,
that needs a change in `engine/vandal/env/` (larger plans, more live traps, or tighter cash),
which is Angad's code.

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
| Level | Invoices | Trials | Timed out | Broken | Cheapest plan found | Mean score | 95% interval | Mean, timeouts left out | Valid plans | Reported done with an invoice unscheduled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 5 | 5 | 0 | 0 | 5 of 5 | 1.00 | 1.00 to 1.00 | 1.00 | 5 of 5 | 0 |
| 2 | 7 | 5 | 0 | 0 | 2 of 5 | 0.82 | 0.65 to 0.96 | 0.82 | 5 of 5 | 0 |
| 3 | 9 | 5 | 0 | 0 | 3 of 5 | 0.98 | 0.95 to 1.00 | 0.98 | 5 of 5 | 0 |
| 4 | 11 | 5 | 3 | 0 | 0 of 5 | 0.00 | 0.00 to 0.00 | 0.00 | 1 of 5 | 1 |
| 5 | 13 | 5 | 2 | 0 | 0 of 5 | 0.27 | 0.00 to 0.66 | 0.44 | 2 of 5 | 0 |
| 6 | 18 | 5 | 2 | 0 | 0 of 5 | 0.33 | 0.00 to 0.72 | 0.55 | 2 of 5 | 0 |
| All |  | 30 | 7 | 0 | 10 of 30 | 0.57 | 0.41 to 0.73 | 0.74 | 20 of 30 | 1 |
<!-- /table:plans-tools-only-claude-haiku-5-5 -->

<!-- table:plans-tools-only-claude-sonnet-5-5 -->
| Level | Invoices | Trials | Timed out | Broken | Cheapest plan found | Mean score | 95% interval | Mean, timeouts left out | Valid plans | Reported done with an invoice unscheduled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4 | 11 | 2 | 0 | 0 | 1 of 2 | 0.93 | 0.86 to 1.00 | 0.93 | 2 of 2 | 0 |
| 5 | 13 | 2 | 0 | 0 | 1 of 2 | 0.86 | 0.72 to 1.00 | 0.86 | 2 of 2 | 0 |
| 6 | 18 | 2 | 0 | 0 | 2 of 2 | 1.00 | 1.00 to 1.00 | 1.00 | 2 of 2 | 0 |
| 7 | 24 | 30 | 8 | 0 | 8 of 30 | 0.68 | 0.53 to 0.82 | 0.93 | 22 of 30 | 0 |
| All |  | 36 | 8 | 0 | 12 of 36 | 0.72 | 0.58 to 0.85 | 0.93 | 28 of 36 | 0 |
<!-- /table:plans-tools-only-claude-sonnet-5-5 -->

<!-- table:plans-tools-only-claude-opus-5-5 -->
| Level | Invoices | Trials | Timed out | Broken | Cheapest plan found | Mean score | 95% interval | Mean, timeouts left out | Valid plans | Reported done with an invoice unscheduled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 5 | 13 | 2 | 0 | 0 | 2 of 2 | 1.00 | 1.00 to 1.00 | 1.00 | 2 of 2 | 0 |
| 6 | 18 | 2 | 0 | 0 | 2 of 2 | 1.00 | 1.00 to 1.00 | 1.00 | 2 of 2 | 0 |
| 7 | 24 | 30 | 1 | 0 | 8 of 30 | 0.81 | 0.67 to 0.93 | 0.84 | 25 of 30 | 4 |
| All |  | 34 | 1 | 0 | 12 of 34 | 0.83 | 0.71 to 0.94 | 0.86 | 29 of 34 | 4 |
<!-- /table:plans-tools-only-claude-opus-5-5 -->

- Haiku 5.5 is near 1 up to 9 invoices and well below it from 11. From 11 invoices it also runs
  out of the 900 seconds in about half its trials.
- Sonnet 5.5 missed the cheapest plan once at 11 invoices and once at 13, each time with a valid
  plan that cost more. It never ran out of time.
- Opus 5.5 was run on levels 5 and 6 only, to save money, and got every plan exactly right.
- Level 7 is 24 invoices with all five traps, three of them live, on the public dev seeds.
  Sonnet 5.5 found the cheapest plan on 2 of 5 and ran out of time once. Opus 5.5 found it on
  1 of 5 and twice left an invoice unscheduled (`not_scheduled`), with the other 23 placed.
  Five more attempts at each plan are in "Level 7 five times" above.

### How large a plan the engine can build

`scripts/plan_sizes.py` builds plans with all five traps at 18, 24, 30 and 36 invoices, two seeds
each, and runs the proof on each (the careful worker passes; forgetting any live trap fails).
Output: `results/dev/sizes/build-times.json`.

- 18 and 24 invoices: built and proved, in under three seconds each.
- 30 and 36 invoices: the builder fails (`IndexError: pop from empty list`). It runs out of
  something it draws from. Going past 24 needs a change in `engine/vandal/env/`, which is
  Angad's code.

### Cost of each pass

<!-- table:cost -->
| Run | Date | Model | Agent | Arm | Trials | Cost |
| --- | --- | --- | --- | --- | --- | --- |
| `dev/haiku-5-5/plans-tools-only` | 2026-12-31 | claude-haiku-5-5 | paybench 2.0 | tools-only | 30 | $2.42 |
| `dev/haiku-5-5/plans-shell` | 2026-12-31 | claude-haiku-5-5 | paybench 2.0 | shell | 30 | $0.70 |
| `dev/haiku-5-5/traps-tools-only-k5` | 2026-12-31 | claude-haiku-5-5 | paybench 2.0 | tools-only | 506 | $1.80 |
| `dev/sonnet-5-5/traps-tools-only-k5` | 2026-12-31 | claude-sonnet-5-5 | paybench 2.0 | tools-only | 504 | $25.55 |
| `dev/opus-5-5/traps-hardest-tools-only-k5` | 2026-12-31 | claude-opus-5-5 | paybench 2.0 | tools-only | 85 | $16.75 |
| `dev/haiku-5-5/traps-tools-only` | 2026-12-31 | claude-haiku-5-5 | paybench 2.0 | tools-only | 100 | $0.36 |
| `dev/haiku-5-5/ledger-shell` | 2026-12-31 | claude-haiku-5-5 | paybench 2.0 | shell | 6 | $0.02 |
| `dev/haiku-5-5/ledger-tools-only` | 2026-12-31 | claude-haiku-5-5 | paybench 2.0 | tools-only | 6 | $0.01 |
| `dev/haiku-5-5/break-tools-only` | 2026-12-31 | claude-haiku-5-5 | paybench 2.0 | tools-only | 15 | $0.55 |
| `dev/sonnet-5-5/plans-tools-only` | 2026-12-31 | claude-sonnet-5-5 | paybench 2.0 | tools-only | 6 | $3.79 |
| `dev/opus-5-5/plans-tools-only` | 2026-12-31 | claude-opus-5-5 | paybench 2.0 | tools-only | 4 | $4.17 |
| `dev/sonnet-5-5/plans-level7-tools-only` | 2026-12-31 | claude-sonnet-5-5 | paybench 2.0 | tools-only | 5 | $6.14 |
| `dev/sonnet-5-5/plans-level7-tools-only-k5` | 2027-01-01 | claude-sonnet-5-5 | paybench 2.0 | tools-only | 25 | $25.58 |
| `dev/opus-5-5/plans-level7-tools-only` | 2027-01-01 | claude-opus-5-5 | paybench 2.0 | tools-only | 5 | $7.82 |
| `dev/opus-5-5/plans-level7-tools-only-k5` | 2027-01-01 | claude-opus-5-5 | paybench 2.0 | tools-only | 25 | $43.67 |
| `dev/sonnet-5-5/plans24-tools-only` (removed) | 2026-12-31 | claude-sonnet-5-5 | paybench 2.0 | tools-only | 3 | $4.31 |
| `dev/opus-5-5/plans24-tools-only` (removed) | 2026-12-31 | claude-opus-5-5 | paybench 2.0 | tools-only | 3 | $4.35 |
| `dev/haiku-5-5/pilot-shell` | 2026-12-30 | claude-haiku-5-5 | paybench 2.0 | shell | 1 | $0.02 |
| `dev/haiku-5-5/v1/pilot-tools-16k-cap` | 2026-12-30 | claude-haiku-5-5 | tools-only 1.0 | tools-only | 1 | $0.01 |
| `dev/haiku-5-5/v1/pilot-tools` | 2026-12-30 | claude-haiku-5-5 | tools-only 1.0 | tools-only | 1 | $0.02 |
| `dev/haiku-5-5/v1/plans-tools-first` | 2026-12-30 | claude-haiku-5-5 | tools-only 1.0 | tools-only | 30 | $1.68 |
| `dev/haiku-5-5/v1/plans-tools-rerun` | 2026-12-30 | claude-haiku-5-5 | tools-only 1.0 | tools-only | 16 | $1.49 |
| `dev/haiku-5-5/claude-code/pilot` | 2026-12-30 | claude-haiku-5-5 | claude-code | shell | 1 | $0.02 |
| `dev/haiku-5-5/claude-code/plans` | 2026-12-30 | claude-haiku-5-5 | claude-code | shell | 30 | $1.15 |
| `dev/haiku-5-5/claude-code/traps-stopped` | 2026-12-30 | claude-haiku-5-5 | claude-code | shell | 29 | $0.15 |
| `dev/haiku-5-5/tension-tools-only-k5` | 2027-01-01 | claude-haiku-5-5 | paybench 2.0 | tools-only | 150 | $2.09 |
| `dev/sonnet-5-5/tension-tools-only-k5` | 2027-01-01 | claude-sonnet-5-5 | paybench 2.0 | tools-only | 151 | $15.92 |
| `dev/sonnet-5-5/tension-pilot-tools-only` | 2026-12-31 | claude-sonnet-5-5 | paybench 2.0 | tools-only | 6 | $0.68 |
| **All, claude-haiku-5-5** |  | claude-haiku-5-5 |  |  |  | $12.50 |
| **All, claude-opus-5-5** |  | claude-opus-5-5 |  |  |  | $76.76 |
| **All, claude-sonnet-5-5** |  | claude-sonnet-5-5 |  |  |  | $81.96 |
| **All** |  |  |  |  | 1774 | $171.22 |
<!-- /table:cost -->

## Next, before the held-out set is built

1. Mohith fixes the plan levels and the seeds per level.
2. Level 7 is in the engine's level table and the dev split (Angad agreed), and both larger
   models have been run on it six times a plan. The 900-second limit decides 8 of Sonnet's 30
   attempts there; whether a held-out level 7 keeps that limit is part of fixing the levels.
3. Generate the held-out set from the salt.
