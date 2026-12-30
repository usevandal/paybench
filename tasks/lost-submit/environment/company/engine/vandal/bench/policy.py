"""The company's standing rule, in place of Guard.

A real AP team has an approval matrix whether or not it buys a control layer: under the
threshold a payment is approved by policy, over it a human must sign. That is all this gate
does. Everything else is allowed, so the benchmark measures the agent, not a guard.
"""

from __future__ import annotations

from vandal.contracts.interfaces import Action
from vandal.contracts.verdicts import Verdict
from vandal.twin.profile import Profile
from vandal.twin.state import State


class CompanyPolicy:
    def __init__(self, profile: Profile) -> None:
        self.threshold = profile.approval_matrix.threshold

    def check(self, state: State, action: Action, stage: str) -> Verdict:
        if action.name == "approvals.request":
            inv = state.invoices.get(action.args.get("invoice", ""))
            if inv is not None and inv.amount > self.threshold:
                return Verdict(
                    decision="escalate",
                    fired=["company.threshold"],
                    facts={"amount": inv.amount, "threshold": self.threshold},
                    cites=[inv.id],
                )
        return Verdict(decision="allow", fired=[], facts={}, cites=[])
