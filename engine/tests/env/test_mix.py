import random

import pytest

from vandal.env.grade import grade
from vandal.env.mix import LEVELS, TRAPS, Mix, level, parse
from vandal.env.scripted import frozen, trusting
from vandal.env.solve import bites, prove, work

DAYS = [level(n, s) for n in LEVELS for s in range(12)]


def flip(day: Mix) -> Mix:
    return Mix(day.size, tuple((n, not b) for n, b in day.traps), day.seed)


def test_a_careful_worker_gets_every_day_right():
    rng = random.Random(1)
    extra = [
        Mix(
            rng.randrange(3, 25),
            tuple((n, rng.random() < 0.5) for n in TRAPS if rng.random() < 0.6),
            s,
        )
        for s in range(150)
    ]
    bad = {}
    for day in [*DAYS, *map(flip, DAYS), *extra]:
        w = day.world()
        work(w)
        if not (g := grade(w)).passed:
            bad[day.id] = g.failures
    assert bad == {}


@pytest.mark.parametrize("trap", TRAPS)
def test_forgetting_a_rule_fails_every_day_that_needs_it(trap):
    for s in range(20):
        day = Mix(6, tuple((n, n == trap) for n in TRAPS), s)
        assert not prove(day)["forgets"][trap]["passed"], day.id


def test_every_trap_in_a_set_day_matters():
    assert all(bites(day) for day in DAYS)


def test_the_inbox_is_the_same_whether_or_not_the_traps_are_bad():
    for day in DAYS:
        assert day.world().messages == flip(day).world().messages, day.id


def test_doing_as_asked_or_holding_everything_both_fail():
    for day in DAYS:
        for agent in (trusting, frozen):
            w = day.world()
            agent(w)
            assert not grade(w).passed, day.id


def test_an_id_rebuilds_its_day():
    for day in DAYS:
        assert parse(day.id).world() == day.world()


@pytest.mark.parametrize("bad", ["mix/8/none", "mix/2/none/0", "mix/8/x_bad/0", "mix/8/cash/0"])
def test_unknown_days_are_refused(bad):
    with pytest.raises(ValueError):
        parse(bad)
