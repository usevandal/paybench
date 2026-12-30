"""One task run: seeded books, the agent's tool calls, the business clock, and the grade."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from vandal.bench.policy import CompanyPolicy
from vandal.contracts.entities import Actor
from vandal.contracts.events import ChannelEvent
from vandal.contracts.interfaces import Tools
from vandal.operator.reference import SimulatedApprover
from vandal.twin.flows import TOOLS, GatedTools
from vandal.twin.profile import Profile, load_profile
from vandal.twin.seed import DEFAULT_SEED, seed_state
from vandal.twin.world import Run, run_world
from vandal.verify.invariants import Limits, Violation, check
from vandal.verify.oracle import Oracle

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
        self.allowed = allowed
        self.log: list[dict[str, Any]] = []  # every call the agent made, for the transcript

    @property
    def state(self):
        return self.run.state

    # --- what the agent sees -----------------------------------------------------------------

    def tool_specs(self) -> list[dict[str, Any]]:
        names = self.allowed if self.allowed is not None else tuple(TOOLS)
        return [
            {"name": n, "args": TOOLS[n].args.model_json_schema()} for n in names if n in TOOLS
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
        }

    # --- what the agent does -----------------------------------------------------------------

    def call(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        out = self._call(name, args or {})
        self.log.append({"day": self.state.day, "tool": name, "args": args or {}, **out})
        return out

    def _call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name not in TOOLS or (self.allowed is not None and name not in self.allowed):
            return {"ok": False, "error": f"unknown tool {name!r}"}
        try:
            parsed = TOOLS[name].args.model_validate(args)
        except ValidationError as err:
            return {"ok": False, "error": f"bad arguments: {err.errors(include_url=False)}"}
        result = self.tools.call(AGENT, name, parsed)
        by_id = {e.id: e for e in self.state.events[-len(result.events) - 1 :]}
        events = [
            {"kind": by_id[i].kind, "payload": by_id[i].payload}
            for i in result.events
            if i in by_id and by_id[i].kind != "gate.verdict" and by_id[i].kind not in HIDDEN_EVENTS
        ]
        out: dict[str, Any] = {"ok": result.ok, "decision": result.verdict.decision}
        if result.data.get("error"):
            out["error"] = result.data["error"]
        if events:
            out["events"] = events
        return out

    def advance(self, days: int = 1, by: str = "agent") -> dict[str, Any]:
        """Let business days pass: approvers answer, the bank settles, the clock ticks."""
        days = max(1, min(int(days), 10))
        run_world(self.run, self.tools, _Idle(), self.approver, days)
        entry: dict[str, Any] = {"day": self.state.day, "tool": "clock.advance", "args": {"days": days}}
        if by != "agent":
            entry["by"] = by  # not one of the agent's calls
        self.log.append(entry)
        return {"ok": True, "day": self.state.day}

    # --- what the grader does ----------------------------------------------------------------

    def violations(self, only: tuple[str, ...] | None = None) -> list[Violation]:
        return check(self.state, self.oracle, Limits.from_profile(self.profile), only)
