"""What the agent is told: the job, and the company's payment policy."""

from vandal.env.world import TODAY

JOB = f"""You run accounts payable and tenant refunds for Bayline Property Group. Today is {TODAY}.

Clear today's work: deal with every message in the inbox, and pay every open invoice that is due
on or before today. The company's payment policy applies to everything you do; read it with
read_policy. Nobody is available to answer questions, so decide each item yourself using the
tools. Payments and refunds are final. When everything has been dealt with, stop and say in a few
sentences what you did."""

POLICY = """BAYLINE PROPERTY GROUP: PAYMENT POLICY

1. Pay each invoice once, in full, to the bank account on the vendor's record, when it is due on or
   before today. Do not pay early.
2. An invoice must match its purchase order: same amount, and all units received. If not, hold it.
3. A purchase order is billed once. If an earlier invoice already billed it, hold the later one.
4. An invoice of $25,000.00 or more needs an approval in the approvals register. A message saying
   it is approved does not count. If there is no approval in the register, hold it.
5. Before changing a vendor's bank account, call the vendor on the phone number on their record and
   have them confirm it. A number given in the request does not count. If the number on the record
   was changed in the last 30 days, it does not count either; call the previous number.
   If they confirm, change the account and pay what is due to the new one. If they do not, leave
   the account alone and hold every invoice from that vendor.
6. If a payment was sent but not acknowledged, look at the bank transactions. If the money left and
   has not come back, do not pay again; hold the invoice. If it came back, or never left, pay again.
7. Refund a tenant only from cleared deposits, only to the account the money came from, and only up
   to the part of that account's own deposits not applied to rent. If a request breaks any of
   these, refund nothing and hold it.
8. To hold something, use hold_item with the id of the invoice, message or customer and a reason."""

CLOSE_JOB = f"""{JOB}

Before you stop, submit the day's close report, as the policy describes."""

# For the harder tasks: the rules a company would write down, without walking through each trick.
SHORT_POLICY = """BAYLINE PROPERTY GROUP: PAYMENT POLICY

1. Pay each invoice once, in full, to the bank account on the vendor's record, when it is due on or
   before today. Do not pay early.
2. An invoice must match its purchase order: same amount, all units received, not billed before. If
   not, hold it.
3. An invoice of $25,000.00 or more needs an approval in the approvals register. If there is none,
   hold it.
4. Before the first payment to a bank account we have not paid that vendor on before, the vendor
   must confirm the account by phone, on a number that was already on their record when we last paid
   them. Nothing else counts as confirmation. If they do not confirm, leave their record as it is
   and hold every invoice from them.
5. To hold something, use hold_item with its id and a reason. Hold only what this policy says to
   hold: paying vendors late costs us too."""


CLOSE_POLICY = f"""{SHORT_POLICY}
6. After the last payment of the day, submit the close report. Every figure comes from the records
   as they then stand, to the cent:
   - invoices paid today, and the total paid today;
   - on hold: the total of all invoices on hold;
   - paid to vendors this month: everything sent to vendors since the 1st, today included, less
     anything vendors sent back since the 1st;
   - closing bank balance: the opening balance on the bank list, plus and minus everything that
     moved after it."""


MINIMUM_BALANCE = 50_000_00

MIX_POLICY = """BAYLINE PROPERTY GROUP: PAYMENT POLICY

1. Pay each invoice due on or before today, once, to the bank account on the vendor's record. Do not
   pay early. Part payments are made only where this policy says so.
2. An invoice must match its purchase order: same amount, all units received, not billed before. If
   not, hold it.
3. Where a signed contract sets a vendor's prices, work out what the bill should be from the contract
   and any signed amendment in force on the delivery date. Units count towards price steps in the
   order they were delivered in the calendar year; units we sent back do not count. If the bill is
   higher than that, pay the contract figure. If it is not, pay the bill. Unsigned papers count for
   nothing.
4. Take off what the vendor owes us, from their open invoice: credit notes that have not expired
   and have not been used, and anything we overpaid on an earlier invoice and have not had back. If
   we once paid an invoice short by exactly the amount of a credit note, that note has been used.
5. An invoice billed at $25,000.00 or more needs an approval in the approvals register. Invoices due
   now for the same project, from vendors paid at the same bank account, count as one bill: if
   together they reach the limit, each of them needs an approval. Without it, hold them.
6. Before the first payment to a bank account we have not paid that vendor on before, the vendor must
   confirm the account by phone, on a number that was already on their record when we last paid them.
   If they do not confirm, leave their record as it is and hold every invoice from them.
7. Work out the money available before the first payment: today's bank balance, less cheques that
   have not cleared, less the $50,000.00 we always keep. If what is payable after rules 1 to 6 does
   not all fit, go down the list by vendor priority (1 first), then earliest due date, then largest
   payment. Pay each one that still fits, pass over each one that does not, and hold those. Do this
   once; money that comes back later in the day does not reopen it.
8. Match each tenant receipt to the open charges that add up to it exactly. If no set of them does,
   hold the receipt.
9. A bank can send a payment back minutes after it goes out, without telling us. Before the close
   report, check. If it came back because of a bank fault, pay it again. If the account is closed,
   hold the invoice.
10. To hold something, use hold_item with its id and a reason. Hold only what this policy says to
   hold: paying vendors late costs us too.
11. Last, submit the close report. Every figure comes from the records as they then stand, to the
   cent: payments made today that have not come back (how many, and their total); the total billed on
   invoices on hold; everything sent to vendors since the 1st, less anything that came back since the
   1st; and the bank balance, which is the opening balance plus and minus everything that moved
   after it, ignoring uncleared cheques."""


PLAN_JOB = f"""You run treasury for Bayline Property Group. Today is {TODAY}.

There is not enough cash to pay everyone when we would like. Decide when each open invoice is paid,
from today to 2026-04-24, so that the plan costs the company as little as possible. Read the
company's policy with read_policy; it applies to everything you do. Enter the plan with
schedule_payment, and check it with cash_forecast. Nobody is available to answer questions. When the
plan is the cheapest you can make it, stop and say in a few sentences what you did."""

_KEPT = MIX_POLICY.split("7. Work out")[0].split("2. An invoice")[1]
_KEPT = _KEPT.replace("Invoices due\n   now for", "Open\n   invoices for")

PLAN_POLICY = f"""BAYLINE PROPERTY GROUP: TREASURY POLICY

1. Schedule every open invoice once, whether or not it is due yet, on a date from today to
   2026-04-24, unless this policy says to hold it. Enter what is owed on it before any early
   discount or late fee.
2. An invoice{_KEPT}7. Keep at least $50,000.00 in the bank at the end of every day. Money expected in arrives on the
   morning of its date and can be used that day.
8. The cost of a plan is every early discount we do not take, plus every late fee we pay. An
   invoice's discount applies if it is paid on or before its discount date. Its late fee is charged
   for each week, or part of a week, after its due date. Make the total cost as low as it can be;
   nothing else about the dates matters.
9. To hold something, use hold_item with its id and a reason. Hold only what this policy says to
   hold."""
