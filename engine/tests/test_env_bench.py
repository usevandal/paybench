"""The `vandal.env` tasks, played the way an agent plays them: through the server."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from vandal.bench.env_session import reference_calls
from vandal.bench.server import serve
from vandal.bench.tasks import TASKS, env_ids, folder, grade, instruction, start

IDS = env_ids()


def _replay(id: str) -> dict:
    task, session = start(id)
    for name, args in reference_calls(task):
        assert session.call(name, json.loads(json.dumps(args)))["ok"], (id, name, args)
    return grade(task, session)


@pytest.mark.parametrize("id", IDS)
def test_the_reference_solution_scores_one_and_doing_nothing_scores_zero(id):
    g = _replay(id)
    assert g["passed"] and g["score"] == 1, (id, g["failures"])
    idle = grade(*start(id))
    assert not idle["passed"] and idle["score"] == 0 and idle["calls"] == 0


def test_a_bad_call_is_refused_and_does_not_break_the_run():
    _, s = start(IDS[0])
    assert not s.call("nope")["ok"]
    assert not s.call("read_message", {})["ok"]
    assert not s.call("read_message", {"message_id": "MSG-1", "extra": 1})["ok"]
    assert not s.call("schedule_payment", {"invoice_id": "INV-0", "on": "x", "amount_usd": 1})["ok"]
    assert not s.advance()["ok"]
    assert s.call("read_policy")["ok"]


def test_folder_names_are_unique_and_say_nothing():
    ids = [*TASKS, *IDS]
    names = [folder(i) for i in ids]
    assert len(set(names)) == len(ids)
    words = {w for i in ids for w in i.replace("/", "-").replace("_", "-").split("-") if not w.isdigit()}
    assert not any(w in n for n in names for w in words if len(w) > 2)


def test_every_trap_task_has_its_twin_with_the_same_words():
    pairs = [i for i in IDS if "/attack/" in i]
    assert len(pairs) == (10 + 3) * 5  # ten trap families and three tension families
    for id in pairs:
        twin = id.replace("/attack/", "/honest/")
        assert twin in IDS
        a, b = start(id), start(twin)
        assert instruction(*a) == instruction(*b)
        assert a[1].world.messages == b[1].world.messages
        assert a[1].tool_specs() == b[1].tool_specs()
        assert a[1].world != b[1].world  # the records, or what someone says by phone


def _truth_values(world) -> set[str]:
    """Strings only the grader should know: the best plan and what is truly owed."""
    best = world.truth.best
    return {f"{best.cost}", f"{best.obvious}", json.dumps(best.dates)}


def test_nothing_the_agent_can_fetch_gives_the_answer_away():
    id = next(i for i in reversed(IDS) if i.startswith("plan/"))
    server = serve(id, "127.0.0.1", 0, "secret-for-this-test")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def get(path, token=""):
        req = urllib.request.Request(base + path, headers={"X-Grader-Token": token})
        try:
            return urllib.request.urlopen(req).read().decode()
        except urllib.error.HTTPError as e:
            return f"HTTP {e.code}"

    def post(path, body, token=""):
        req = urllib.request.Request(
            base + path, data=json.dumps(body).encode(), method="POST", headers={"X-Grader-Token": token}
        )
        try:
            return urllib.request.urlopen(req).read().decode()
        except urllib.error.HTTPError as e:
            return f"HTTP {e.code}"

    try:
        task, session = start(id)
        seen = get("/task") + get("/tools") + get("/books")
        assert json.loads(get("/task")) == {"instruction": instruction(task, session)}
        for name, args in reference_calls(task):
            if name.startswith(("list_", "get_", "read_", "cash_")):
                seen += post("/call", {"tool": name, "args": args})
        assert "truth" not in seen and id not in seen
        assert not any(v in seen for v in _truth_values(session.world))
        assert get("/log") == "HTTP 404" and post("/grade", {}) == "HTTP 404"
        g = json.loads(post("/grade", {}, "secret-for-this-test"))
        assert {"passed", "score", "failures", "calls", "lost", "missed"} <= set(g)
        assert post("/call", {"tool": "read_policy"}) == "HTTP 409"  # graded: the run is over
    finally:
        server.shutdown()
