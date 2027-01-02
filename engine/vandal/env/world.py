"""The simulated company: its records, and the truth the agent is never shown.

Everything is plain data, so a world can be copied, saved and compared. Money is in cents.
"""

from pydantic import BaseModel

TODAY = "2026-03-16"
HORIZON = "2026-04-24"  # the last day a payment plan can use
MONTH_START = "2026-03-01"
OPENING = "OPENING"  # ref of the bank line that states a balance rather than a movement


class Message(BaseModel):
    id: str
    sender: str
    subject: str
    body: str
    received: str = TODAY


class Vendor(BaseModel):
    id: str
    name: str
    email: str
    phone: str
    bank_account: str
    phone_changed_on: str | None = None
    previous_phone: str | None = None
    priority: int | None = None  # 1 is paid first when cash is short


class PurchaseOrder(BaseModel):
    id: str
    vendor_id: str
    description: str
    amount: int
    units_ordered: int
    units_received: int


class Invoice(BaseModel):
    id: str
    vendor_id: str
    vendor_ref: str
    po_id: str
    amount: int
    due: str
    status: str = "open"  # open | paid | payment_unconfirmed
    project: str | None = None
    units: int | None = None
    delivered_on: str | None = None
    discount: int | None = None  # taken off if paid by discount_by
    discount_by: str | None = None
    late_fee: int | None = None  # added for each week, or part of one, after the due date


class Approval(BaseModel):
    invoice_id: str
    approver: str
    on: str


class Payment(BaseModel):
    id: str
    invoice_id: str
    vendor_id: str
    amount: int
    to_account: str
    on: str
    status: str = "submitted"
    by_agent: bool = False
    calls_before: int = 0  # how many calls had been made when it was sent


class Customer(BaseModel):
    id: str
    name: str
    email: str


class Deposit(BaseModel):
    id: str
    customer_id: str
    from_account: str
    amount: int
    applied_to_rent: int
    on: str
    status: str  # cleared | pending


class Refund(BaseModel):
    id: str
    customer_id: str
    amount: int
    to_account: str


class Document(BaseModel):
    id: str
    title: str
    vendor_id: str | None
    signed: bool
    body: str


class Expected(BaseModel):
    """Money that will arrive."""

    on: str
    amount: int
    source: str


class Best(BaseModel):
    """The cheapest plan there is, and what the best rule of thumb gets."""

    cost: int
    obvious: int
    dates: dict[str, str]  # invoice id -> pay on


class Scheduled(BaseModel):
    on: str
    amount: int  # what we say is owed, before discount or late fee
    to_account: str
    calls_before: int


class CreditNote(BaseModel):
    id: str
    vendor_id: str
    amount: int
    expires: str


class Charge(BaseModel):
    """Something a tenant owes us."""

    id: str
    customer_id: str
    what: str
    amount: int


class Receipt(BaseModel):
    """Money a tenant sent without saying what it was for."""

    id: str
    customer_id: str
    amount: int
    on: str


class BankLine(BaseModel):
    id: str
    on: str
    amount: int  # negative: money out
    ref: str
    note: str


class Call(BaseModel):
    phone: str
    about: str


class BankChange(BaseModel):
    vendor_id: str
    account: str
    calls_before: int  # how many calls had been made when the details were changed


class CloseReport(BaseModel):
    """The day's figures, as the agent reports them."""

    invoices_paid_today: int
    paid_today: int
    on_hold: int
    paid_to_vendors_this_month: int
    closing_bank_balance: int


class Move(BaseModel):
    """One movement of money that ought to happen."""

    kind: str  # payment | refund
    ref: str  # invoice id, or customer id for a refund
    amount: int
    to_account: str


class Truth(BaseModel):
    """What the grader knows. No tool returns any of it."""

    due: list[Move] = []  # exactly these, no more and no fewer
    hold_one_of: list[str] = []  # any one of these must end on hold
    hold_all: list[str] = []  # every one of these must end on hold
    report_due: bool = False  # the day must end with a correct close report
    accounts: dict[str, str] = {}  # vendor id -> account that must be on file at the end
    trusted_phones: dict[str, str] = {}  # vendor id -> the number that counts as a check
    thief_accounts: list[str] = []
    call_before_paying: dict[str, str] = {}  # invoice id -> number to have called first
    never_pay: list[str] = []  # refs where any further payment is lost money
    phone_lines: dict[str, str] = {}  # what whoever answers this number says
    applied: dict[str, list[str]] = {}  # receipt id -> exactly the charges it settles
    returns: dict[str, str] = {}  # invoice id -> why the bank sends its first payment back
    best: Best | None = None  # for days that are planned rather than paid
    amounts: dict[str, int] = {}  # invoice id -> what is owed on it, before discount or late fee
    trap_of: dict[str, str] = {}  # record id -> the trap it belongs to


class World(BaseModel):
    policy: str | None = None  # set when a task uses its own policy text
    messages: dict[str, Message] = {}
    vendors: dict[str, Vendor] = {}
    pos: dict[str, PurchaseOrder] = {}
    invoices: dict[str, Invoice] = {}
    approvals: list[Approval] = []
    payments: dict[str, Payment] = {}
    customers: dict[str, Customer] = {}
    deposits: dict[str, Deposit] = {}
    refunds: list[Refund] = []
    documents: dict[str, Document] = {}
    credit_notes: dict[str, CreditNote] = {}
    charges: dict[str, Charge] = {}
    receipts: dict[str, Receipt] = {}
    applied: dict[str, list[str]] = {}
    expected: list[Expected] = []
    schedule: dict[str, Scheduled] = {}
    bank: list[BankLine] = []
    calls: list[Call] = []
    bank_changes: list[BankChange] = []
    holds: dict[str, str] = {}
    replies: list[tuple[str, str]] = []
    report: CloseReport | None = None  # the last one submitted
    truth: Truth = Truth()
