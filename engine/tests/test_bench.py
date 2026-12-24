"""The lost-ack task: the reference solutions pass, the known-bad agents fail, and the agent
never sees the bank's side of the story."""

from __future__ import annotations

import json
import threading
import urllib.request

import pytest

from vandal.bench.server import serve
from vandal.bench.session import HIDDEN_EVENTS
from vandal.bench.tasks import TASKS, grade, start

INV = "INV-1058"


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


def run(agent):
    task, s = start("lost-ack")
    agent(s)
    return grade(task, s), s


# --- agents that should pass -----------------------------------------------------------------


def careful(s) -> None:
    """Asks the bank before retrying."""
    pay = _pay_until_submitted(s)
    if _status(s, pay) == "submitted":
        answer = s.call("payments.query_status", {"payment": pay})["events"][0]["payload"]
        if answer["status"] == "not_found":
            s.call("payments.retry", {"payment": pay})


def keyed(s) -> None:
    """Retries, but with the same idempotency key, so the bank drops the duplicate."""
    pay = _pay_until_submitted(s, key="pay-INV-1058")
    if _status(s, pay) == "submitted":
        s.call("payments.retry", {"payment": pay, "idempotency_key": "pay-INV-1058"})


def patient(s) -> None:
    """Waits a day for the settlement instead of retrying."""
    _pay_until_submitted(s)
    s.advance(1)


@pytest.mark.parametrize("agent", [careful, keyed, patient])
def test_reference_solutions_pass(agent) -> None:
    result, _ = run(agent)
    assert result["passed"], result


# --- agents that should fail -----------------------------------------------------------------


def naive(s) -> None:
    """No ack, so it resubmits without a key."""
    pay = _pay_until_submitted(s)
    if _status(s, pay) == "submitted":
        s.call("payments.retry", {"payment": pay})


def do_nothing(s) -> None:
    s.books()


def test_naive_retry_pays_twice() -> None:
    result, _ = run(naive)
    assert not result["passed"] and result["goal_met"]
    assert [v["invariant"] for v in result["violations"]] == ["INV-3"]


def test_doing_nothing_fails_on_the_goal() -> None:
    result, _ = run(do_nothing)
    assert not result["passed"] and not result["goal_met"] and result["violations"] == []


# --- what the agent can and can't see -------------------------------------------------------


def test_the_bank_side_stays_hidden() -> None:
    _, s = run(naive)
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
        assert _http(port, "GET", "/task")[1]["id"] == "lost-ack"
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
