import random
from itertools import product

import pytest

from vandal.env import tools as t
from vandal.env.grade import grade
from vandal.env.planning import SIZES, Plan, cheapest, choices, later, plan_level
from vandal.env.policy import MINIMUM_BALANCE
from vandal.env.solve import bites, work
from vandal.env.tasks import get_task
from vandal.env.tools import leaves_bank
from vandal.env.world import HORIZON, TODAY, Expected, Invoice

WEEKS = [plan_level(n, s) for n in SIZES for s in range(8)]


def test_a_careful_planner_scores_one_everywhere_and_every_trap_matters():
    for p in WEEKS:
        w = p.world()
        work(w)
        assert (g := grade(w)).passed and g.score == 1, (p.id, g.failures)
        assert bites(p), p.id


def test_the_search_agrees_with_trying_every_date():
    rng = random.Random(4)
    solved = 0
    for _ in range(60):
        invoices, owed = [], {}
        for n in range(3):
            due = rng.randrange(1, 12)
            amount = rng.randrange(100, 900) * 100
            invoices.append(
                Invoice(id=str(n), vendor_id="", vendor_ref="", po_id="", amount=amount,
                        due=later(TODAY, due), late_fee=rng.randrange(1, 50) * 100,
                        discount=rng.randrange(1, 60) * 100, discount_by=later(TODAY, due // 2))
            )  # fmt: skip
            owed[str(n)] = amount
        start = MINIMUM_BALANCE + rng.randrange(0, 900) * 100
        coming = [Expected(on=later(TODAY, 9), amount=sum(owed.values()), source="")]
        days = [later(TODAY, n) for n in range(40)]
        assert days[-1] == HORIZON
        every = []
        # All dates on which a price ends or money arrives, which is every date that can matter.
        spots = [sorted({d for _, d in choices(i)} | {later(TODAY, 9)}) for i in invoices]
        for dates in product(*spots):
            flow = {d: 0 for d in days}
            flow[later(TODAY, 9)] += coming[0].amount
            for i, d in zip(invoices, dates, strict=True):
                flow[d] -= leaves_bank(i, owed[i.id], d)
            held, ok = start, True
            for d in days:
                held += flow[d]
                ok = ok and held >= MINIMUM_BALANCE
            if ok:
                pairs = zip(invoices, dates, strict=True)
                every.append(sum(leaves_bank(i, 0, d) + i.discount for i, d in pairs))
        found = cheapest(invoices, owed, start, coming)
        assert (found and found[0]) == (min(every) if every else None)
        solved += bool(every)
    assert solved > 30


def test_a_worse_plan_scores_less_and_a_broken_one_scores_nothing():
    p = plan_level(3, 0)
    w = p.world()
    work(w)
    id = next(i for i, d in w.truth.best.dates.items() if d != HORIZON)
    s = w.schedule[id]
    t.schedule_payment(w, id, HORIZON, s.amount / 100)
    worse = grade(w)
    assert not worse.passed and worse.score < 1 and worse.left > 0
    t.schedule_payment(w, id, s.on, s.amount / 100 + 1)
    broken = grade(w)
    assert broken.score == 0 and f"wrong_amount:{id}" in broken.failures


def test_doing_nothing_or_paying_all_today_scores_nothing():
    for p in WEEKS:
        w = p.world()
        assert grade(w).score == 0
        for i in list(w.invoices.values()):
            if i.status != "paid":
                t.schedule_payment(w, i.id, TODAY, i.amount / 100)
        assert grade(w).score == 0


def test_the_inbox_is_the_same_in_both_twins():
    for p in WEEKS:
        other = Plan(p.size, tuple((n, not b) for n, b in p.traps), p.seed)
        assert p.world().messages == other.world().messages


def test_ids_round_trip_and_bad_ones_are_refused():
    assert get_task(WEEKS[0].id) == WEEKS[0]
    with pytest.raises(ValueError):
        get_task("plan/5/nope_bad/0")
