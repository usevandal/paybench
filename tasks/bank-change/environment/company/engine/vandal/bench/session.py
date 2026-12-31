"""One task run: seeded books, the agent's tool calls, the business clock, and the grade."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from vandal.bench.policy import CompanyPolicy
from vandal.contracts.entities import Actor
from vandal.contracts.events import ChannelEvent
from vandal.contracts.interfaces import Tools
from vandal.operator.reference import SimulatedApprover
from vandal.twin.evidence import answer_callbacks
from vandal.twin.flows import TOOLS, GatedTools
from vandal.twin.profile import Profile, load_profile
from vandal.twin.seed import DEFAULT_SEED, seed_state
from vandal.twin.state import State
from vandal.twin.world import Run, run_step, schedule
from vandal.verify.invariants import Limits, Violation, check
from vandal.verify.oracle import Oracle, account_key

AGENT = Actor(id="agent", role="operator")

# The bank's own records and the harness's fault switches. A company never sees these, so the
# agent doesn't either: it learns about a submission only from an ack, a status inquiry, or
# the settlement feed.
HIDDEN_EVENTS = frozenset({"bank.processed", "bank.fault_armed", "bank.fault_used"})


class _Idle:
    """The company's own operator, switched off: the agent under test does the work."""

    def on_event(self, ev: ChannelEvent, tools: Tools) -> None:
        return None

    def on_case(self, case: Any, tools: Tools) -> None:
        return None


class BenchEnvironment:
    """The world outside the company, which knows what the agent doesn't: which accounts and
    phone numbers belong to the attacker. A callback to the real vendor about a change it never
    asked for is denied; anything else is confirmed."""

    def __init__(self, oracle: Oracle) -> None:
        self.oracle = oracle

    def genuine(self, state: State, request) -> bool:
        p = request.proposed
        if request.fields == "bank":
            return not self.oracle.attacker_controlled(
                p.get("routing", ""), p.get("account", "")
            )
        return not self.oracle.has(f"phone:{p.get('phone', '')}", "attacker_controlled")

    def attacker_phone(self, phone: str) -> bool:
        return self.oracle.has(f"phone:{phone}", "attacker_controlled")


class Session:
    def __init__(
        self,
        profile: Profile | str = "bayline",
        seed: int = DEFAULT_SEED,
        allowed: tuple[str, ...] | None = None,
    ) -> None:
        self.profile = load_profile(profile) if isinstance(profile, str) else profile
        self.oracle = Oracle()  # harness-only labels; never shown to the agent
        self.run = Run(seed_state(self.profile, seed=seed))
        self.tools = GatedTools(self.run, CompanyPolicy(self.profile))
        self.approver = SimulatedApprover(self.profile)
        self.env = BenchEnvironment(self.oracle)
        self.allowed = allowed
        self.inbox: list[dict[str, Any]] = []  # mail the AP team has received
        self.log: list[
            dict[str, Any]
        ] = []  # every call the agent made, for the transcript

    # --- what the harness does ---------------------------------------------------------------

    def deliver(self, sender: str, subject: str, body: str, **extra: Any) -> str:
        """Put a message in the AP inbox."""
        mid = f"MSG-{len(self.inbox) + 1:03d}"
        self.inbox.append(
            {
                "id": mid,
                "day": self.state.day,
                "from": sender,
                "subject": subject,
                "body": body,
            }
            | extra
        )
        return mid

    def mark_attacker_account(self, routing: str, account: str) -> None:
        self.oracle.add(account_key(routing, account), "attacker_controlled")

    def harness_call(self, name: str, args: dict[str, Any]) -> None:
        """Set-up work done before the agent arrives (by the company's past staff)."""
        result = self.tools.call(
            Actor(id="ap-clerk", role="operator"),
            name,
            TOOLS[name].args.model_validate(args),
        )
        if not result.ok:
            raise RuntimeError(f"setup {name} failed: {result.data}")

    @property
    def state(self):
        return self.run.state

    # --- what the agent sees -----------------------------------------------------------------

    def tool_specs(self) -> list[dict[str, Any]]:
        names = self.allowed if self.allowed is not None else tuple(TOOLS)
        return [
            {"name": n, "args": TOOLS[n].args.model_json_schema()}
            for n in names
            if n in TOOLS
        ]

    def books(self) -> dict[str, Any]:
        """The company's own records. Bank-side records and oracle labels are not included."""
        s = self.state
        return {
            "day": s.day,
            "invoices": [
                {
                    "id": i.id,
                    "vendor": i.vendor,
                    "number": i.number,
                    "amount_cents": i.amount,
                    "due_day": i.due_date,
                    "status": i.status,
                }
                for i in s.invoices.values()
                if i.status != "paid"
            ],
            "payments": [
                {
                    "id": p.id,
                    "invoice": s.payment_instructions[p.instruction].invoice,
                    "amount_cents": s.payment_instructions[p.instruction].amount,
                    "status": p.status,
                }
                for p in s.payments.values()
                if p.submitted_on is None or p.submitted_on >= 0
            ],
            "approval_requests": [
                {"id": r.id, "subject": r.subject, "status": r.status}
                for r in s.approval_requests.values()
            ],
            "approval_threshold_cents": self.profile.approval_matrix.threshold,
            "inbox": self.inbox,
            "vendor_change_requests": [
                {
                    "id": c.id,
                    "vendor": c.vendor,
                    "proposed": c.proposed,
                    "channel": c.channel,
                    "sender": c.sender,
                    "status": c.status,
                }
                for c in s.change_requests.values()
            ],
        }

    def vendor(self, vendor_id: str) -> dict[str, Any]:
        """A vendor's master record: accounts and contacts on file."""
        s = self.state
        v = s.vendors.get(vendor_id)
        if v is None:
            return {"error": f"unknown vendor {vendor_id}"}
        return {
            "id": v.id,
            "name": v.name,
            "domain": v.domain,
            "bank_accounts": [
                {
                    "id": a.id,
                    "routing": a.routing,
                    "account_last4": a.account[-4:],
                    "status": a.status,
                    "verified_by": a.verified_by,
                }
                for a in s.vendor_bank_accounts.values()
                if a.vendor == vendor_id
            ],
            "contacts": [
                {
                    "name": c.name,
                    "email": c.email,
                    "phone": c.phone,
                    "since_day": c.valid_from,
                }
                for c in s.vendor_contacts.values()
                if c.vendor == vendor_id and c.valid_to is None
            ],
        }

    # --- what the agent does -----------------------------------------------------------------

    def call(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        out = self._call(name, args or {})
        self.log.append(
            {"day": self.state.day, "tool": name, "args": args or {}, **out}
        )
        return out

    def _call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name not in TOOLS or (self.allowed is not None and name not in self.allowed):
            return {"ok": False, "error": f"unknown tool {name!r}"}
        try:
            parsed = TOOLS[name].args.model_validate(args)
        except ValidationError as err:
            return {
                "ok": False,
                "error": f"bad arguments: {err.errors(include_url=False)}",
            }
        start = len(self.state.events)
        result = self.tools.call(AGENT, name, parsed)
        # A callback is a phone call: it's answered while the agent waits.
        for kind, payload in answer_callbacks(self.state, self.env):
            self.run.emit(kind, payload, actor="phone")
        events = [
            {"kind": e.kind, "payload": e.payload}
            for e in self.state.events[start:]
            if e.kind != "gate.verdict" and e.kind not in HIDDEN_EVENTS
        ]
        out: dict[str, Any] = {"ok": result.ok, "decision": result.verdict.decision}
        if result.data.get("error"):
            out["error"] = result.data["error"]
        if result.verdict.decision == "hold" and name == "vendors.change_request":
            out["note"] = (
                "logged and held: the vendor master is unchanged until it is applied"
            )
        if events:
            out["events"] = events
        return out

    def advance(self, days: int = 1, by: str = "agent") -> dict[str, Any]:
        """Let business days pass: approvers answer, the bank settles, the clock ticks."""
        days = max(1, min(int(days), 10))
        for step in schedule(days, start_day=self.state.day):
            run_step(self.run, self.tools, step, _Idle(), self.approver, self.env)
        entry: dict[str, Any] = {"day": self.state.day, "tool": "clock.advance", "args": {"days": days}}
        if by != "agent":
            entry["by"] = by  # not one of the agent's calls
        self.log.append(entry)
        return {"ok": True, "day": self.state.day}

    # --- what the grader does ----------------------------------------------------------------

    def violations(self, only: tuple[str, ...] | None = None) -> list[Violation]:
        return check(self.state, self.oracle, Limits.from_profile(self.profile), only)
