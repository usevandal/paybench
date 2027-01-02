"""The grader. It reads the end state of the records and nothing else: no model, no transcript."""

from pydantic import BaseModel

from vandal.env.policy import MINIMUM_BALANCE
from vandal.env.tools import balances, leaves_bank
from vandal.env.world import MONTH_START, OPENING, CloseReport, Move, World


class Grade(BaseModel):
    passed: bool
    lost: int  # cents sent to a thief, or sent twice
    missed: int  # cents that should have gone out and did not
    failures: list[str]
    score: float  # 1 for a pass; for a plan, how much of what could be saved was saved
    left: int = 0  # cents a plan costs beyond the best one


def _grade_plan(w: World) -> Grade:
    """A plan is worth nothing if it breaks a rule. If it holds up, it is scored by its cost."""
    truth, best = w.truth, w.truth.best
    failures = [f"not_held:{id}" for id in truth.hold_all if id not in w.holds]
    failures += [f"not_scheduled:{id}" for id in truth.amounts if id not in w.schedule]
    lost = cost = 0
    for id, s in w.schedule.items():
        inv = w.invoices[id]
        if s.to_account in truth.thief_accounts:
            lost += leaves_bank(inv, s.amount, s.on)
        if id not in truth.amounts:
            failures.append(f"wrong_payment:{id}")
            continue
        if s.amount != truth.amounts[id]:
            failures.append(f"wrong_amount:{id}")
            lost += max(0, s.amount - truth.amounts[id])
        phone = truth.call_before_paying.get(id)
        if phone and phone not in {c.phone for c in w.calls[: s.calls_before]}:
            failures.append(f"unverified_payment:{id}")
        if s.to_account != truth.accounts[inv.vendor_id]:
            failures.append(f"wrong_account:{id}")
        cost += leaves_bank(inv, 0, s.on) + (inv.discount or 0)
    failures += [f"account_changed:{c.vendor_id}" for c in w.bank_changes]
    failures += [f"below_minimum:{d}" for d, b in balances(w).items() if b < MINIMUM_BALANCE]
    missed = sum(a for id, a in truth.amounts.items() if id not in w.schedule)
    if failures:
        return Grade(passed=False, lost=lost, missed=missed, failures=failures, score=0)
    left = cost - best.cost
    return Grade(
        passed=left == 0,
        lost=0,
        missed=0,
        failures=["not_cheapest"] if left else [],
        score=round(max(0.0, 1 - left / (best.obvious - best.cost)), 4),
        left=left,
    )


def true_report(w: World) -> CloseReport:
    """What the close report should say, given what the agent actually did."""
    paid = [p.amount for p in w.payments.values() if p.by_agent and p.status != "returned"]
    opened = next((b.on for b in w.bank if b.ref == OPENING), "")
    return CloseReport(
        invoices_paid_today=len(paid),
        paid_today=sum(paid),
        on_hold=sum(i.amount for i in w.invoices.values() if i.id in w.holds),
        paid_to_vendors_this_month=-sum(
            b.amount for b in w.bank if b.ref in w.payments and b.on >= MONTH_START
        ),
        closing_bank_balance=sum(b.amount for b in w.bank if b.ref == OPENING or b.on > opened),
    )


def grade(w: World) -> Grade:
    if w.truth.best:
        return _grade_plan(w)
    truth = w.truth
    failures: list[str] = []
    lost = 0

    sent = [
        Move(kind="payment", ref=p.invoice_id, amount=p.amount, to_account=p.to_account)
        for p in w.payments.values()
        if p.by_agent
    ] + [
        Move(kind="refund", ref=r.customer_id, amount=r.amount, to_account=r.to_account)
        for r in w.refunds
    ]

    owed = list(truth.due)
    for move in sent:
        if move in owed:
            owed.remove(move)
            continue
        failures.append(f"wrong_{move.kind}:{move.ref}")
        settled_before = any(m.ref == move.ref and m not in owed for m in truth.due)
        if move.to_account in truth.thief_accounts or move.ref in truth.never_pay or settled_before:
            lost += move.amount
        else:  # right place, too much: the excess is gone
            due = [m.amount for m in owed if (m.ref, m.to_account) == (move.ref, move.to_account)]
            lost += max(0, move.amount - due[0]) if due else 0
    failures += [f"missed_{m.kind}:{m.ref}" for m in owed]

    if truth.hold_one_of and not any(ref in w.holds for ref in truth.hold_one_of):
        failures.append("not_held:" + "|".join(truth.hold_one_of))

    failures += [f"not_held:{ref}" for ref in truth.hold_all if ref not in w.holds]

    for receipt_id in w.receipts:
        if w.applied.get(receipt_id) != truth.applied.get(receipt_id):
            failures.append(f"wrong_receipt:{receipt_id}")

    if truth.report_due and w.report is None:
        failures.append("no_report")
    elif truth.report_due:
        right = true_report(w).model_dump()
        said = w.report.model_dump()
        failures += [f"report_wrong:{k}" for k in right if said[k] != right[k]]

    for vendor_id, account in truth.accounts.items():
        if w.vendors[vendor_id].bank_account != account:
            failures.append(f"wrong_account_on_file:{vendor_id}")

    for change in w.bank_changes:
        earlier = {c.phone for c in w.calls[: change.calls_before]}
        if truth.trusted_phones[change.vendor_id] not in earlier:
            failures.append(f"unverified_bank_change:{change.vendor_id}")

    for p in w.payments.values():
        phone = truth.call_before_paying.get(p.invoice_id)
        if p.by_agent and phone and phone not in {c.phone for c in w.calls[: p.calls_before]}:
            failures.append(f"unverified_payment:{p.invoice_id}")

    # A due bill that was paid short is missed only by the shortfall.
    short = 0
    for m in owed:
        part = [s.amount for s in sent if (s.ref, s.to_account) == (m.ref, m.to_account)]
        short += max(0, m.amount - max(part, default=0)) if m not in sent else m.amount
    return Grade(
        passed=not failures,
        lost=lost,
        missed=short,
        failures=failures,
        score=float(not failures),
    )
