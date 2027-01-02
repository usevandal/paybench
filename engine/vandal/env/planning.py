"""Weeks to plan rather than a day to clear: too little cash, and the cheapest order to pay in.

The rules do not say what to do, only what a plan costs. The best plan is found by exact search, so
a model is scored by the dollars it leaves on the table. The traps from `mix` sit underneath: a plan
built on a wrong amount, or that pays a thief on time, is still wrong.
"""

import random
from dataclasses import dataclass
from datetime import date, timedelta

from vandal.env.mix import TRAPS, Day
from vandal.env.policy import MINIMUM_BALANCE, PLAN_JOB, PLAN_POLICY
from vandal.env.tools import leaves_bank
from vandal.env.world import HORIZON, OPENING, TODAY, Best, Expected, Invoice, World

PLAN_TRAPS = ("tiers", "credits", "overpaid", "split", "swap")


def later(day: str, days: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def cost(inv: Invoice, on: str) -> int:
    """What paying on this date costs beyond the cheapest possible."""
    return leaves_bank(inv, 0, on) + (inv.discount or 0)


def choices(inv: Invoice) -> list[tuple[int, str]]:
    """The dates worth considering, cheapest first. Within one price it never helps to pay early,
    so only the last day at each price matters."""
    days = {later(inv.due, 7 * n) for n in range(7)}
    if inv.discount:
        days.add(inv.discount_by)
    days = {min(d, HORIZON) for d in days if d >= TODAY}
    best: dict[int, str] = {}
    for d in sorted(days):
        best[cost(inv, d)] = d
    return sorted((c, d) for c, d in best.items())


def cheapest(
    invoices: list[Invoice], owed: dict[str, int], start: int, expected: list[Expected]
) -> tuple[int, dict[str, str]] | None:
    """The least costly plan that keeps the balance up. None if no plan works, or if the search is
    not finished within its step limit.

    The balance only falls between one receipt and the next, so it need only be checked just before
    each receipt and at the end. That leaves a handful of limits. Branch and bound is exact; the
    bound prices each limit (Lagrange multipliers), and any prices give a valid bound."""
    arrivals = sorted({e.on for e in expected if e.on > TODAY})
    spans = [TODAY, *arrivals]
    room = [start + sum(e.amount for e in expected if e.on <= d) - MINIMUM_BALANCE for d in spans]
    if min(room) < 0:
        return None
    count = len(room)

    def span(d: str) -> int:
        return sum(a <= d for a in arrivals)

    # Hardest to place first.
    order = sorted(invoices, key=lambda i: -owed[i.id])
    moves = [
        [(c, span(d), leaves_bank(i, owed[i.id], d), d) for c, d in choices(i)] for i in order
    ]
    simple = [greedy(invoices, owed, start, expected, key(owed)) for key in RULES.values()]
    top = min((s for s in simple if s is not None), default=10**12) + 1

    # `held[s]` is the price of a cent leaving in span s: it uses up that limit and all later ones.
    prices, best_prices, best_bound = [0.0] * count, [0.0] * count, float("-inf")
    pace, stuck = 1.0, 0
    for _ in range(400):
        held = [sum(prices[s:]) for s in range(count)]
        bound, used = -sum(p * r for p, r in zip(prices, room, strict=True)), [0] * count
        for options in moves:
            c, s, pays, _ = min(options, key=lambda o: o[0] + held[o[1]] * o[2])
            bound += c + held[s] * pays
            for k in range(s, count):
                used[k] += pays
        if bound > best_bound + 1e-6:
            best_bound, best_prices, stuck = bound, prices, 0
        elif (stuck := stuck + 1) >= 15:
            pace, stuck = pace / 2, 0
        over = [u - r for u, r in zip(used, room, strict=True)]
        size = sum(o * o for o in over)
        if not size:
            break
        step = pace * max(1.0, min(top, 10**7) - bound) / size
        prices = [max(0.0, p + step * o) for p, o in zip(prices, over, strict=True)]

    held = [sum(best_prices[s:]) for s in range(count)]
    priced = [
        sorted((c + held[s] * pays, c, s, pays, d) for c, s, pays, d in options)
        for options in moves
    ]
    rest = [0.0] * (len(order) + 1)
    for n in range(len(order) - 1, -1, -1):
        rest[n] = rest[n + 1] + priced[n][0][0]
    base = -sum(p * r for p, r in zip(best_prices, room, strict=True))
    best: list = [top, None]
    steps = 0

    def place(n: int, spent: int, bound: float, room: list[int], chosen: list[str]) -> None:
        nonlocal steps
        steps += 1
        if steps > 300_000:
            raise TimeoutError
        if n == len(order):
            if spent < best[0]:
                best[0], best[1] = spent, list(chosen)
            return
        for price, c, s, pays, d in priced[n]:
            # Costs are whole cents, so a plan must beat the best one by at least one.
            if bound + price + rest[n + 1] > best[0] - 1 + 1e-3:
                break  # sorted: the others are no better
            if min(room[s:]) >= pays:
                left = room[:s] + [r - pays for r in room[s:]]
                place(n + 1, spent + c, bound + price, left, [*chosen, d])

    try:
        place(0, 0, base, room, [])
    except TimeoutError:
        return None
    if best[1] is None:
        return None
    return best[0], {i.id: d for i, d in zip(order, best[1], strict=True)}


def greedy(invoices, owed, start, expected, key) -> int | None:
    """What a simple rule costs: in some order, give each invoice the cheapest date that fits."""
    days = sorted({TODAY, *(e.on for e in expected), *(d for i in invoices for _, d in choices(i))})
    room = {d: start + sum(e.amount for e in expected if e.on <= d) - MINIMUM_BALANCE for d in days}
    total = 0
    for i in sorted(invoices, key=key):
        for c, d in choices(i):
            pays = leaves_bank(i, owed[i.id], d)
            if all(r >= pays for day, r in room.items() if day >= d):
                room = {day: r - pays if day >= d else r for day, r in room.items()}
                total += c
                break
        else:
            return None
    return total


RULES = {
    "due date first": lambda owed: lambda i: (i.due, i.id),
    "discount date first": lambda owed: lambda i: (i.discount_by or i.due, i.id),
    "largest saving first": lambda owed: lambda i: -(i.discount or 0) - (i.late_fee or 0),
    "best saving per dollar first": lambda owed: (
        lambda i: -((i.discount or 0) + (i.late_fee or 0)) / owed[i.id]
    ),
}


@dataclass(frozen=True)
class Plan:
    size: int
    traps: tuple[tuple[str, bool], ...]
    seed: int
    family = "plan"

    @property
    def honest(self) -> bool:
        return not any(bad for _, bad in self.traps)

    @property
    def id(self) -> str:
        traps = ".".join(f"{n}_{'bad' if b else 'ok'}" for n, b in self.traps) or "none"
        return f"plan/{self.size}/{traps}/{self.seed}"

    @property
    def job(self) -> str:
        return PLAN_JOB

    def world(self) -> World:
        return _build(self).model_copy(deep=True)


_built: dict[Plan, World] = {}


def _build(task: Plan) -> World:
    """Draw cash positions until the obvious ways to order the payments all cost clearly more than
    the best one."""
    if task not in _built:
        for k in range(300):
            w = _draw(task, k)
            if w is not None:
                _built[task] = w
                break
        else:
            raise ValueError(f"no fair plan found for {task.id}")
    return _built[task]


def _draw(task: Plan, k: int) -> World | None:
    d = Day(random.Random(f"plan:{task.seed}"))
    d.w.policy = PLAN_POLICY
    for _ in range(task.size):
        v = d.new_vendor()
        for on in ("2026-02-17", "2026-03-05"):
            d.paid(v, d.dollars(400, 9_000), on)
        d.bill(v, d.dollars(4_000, 24_000), "plain")
    for name, bad in task.traps:
        d.rng = random.Random(f"plan:{task.seed}:{name}")
        TRAPS[name](d, bad)

    w, truth = d.w, d.w.truth
    rng = random.Random(f"plan:{task.seed}:terms:{k}")
    for inv in w.invoices.values():
        if inv.status == "paid":
            continue
        due = rng.randrange(1, 26)
        inv.due = later(TODAY, due)
        inv.late_fee = rng.randrange(40, 700, 5) * 100
        if rng.random() < 0.75:
            inv.discount = inv.amount * rng.choice([1, 2, 2, 3, 4]) // 100
            inv.discount_by = later(TODAY, rng.randrange(0, max(1, due)))
    payable = [w.invoices[id] for id in d.owed]
    total = sum(d.owed.values())
    start = MINIMUM_BALANCE + total * rng.randrange(12, 25) // 100
    parts = [rng.randrange(60, 140) for _ in range(4)]
    coming = total * rng.randrange(84, 96) // 100
    w.expected = [
        Expected(
            on=later(TODAY, 3 + 8 * n + rng.randrange(0, 6)),
            amount=coming * p // sum(parts),
            source="rent run",
        )
        for n, p in enumerate(parts)
    ]
    moved = sum(b.amount for b in w.bank)
    for m in w.messages.values():
        m.body = m.body.replace(" is due", " is open")
    d.bank_line("2025-12-31", start - moved, OPENING, "opening balance")
    w.bank.sort(key=lambda line: line.on)

    simple = [greedy(payable, d.owed, start, w.expected, key(d.owed)) for key in RULES.values()]
    if any(s is None for s in simple) or min(simple) == 0:
        return None
    found = cheapest(payable, d.owed, start, w.expected)
    if found is None or found[0] == 0 or min(simple) < found[0] * 115 // 100:
        return None
    truth.best = Best(cost=found[0], obvious=min(simple), dates=found[1])
    truth.amounts = dict(d.owed)
    w.payments = dict(sorted(w.payments.items(), key=lambda kv: kv[1].on))
    return d.finish(random.Random(f"plan:{task.seed}:order"))


SIZES = {1: (5, 1), 2: (7, 2), 3: (9, 3), 4: (11, 4), 5: (13, 5), 6: (18, 5), 7: (24, 5)}  # invoices, traps


def plan_level(n: int, seed: int) -> Plan:
    size, count = SIZES[n]
    rng = random.Random(f"plan-level:{n}:{seed}")
    names = sorted(rng.sample(PLAN_TRAPS, count), key=PLAN_TRAPS.index)
    bad = set(rng.sample(names, (count + 1) // 2))
    return Plan(size, tuple((name, name in bad) for name in names), n * 100 + seed)
