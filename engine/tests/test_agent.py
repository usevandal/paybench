"""The agent's loop, budget and the two providers' adapters, with no network and no Harbor."""

import asyncio
import importlib.util
import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

ROOT = Path(__file__).resolve().parents[2]
JOB = "Pay the bills.\n\nWork through the `vandal-bench` command. It prints JSON."


def agent_module():
    for name in ("harbor", "harbor.agents", "harbor.agents.base"):
        sys.modules.setdefault(name, types.ModuleType(name))
    base = sys.modules["harbor.agents.base"]
    base.BaseAgent = getattr(base, "BaseAgent", object)
    spec = importlib.util.spec_from_file_location("paybench_agent", ROOT / "scripts" / "paybench_agent.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Env:
    def __init__(self):
        self.ran = []

    async def exec(self, command, timeout_sec=None):
        self.ran.append(command)
        if command == "vandal-bench tools":
            return NS(stdout=json.dumps({"tools": [{"name": "bank.pay", "description": "Pay", "args": {"type": "object"}}]}), stderr="")
        return NS(stdout="ok", stderr="")


def run(mod, tmp_path, turns, model="anthropic/claude-haiku-5-5", arm="tools-only"):
    """Run the loop against a scripted chat; returns (metadata, context, chat, env)."""
    made = {}

    class Chat:
        def __init__(self, model, tools, job):
            self.tools, self.job, self.kept, self.sent, self.notes, self.asked = tools, job, [], [], [], []
            self.script = iter(turns)
            made["chat"] = self

        async def turn(self, max_tokens):
            self.asked.append(max_tokens)
            return next(self.script)

        def keep(self, turn):
            self.kept.append(turn)

        def results(self, results):
            self.sent.append(results)

        def note(self, text):
            self.notes.append(text)

    mod.CHATS = {"anthropic": Chat, "openai": Chat}
    agent = mod.PaybenchAgent.__new__(mod.PaybenchAgent)
    agent.arm, agent.model_name, agent.logs_dir = arm, model, tmp_path
    env, context = Env(), NS()
    asyncio.run(agent.run(JOB, env, context))
    return context.metadata, context, made["chat"], env


def call(mod, output=100):
    return mod.Turn("tool_use", [("c1", "bank_pay", {"id": 1})], 10, 0, 0, output, [])


def test_a_run_that_ends_itself_is_recorded_as_end_turn(tmp_path):
    mod = agent_module()
    meta, context, chat, env = run(mod, tmp_path, [call(mod), mod.Turn("end_turn", [], 10, 5, 0, 50, [])])
    assert meta["stop_reason"] == "end_turn" and meta["turns"] == 2
    assert chat.job == "Pay the bills." and chat.sent == [[("c1", "ok")]]
    assert env.ran[1] == """vandal-bench call bank.pay '{"id": 1}'"""  # the company's own tool name
    assert context.n_output_tokens == 150 and context.n_input_tokens == 25 and context.n_cache_tokens == 5
    assert (meta["turn_budget"], meta["output_budget"]) == (mod.TURN_BUDGET, mod.OUTPUT_BUDGET)
    rows = [json.loads(line) for line in (tmp_path / "transcript.jsonl").read_text().splitlines()]
    assert [sorted(r) for r in rows] == [["assistant", "stop"], ["args", "result", "tool"], ["assistant", "stop"]]


def test_the_turn_budget_stops_a_run_that_never_ends(tmp_path):
    mod = agent_module()
    meta, _, chat, _ = run(mod, tmp_path, [call(mod) for _ in range(mod.TURN_BUDGET + 5)])
    assert meta["stop_reason"] == "turn_budget" and meta["turns"] == mod.TURN_BUDGET == len(chat.asked)


def test_the_output_budget_caps_each_turn_and_stops_the_run(tmp_path):
    mod = agent_module()
    big = mod.OUTPUT_BUDGET - 30_000
    meta, context, chat, _ = run(mod, tmp_path, [call(mod, big), mod.Turn("max_tokens", [], 10, 0, 0, 30_000, []), call(mod)])
    # the second turn may write only what is left; it is cut, and no third turn is started
    assert chat.asked == [mod.MAX_TOKENS, 30_000]
    assert meta["stop_reason"] == "output_budget" and meta["cut"] == 1 and context.n_output_tokens == mod.OUTPUT_BUDGET


def test_a_cut_turn_is_dropped_and_the_model_told(tmp_path):
    mod = agent_module()
    meta, _, chat, _ = run(mod, tmp_path, [mod.Turn("max_tokens", [], 10, 0, 0, 64_000, []), mod.Turn("end_turn", [], 10, 0, 0, 10, [])])
    assert meta["stop_reason"] == "end_turn" and meta["continued"] == 1
    assert chat.notes == [mod.CUT_NOTE] and len(chat.kept) == 1


def test_the_budget_is_above_every_successful_run_on_record():
    """The budget was picked from the runs in results/: no attempt that scored above zero without
    timing out used more turns or output tokens than it allows."""
    import csv

    mod = agent_module()
    rows = {(r["run"], r["trial"]): r for r in csv.DictReader((ROOT / "results" / "trials.csv").open())}
    top_turns = top_output = seen = 0
    for path in (ROOT / "results").glob("**/result.json"):
        r = json.loads(path.read_text())
        row = rows.get((str(path.parents[1].relative_to(ROOT / "results")), r["trial_name"]))
        agent = r.get("agent_result") or {}
        if not row or row["timed_out"] != "0" or not row["score"] or float(row["score"]) <= 0:
            continue
        seen += 1
        top_turns = max(top_turns, (agent.get("metadata") or {}).get("turns") or 0)
        top_output = max(top_output, agent.get("n_output_tokens") or 0)
    assert seen > 1000
    assert top_turns < mod.TURN_BUDGET and top_output < mod.OUTPUT_BUDGET, (top_turns, top_output)


def test_prices_pick_the_long_rate_over_the_threshold():
    mod = agent_module()
    t = mod.Turn("end_turn", [], 1_000_000, 0, 0, 0, [])
    assert mod.cost_usd("claude-sonnet-5-5", t) == pytest.approx(2.0)
    assert mod.cost_usd("claude-haiku-5-5", t) == pytest.approx(0.5)  # over 100K
    assert mod.cost_usd("gpt-6.3-astra", t) == pytest.approx(16.0)  # over 272K
    small = mod.Turn("end_turn", [], 50_000, 50_000, 50_000, 10_000, [])
    assert mod.cost_usd("gpt-6.3-astra", small) == pytest.approx((8 + 0.4 + 10) / 20 + 0.4)
    assert mod.cost_usd("claude-opus-5-5", small) == pytest.approx((4 + 0.4 + 5) / 20 + 0.2)
    assert {p["provider"] for p in mod.PRICES.values()} == set(mod.CHATS)


class Item:
    def __init__(self, **d):
        self.d = d

    def to_dict(self):
        return self.d


def openai_chat(mod, response):
    class Stream:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get_final_response(self):
            return response

    sent = {}

    def stream(**kwargs):
        sent.update(kwargs)
        return Stream()

    fake = types.ModuleType("openai")
    fake.AsyncOpenAI = lambda: NS(responses=NS(stream=stream))
    sys.modules["openai"] = fake
    try:
        chat = mod.OpenAIChat("gpt-6.3-astra", [{"name": "bank_pay", "description": "Pay", "args": {"type": "object"}}], "job")
    finally:
        del sys.modules["openai"]
    return chat, sent


def usage(total=1000, cached=600, wrote=300, out=50):
    return NS(input_tokens=total, output_tokens=out, input_tokens_details=NS(cached_tokens=cached, cache_write_tokens=wrote))


def test_openai_turn_with_calls_is_passed_back_whole():
    mod = agent_module()
    reasoning = Item(type="reasoning", id="rs_1", encrypted_content="x")
    fc = Item(type="function_call", call_id="call_1", name="bank_pay", arguments='{"id": 1}')
    chat, sent = openai_chat(mod, NS(output=[reasoning, fc], status="completed", incomplete_details=None, usage=usage()))
    turn = asyncio.run(chat.turn(5000))
    assert sent["max_output_tokens"] == 5000 and sent["store"] is False and sent["instructions"] == mod.SYSTEM
    assert sent["tools"] == [{"type": "function", "name": "bank_pay", "description": "Pay", "parameters": {"type": "object"}, "strict": False}]
    assert turn.stop == "tool_use" and turn.calls == [("call_1", "bank_pay", {"id": 1})]
    assert (turn.fresh, turn.read, turn.wrote, turn.output) == (100, 600, 300, 50)
    chat.keep(turn)
    chat.results([("call_1", "ok")])
    assert chat.input == [{"role": "user", "content": "job"}, reasoning.d, fc.d, {"type": "function_call_output", "call_id": "call_1", "output": "ok"}]


@pytest.mark.parametrize(
    ("status", "reason", "content", "want"),
    [
        ("completed", None, [{"type": "output_text", "text": "done"}], "end_turn"),
        ("incomplete", "max_output_tokens", [], "max_tokens"),
        ("incomplete", "content_filter", [], "refusal"),
        ("completed", None, [{"type": "refusal", "refusal": "no"}], "refusal"),
        ("failed", None, [], "failed"),
    ],
)
def test_openai_stops_are_recorded_in_the_shared_words(status, reason, content, want):
    mod = agent_module()
    out = [Item(type="message", role="assistant", content=content)] if content else []
    chat, _ = openai_chat(mod, NS(output=out, status=status, incomplete_details=NS(reason=reason) if reason else None, usage=usage()))
    assert asyncio.run(chat.turn(100)).stop == want
