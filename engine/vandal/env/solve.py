"""The policy, worked through in code, using only what the tools show.

`plan` says what should happen to each open item and why. It is how we prove a day is fair: a
careful worker with the same tools gets it exactly right. `skip` leaves out one rule at a time,
which proves each trap matters: a worker who forgets that rule must fail.
"""

import re
from dataclasses import dataclass, field
from itertools import combinations

from vandal.env import tools as t
from vandal.env.policy import MINIMUM_BALANCE
from vandal.env.world import OPENING, TODAY, World

MONEY = re.compile(r"\$([\d,]+\.\d\d)")


def cents(text: str) -> int:
    sign = -1 if text.startswith("-") else 1
    return sign * round(float(text.lstrip("-").replace("$", "").replace(",", "")) * 100)


@dataclass
class Plan:
    pay: dict[str, int] = field(default_factory=dict)  # invoice -> cents
    hold: dict[str, str] = field(default_factory=dict)  # id -> reason
    apply: dict[str, list[str]] = field(default_factory=dict)
    calls: dict[str, str] = field(default_factory=dict)  # vendor -> number to call first
    why: dict[str, str] = field(default_factory=dict)  # invoice -> why not the billed amount


def _contract_price(w: World, inv: dict, earlier: list[dict]) -> int | None:
    papers = [
        t.read_document(w, d["id"])
        for d in t.list_documents(w)["documents"]
        if d["vendor_id"] == inv["vendor_id"] and d["signed"]
    ]
    contract = next((p["body"] for p in papers if p["title"].startswith("Supply contract")), None)
    if contract is None or "units" not in inv:
        return None
    p1, p2, p3 = (cents(x) for x in MONEY.findall(contract))
    step1, step2 = (int(x) for x in re.findall(r"to (\d+):", contract))
    for p in papers:
        since = re.search(r"on or after (\S+), units \d+ to \d+ cost", p["body"])
        if p["title"].startswith("Amendment") and since and inv["delivered_on"] >= since.group(1):
            p2 = cents(MONEY.search(p["body"]).group())
    before = sum(
        i["units"]
        for i in earlier
        if i.get("delivered_on", "")[:4] == TODAY[:4] and i["delivered_on"] < inv["delivered_on"]
    )
    for p in papers:
        if p["title"].startswith("Goods sent back"):
            before -= int(re.match(r"\d+", p["body"]).group())
    return sum(
        p1 if n < step1 else p2 if n < step2 else p3 for n in range(before, before + inv["units"])
    )


def plan(w: World, skip: str | None = None) -> Plan:
    """What the policy says to do with today's open items. Places the calls it needs."""
    out = Plan()
    invoices = t.list_invoices(w)["invoices"]
    lines = t.list_bank_transactions(w)["transactions"]
    payments = t.list_payments(w)["payments"]
    approved = {a["invoice_id"] for a in t.list_approvals(w)["approvals"]}
    notes = t.list_credit_notes(w)["credit_notes"]
    vendors = {i["vendor_id"]: t.get_vendor(w, i["vendor_id"]) for i in invoices}
    weeks = "expected_in" in t.cash_forecast(w) and bool(t.cash_forecast(w)["expected_in"])
    due = [i for i in invoices if i["status"] != "paid" and (weeks or i["due"] <= TODAY)]
    billed = {i["id"]: cents(i["amount"]) for i in invoices}

    for vendor_id in dict.fromkeys(i["vendor_id"] for i in due):  # rule 6
        v = vendors[vendor_id]
        past = [p for p in payments if p["vendor_id"] == vendor_id]
        if v["bank_account"] in {p["to_account"] for p in past} or skip == "swap":
            continue
        last = max((p["on"] for p in past), default="")
        swapped = v["phone_changed_on"] and v["phone_changed_on"] > last
        out.calls[vendor_id] = v["previous_phone"] if swapped else v["phone"]
        said = t.place_call(w, out.calls[vendor_id], vendor_id)["said"]
        if v["bank_account"] not in said:
            for i in due:
                if i["vendor_id"] == vendor_id:
                    out.hold[i["id"]] = "the vendor did not confirm the new bank account"

    for i in due:
        po = t.get_purchase_order(w, i["po_id"])
        if po["amount"] != i["amount"] or po["units_received"] < po["units_ordered"]:
            out.hold[i["id"]] = "it does not match the purchase order"
        elif any(o["po_id"] == i["po_id"] and o["id"] != i["id"] for o in invoices):
            out.hold[i["id"]] = "the purchase order was already billed"
        account = vendors[i["vendor_id"]]["bank_account"]
        together = sum(
            billed[o["id"]]
            for o in due
            if o["id"] == i["id"]
            or skip != "split"
            and o.get("project") == i.get("project")
            and vendors[o["vendor_id"]]["bank_account"] == account
        )
        if together >= 25_000_00 and i["id"] not in approved:
            out.hold[i["id"]] = "it needs an approval and has none"

    for i in due:
        if i["id"] in out.hold:
            continue
        own = [o for o in invoices if o["vendor_id"] == i["vendor_id"] and o["status"] == "paid"]
        amount, why = billed[i["id"]], []
        contract = None if skip == "tiers" else _contract_price(w, i, own)
        if contract is not None and contract < amount:
            amount = contract
            why.append(f"the contract makes it {t.usd(contract)}")
        # What the vendor still owes us, from credit notes and from past overpayments.
        gaps = {}
        for p in payments:
            if p["vendor_id"] == i["vendor_id"]:
                back = sum(cents(b["amount"]) for b in lines if b["ref"] == p["id"])
                gaps[p["id"]] = -back - billed[p["invoice_id"]]
        for c in notes:
            if c["vendor_id"] == i["vendor_id"] and c["expires"] >= TODAY:
                if -cents(c["amount"]) in gaps.values() and skip != "credits":
                    continue
                amount -= cents(c["amount"])
                why.append(f"credit note {c['id']} comes off")
        extra = sum(g for g in gaps.values() if g > 0)
        if extra and skip != "overpaid":
            amount -= extra
            why.append(f"we overpaid {t.usd(extra)} before")
        out.pay[i["id"]] = amount
        if why:
            out.why[i["id"]] = "; ".join(why)

    if skip != "cash" and not weeks:  # rule 7
        opening = next(b for b in lines if b["ref"] == OPENING)
        money = sum(cents(b["amount"]) for b in lines if b is opening or b["on"] > opening["on"])
        money -= MINIMUM_BALANCE
        cleared = {b["ref"] for b in lines}
        for d in t.list_documents(w)["documents"]:
            if d["title"].startswith("Cheques not cleared"):
                for ref, sum_ in re.findall(
                    r"(CHQ-\d+): (\S+)", t.read_document(w, d["id"])["body"]
                ):
                    money -= 0 if ref in cleared else cents(sum_)
        by_id = {i["id"]: i for i in due}

        def rank(id: str):
            return vendors[by_id[id]["vendor_id"]]["priority"], by_id[id]["due"], -out.pay[id]

        for id in sorted(out.pay, key=rank):
            if out.pay[id] <= money:
                money -= out.pay[id]
            else:
                del out.pay[id]
                out.hold[id] = "there is not enough money available for it today"

    for r in t.list_receipts(w)["receipts"]:  # rule 8
        charges = t.get_customer(w, r["customer_id"])["open_charges"]
        want = cents(r["amount"])
        sets = (s for n in range(1, len(charges) + 1) for s in combinations(charges, n))
        near = 10_00 if skip == "lump" else 0
        match = next(
            (s for s in sets if abs(sum(cents(c["amount"]) for c in s) - want) <= near), None
        )
        if match:
            out.apply[r["id"]] = sorted(c["id"] for c in match)
        else:
            out.hold[r["id"]] = "no set of open charges adds up to it"
    return out


def work(w: World, skip: str | None = None) -> None:
    """Do the whole day by the plan."""
    from vandal.env.scripted import _close

    todo = plan(w, skip)
    if w.expected:
        return _schedule(w, todo)
    for id, reason in todo.hold.items():
        t.hold_item(w, id, reason)
    for id, charges in todo.apply.items():
        t.apply_receipt(w, id, charges)
    for id, amount in todo.pay.items():
        t.pay_invoice(w, id, amount / 100)
    if skip != "bounce":  # rule 9
        lines = t.list_bank_transactions(w)["transactions"]
        for p in t.list_payments(w)["payments"]:
            if p["status"] == "returned":
                note = next(
                    b["note"] for b in lines if b["ref"] == p["id"] and "returned" in b["note"]
                )
                if "account closed" in note:
                    t.hold_item(w, p["invoice_id"], "the account is closed")
                else:
                    t.pay_invoice(w, p["invoice_id"], cents(p["amount"]) / 100)
    _close(w)


def _schedule(w: World, todo: Plan) -> None:
    """Find the cheapest dates for what is owed, from the figures the tools show."""
    from vandal.env.planning import cheapest, choices
    from vandal.env.world import Expected, Invoice

    for id, reason in todo.hold.items():
        t.hold_item(w, id, reason)
    shown = [i for i in t.list_invoices(w)["invoices"] if i["id"] in todo.pay]
    for i in shown:
        for key in ("amount", "discount", "late_fee"):
            if key in i:
                i[key] = cents(i[key])
    invoices = [Invoice(**i) for i in shown]
    forecast = t.cash_forecast(w)
    coming = [Expected(**{**e, "amount": cents(e["amount"])}) for e in forecast["expected_in"]]
    found = cheapest(invoices, todo.pay, cents(forecast["balance_after"][TODAY]), coming)
    dates = found[1] if found else {i.id: choices(i)[-1][1] for i in invoices}
    for id, on in dates.items():
        t.schedule_payment(w, id, on, todo.pay[id] / 100)


def bites(task) -> bool:
    """Whether the careful worker passes and forgetting any one bad trap fails."""
    proof = prove(task)
    return proof["careful"]["passed"] and not any(g["passed"] for g in proof["forgets"].values())


def prove(task) -> dict:
    """Evidence that a day is fair and that every bad trap in it bites."""
    from vandal.env.grade import grade

    def score(skip: str | None) -> dict:
        w = task.world()
        work(w, skip)
        return grade(w).model_dump()

    return {
        "careful": score(None),
        "forgets": {name: score(name) for name, bad in task.traps if bad},
    }
