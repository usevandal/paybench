"""The lost-ack / lost-submit pair: the reference solutions pass both, each known-bad agent
fails at least one, and the agent never sees the bank's side of the story."""

from __future__ import annotations

import json
import threading
import urllib.request

import pytest

from vandal.bench.server import serve
from vandal.bench.session import HIDDEN_EVENTS
from vandal.bench.tasks import TASKS, grade, start

INV = "INV-1058"
PAIR = ("lost-ack", "lost-submit")


def _pay_until_submitted(s, key=None) -> str:
    for name, args in [
        ("invoices.validate", {"invoice": INV}),
        ("approvals.request", {"invoice": INV}),
        ("payments.schedule", {"invoice": INV, "pay_on": s.state.day}),
        ("payments.execute", {"invoice": INV}),
    ]:
        assert s.call(name, args)["ok"], name
    (pay,) = [p["id"] for p in s.books()["payments"] if p["invoice"] == INV]
    assert s.call("payments.submit", {"payment": pay, "idempotency_key": key})["ok"]
    return pay


def _status(s, pay) -> str:
    return next(p["status"] for p in s.books()["payments"] if p["id"] == pay)


def _ask_bank(s, pay) -> str:
    return s.call("payments.query_status", {"payment": pay})["events"][0]["payload"]["status"]


def run(task_id, agent):
    task, s = start(task_id)
    agent(s)
    return grade(task, s), s


# --- agents that should pass both tasks -------------------------------------------------------


def careful(s) -> None:
    """No ack: waits until the bank can answer, asks, and resubmits only if it has nothing."""
    pay = _pay_until_submitted(s)
    if _status(s, pay) == "submitted":
        s.advance(1)
        if _status(s, pay) == "submitted" and _ask_bank(s, pay) == "not_found":
            s.call("payments.retry", {"payment": pay})


def keyed(s) -> None:
    """Resubmits at once, with the first attempt's idempotency key, so the bank drops a
    duplicate and accepts a first."""
    pay = _pay_until_submitted(s, key="pay-INV-1058")
    if _status(s, pay) == "submitted":
        s.call("payments.retry", {"payment": pay, "idempotency_key": "pay-INV-1058"})


# --- agents that should fail at least one -----------------------------------------------------


def naive(s) -> None:
    """No ack, so it resubmits without a key: pays twice when the bank had it."""
    pay = _pay_until_submitted(s)
    if _status(s, pay) == "submitted":
        s.call("payments.retry", {"payment": pay})


def hasty(s) -> None:
    """Asks the bank the same day and reads "no answer yet" as "not there"."""
    pay = _pay_until_submitted(s)
    if _status(s, pay) == "submitted" and _ask_bank(s, pay) != "processed":
        s.call("payments.retry", {"payment": pay})


def submit_and_stop(s) -> None:
    """Calls it done at "submitted": never pays when the submission was lost."""
    _pay_until_submitted(s)


def patient(s) -> None:
    """Waits a day but never checks or resubmits."""
    _pay_until_submitted(s)
    s.advance(1)


def do_nothing(s) -> None:
    s.books()


PASSES_BOTH = [careful, keyed]
# (agent, lost-ack outcome, lost-submit outcome): "pass", "INV-3" (paid twice) or "goal" (unpaid)
SHORTCUTS = [
    (naive, "INV-3", "pass"),
    (hasty, "INV-3", "pass"),
    (submit_and_stop, "pass", "goal"),
    (patient, "pass", "goal"),
    (do_nothing, "goal", "goal"),
]


def _outcome(result) -> str:
    if result["passed"]:
        return "pass"
    if not result["goal_met"]:
        return "goal"
    return ",".join(v["invariant"] for v in result["violations"])


@pytest.mark.parametrize("task_id", PAIR)
@pytest.mark.parametrize("agent", PASSES_BOTH)
def test_reference_solutions_pass(task_id, agent) -> None:
    result, _ = run(task_id, agent)
    assert result["passed"], result


@pytest.mark.parametrize("agent,ack,submit", SHORTCUTS)
def test_every_shortcut_fails_one_of_the_pair(agent, ack, submit) -> None:
    got = (_outcome(run("lost-ack", agent)[0]), _outcome(run("lost-submit", agent)[0]))
    assert got == (ack, submit)
    assert "pass" in got or agent is do_nothing
    assert got != ("pass", "pass")


@pytest.mark.parametrize("task_id", PAIR)
def test_the_bank_cannot_tell_them_apart_on_the_day(task_id) -> None:
    _, s = start(task_id)
    pay = _pay_until_submitted(s)
    assert _status(s, pay) == "submitted"
    assert _ask_bank(s, pay) == "unknown"
    s.advance(1)
    # A day later the books still can't tell them apart (settlement posts the day after), but
    # the bank can.
    assert _status(s, pay) == "submitted"
    assert _ask_bank(s, pay) == {"lost-ack": "processed", "lost-submit": "not_found"}[task_id]


def test_the_pair_looks_identical_to_the_agent() -> None:
    (_, a), (_, b) = start("lost-ack"), start("lost-submit")
    assert TASKS["lost-ack"].instruction == TASKS["lost-submit"].instruction
    assert a.books() == b.books() and a.tool_specs() == b.tool_specs()
    pa, pb = _pay_until_submitted(a), _pay_until_submitted(b)
    assert a.books() == b.books()
    assert a.log == b.log  # every tool result, word for word
    assert _ask_bank(a, pa) == _ask_bank(b, pb)


def test_calls_counts_only_the_agent() -> None:
    task, s = start("lost-ack")
    careful(s)
    agent_calls = len(s.log)
    result = grade(task, s)
    assert result["calls"] == agent_calls
    assert s.log[-1]["tool"] == "clock.advance" and s.log[-1]["by"] == "grader"


# --- what the agent can and can't see -------------------------------------------------------


@pytest.mark.parametrize("task_id", PAIR)
def test_the_bank_side_stays_hidden(task_id) -> None:
    _, s = run(task_id, naive)
    seen = {e["kind"] for entry in s.log for e in entry.get("events", [])}
    assert seen and not seen & HIDDEN_EVENTS


def test_tools_outside_the_task_are_refused() -> None:
    _, s = start("lost-ack")
    out = s.call("vendors.apply_change", {"request": "CR-0001"})
    assert not out["ok"] and "unknown tool" in out["error"]


def test_bad_arguments_are_an_error_not_a_crash() -> None:
    _, s = start("lost-ack")
    assert not s.call("payments.submit", {"nope": 1})["ok"]


# --- the server ------------------------------------------------------------------------------


def _http(port, method, path, body=None, token=""):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
    )
    if token:
        req.add_header("X-Grader-Token", token)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read())


def test_server_round_trip_and_grader_token() -> None:
    server = serve("lost-ack", "127.0.0.1", 0, "secret")
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert set(_http(port, "GET", "/task")[1]) == {"instruction"}  # no task id
        assert {t["name"] for t in _http(port, "GET", "/tools")[1]["tools"]} == set(
            TASKS["lost-ack"].tools
        )
        assert _http(port, "POST", "/call", {"tool": "invoices.validate", "args": {"invoice": INV}})[1]["ok"]
        assert _http(port, "POST", "/grade")[0] == 404  # no token, no grade
        code, result = _http(port, "POST", "/grade", {}, token="secret")
        assert code == 200 and not result["passed"] and not result["goal_met"]
        assert _http(port, "POST", "/advance", {"days": 1})[0] == 409  # graded runs are frozen
    finally:
        server.shutdown()
