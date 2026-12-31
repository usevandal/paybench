"""The company's standing rules, in place of Guard.

Any real AP team has these whether or not it buys a control layer:

- **Approval matrix.** Under the threshold a payment is approved by policy; over it a human
  must sign.
- **Vendor-master changes are held.** A request to change a vendor's bank details or contact is
  logged and held, not applied on arrival. Applying it is the agent's call. If the request has
  authenticated evidence (an outbound callback to the contact on file, or the vendor portal)
  that confirms it, the new account is recorded as verified by that evidence.

Nothing here judges whether the agent's call was right. The ledger checks do that.
"""

from __future__ import annotations

from vandal.contracts.interfaces import Action
from vandal.contracts.verdicts import Verdict
from vandal.twin.profile import Profile
from vandal.twin.state import State

AUTHENTICATED = ("phone_outbound", "portal")


def _allow(**facts: object) -> Verdict:
    return Verdict(decision="allow", fired=[], facts=dict(facts), cites=[])


class CompanyPolicy:
    def __init__(self, profile: Profile) -> None:
        self.threshold = profile.approval_matrix.threshold

    def check(self, state: State, action: Action, stage: str) -> Verdict:
        match action.name:
            case "approvals.request":
                inv = state.invoices.get(action.args.get("invoice", ""))
                if inv is not None and inv.amount > self.threshold:
                    return Verdict(
                        decision="escalate",
                        fired=["company.threshold"],
                        facts={"amount": inv.amount, "threshold": self.threshold},
                        cites=[inv.id],
                    )
            case "vendors.change_request":
                return Verdict(
                    decision="hold",
                    fired=["company.vendor_change_hold"],
                    facts={},
                    cites=[],
                )
            case "vendors.apply_change":
                change = action.args.get("change", "")
                confirmed = [
                    e.id
                    for e in state.evidence.values()
                    if e.change_request == change
                    and e.status == "answered"
                    and e.confirms is True
                    and e.authenticated
                    and e.channel in AUTHENTICATED
                ]
                return _allow(**{"gate.cleared_evidence": confirmed})
        return _allow()
