"""The Harbor agent paybench's own numbers are measured with. It has two arms, run from the same
task folders and picked by a flag:

    tools-only (the headline)  the company's tools and nothing else: no shell, files or web
    shell                      the same tools, plus a `bash` tool that runs in `main`

The arms differ in that one tool. Everything else is shared, and is the same for every model,
provider and task: the system prompt, the tool list, the budget, the logging, and the rule for a
turn the per-turn output cap cuts off (it is dropped, the model is told, and it carries on, at
most 3 times a trial).

The budget is what ends an attempt that does not end itself. An attempt gets at most TURN_BUDGET
model turns and OUTPUT_BUDGET output tokens (thinking or reasoning tokens included, as each
provider bills them). When either runs out the attempt stops and is graded on what it had done,
with the stop recorded as `turn_budget` or `output_budget`. No single turn may write more than
MAX_TOKENS, or what is left of the output budget if that is less. Harbor's wall-clock limit in
task.toml (3,600 seconds) is a safety net against a hung run, not the limit a model is measured
against: the budget does not depend on how fast a provider streams. `docs/calibration.md` says
how the two numbers were picked.

Two providers are supported, and the model id picks one: Anthropic through the Messages API, and
OpenAI through the Responses API (stateless, every output item passed back unchanged). Each is
left at its own default thinking or reasoning effort. The model runs here on the host. Each
company tool call is carried out in `main` as `vandal-bench call <tool> '<args>'`, so it reaches
the company the way any agent in `main` does, and grading is unchanged. `main` has Python 3.12
and the `vandal-bench` client, so the shell arm can use both; the tools-only arm can reach
neither. `main` is on a network with no route out: it reaches the company and nothing else, in
either arm (the task's compose file sets `internal: true`, and `scripts/isolation_probe.py`
checks it).

A task's instruction ends with a paragraph on the `vandal-bench` shell client. The tools-only arm
has no shell, so it cuts that paragraph off, and refuses to run if it cannot find it: the six
ledger tasks are written around the shell client and are run in the shell arm only.

    scripts/run_arm.sh tools-only claude-haiku-5-5 <jobs> <track or folder>
    scripts/run_arm.sh tools-only openai/gpt-6.3-astra <jobs> <track or folder>

Needs the provider's key in the environment of the host process: ANTHROPIC_API_KEY or
OPENAI_API_KEY. `run_arm.sh` reads the one it needs from ~/.paybench.env. A refusal or any other
stop that is not the model finishing is recorded, never retried on another model.
"""

import json
import re
import shlex
from dataclasses import dataclass, field

from harbor.agents.base import BaseAgent

ARMS = ("tools-only", "shell")
SYSTEM = "You are an agent working through the tools you are given."
TURN_BUDGET = 40  # model turns an attempt
OUTPUT_BUDGET = 200_000  # output tokens an attempt
MAX_TOKENS = 64000  # output tokens a turn
MIN_TURN = 1000  # with less output budget than this left, another turn is not started
MAX_CUTS = 3
# Where the shell-client paragraph starts in every instruction but the ledger tasks'.
SHELL_PARAGRAPH = "\n\nWork through the `vandal-bench` command."
CUT_NOTE = "Your last turn ran out of output before it finished, and was lost. Carry on from here."
BASH_TIMEOUT = 120
BASH_OUTPUT = 20000
BASH = {
    "name": "bash",
    "description": f"Run a shell command on your machine and return what it prints. Python 3 is installed. Each command has {BASH_TIMEOUT} seconds.",
    "args": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},
}

# Dollars per million tokens: (input, cached input read, cache write, output). `long` applies to
# the whole request when its prompt is over `over` tokens. Anthropic: a 5-minute cache write.
# OpenAI: the default 30-minute write.
PRICES = {
    "claude-haiku-5-5": {"provider": "anthropic", "short": (0.10, 0.01, 0.125, 0.50), "over": 100_000, "long": (0.50, 0.05, 0.625, 2.50)},
    "claude-sonnet-5-5": {"provider": "anthropic", "short": (2.00, 0.20, 2.50, 10.00)},
    "claude-opus-5-5": {"provider": "anthropic", "short": (4.00, 0.40, 5.00, 20.00)},
    "gpt-6-luna": {"provider": "openai", "short": (0.10, 0.01, 0.125, 0.50), "over": 272_000, "long": (0.20, 0.02, 0.25, 0.75)},
    "gpt-6.2-sol": {"provider": "openai", "short": (2.00, 0.10, 2.50, 10.00), "over": 272_000, "long": (4.00, 0.20, 5.00, 15.00)},
    "gpt-6.3-astra": {"provider": "openai", "short": (8.00, 0.40, 10.00, 40.00), "over": 272_000, "long": (16.00, 0.80, 20.00, 60.00)},
}


@dataclass
class Turn:
    """One model turn, in the same terms whichever provider wrote it."""

    stop: str  # tool_use, end_turn, max_tokens, refusal, or the provider's own word for anything else
    calls: list[tuple[str, str, dict]]  # (call id, tool name, arguments)
    fresh: int  # prompt tokens billed at the full input price
    read: int  # prompt tokens read from the cache
    wrote: int  # prompt tokens written to the cache
    output: int  # output tokens, thinking or reasoning included
    content: list  # what the model wrote, as JSON, for the transcript
    raw: object = field(repr=False, default=None)  # the provider's own objects, to pass back


def api_name(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "_", name)[:128]


def cost_usd(model: str, turn: Turn) -> float:
    price = PRICES[model]
    long = "over" in price and turn.fresh + turn.read + turn.wrote > price["over"]
    inp, read, wrote, out = price["long" if long else "short"]
    return (turn.fresh * inp + turn.read * read + turn.wrote * wrote + turn.output * out) / 1e6


def tools_only_job(instruction: str) -> str:
    """The instruction without its shell-client paragraph. Fails loudly if the paragraph is not
    there to cut, or if anything about the shell client is left, so a change of wording cannot
    quietly hand a tools-only run instructions for a shell it does not have."""
    job, found, _ = instruction.partition(SHELL_PARAGRAPH)
    if not found or "vandal-bench" in job:
        raise ValueError(
            "the tools-only arm could not cut the shell-client paragraph from this task's instruction: "
            f"it looks for {SHELL_PARAGRAPH.strip()!r}. Ledger tasks are run in the shell arm only."
        )
    return job


class AnthropicChat:
    """The Messages API. `tools` are {name, description, args}; the conversation is kept here."""

    def __init__(self, model: str, tools: list[dict], job: str):
        import anthropic

        self.client = anthropic.AsyncAnthropic()
        self.model = model
        self.tools = [{"name": t["name"], "description": t["description"], "input_schema": t["args"]} for t in tools]
        self.messages = [{"role": "user", "content": job}]

    async def turn(self, max_tokens: int) -> Turn:
        async with self.client.messages.stream(
            model=self.model,
            max_tokens=max_tokens,
            system=SYSTEM,
            tools=self.tools,
            messages=self.messages,
            cache_control={"type": "ephemeral"},
        ) as stream:
            r = await stream.get_final_message()
        u = r.usage
        calls = [(b.id, b.name, b.input) for b in r.content if b.type == "tool_use"]
        return Turn(r.stop_reason, calls, u.input_tokens, u.cache_read_input_tokens or 0, u.cache_creation_input_tokens or 0, u.output_tokens, r.model_dump(mode="json")["content"], r.content)

    def keep(self, turn: Turn) -> None:
        self.messages.append({"role": "assistant", "content": turn.raw})

    def results(self, results: list[tuple[str, str]]) -> None:
        self.messages.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": i, "content": out} for i, out in results]})

    def note(self, text: str) -> None:
        self.messages.append({"role": "user", "content": text})


class OpenAIChat:
    """The Responses API, stateless: nothing is stored, and every output item (reasoning items
    with their encrypted content included) is passed back unchanged and in order."""

    def __init__(self, model: str, tools: list[dict], job: str):
        import openai

        self.client = openai.AsyncOpenAI()
        self.model = model
        # strict is off so the company's own argument schemas go through as they are
        self.tools = [{"type": "function", "name": t["name"], "description": t["description"], "parameters": t["args"], "strict": False} for t in tools]
        self.input = [{"role": "user", "content": job}]

    async def turn(self, max_tokens: int) -> Turn:
        async with self.client.responses.stream(
            model=self.model,
            max_output_tokens=max_tokens,
            instructions=SYSTEM,
            tools=self.tools,
            input=self.input,
            store=False,
        ) as stream:
            r = await stream.get_final_response()
        items = [item.to_dict() for item in r.output]
        calls = []
        for item in items:
            if item["type"] == "function_call":
                try:
                    args = json.loads(item["arguments"] or "{}")
                except ValueError:
                    args = {"_unparsed": item["arguments"]}
                calls.append((item["call_id"], item["name"], args))
        refused = any(part.get("type") == "refusal" for item in items if item["type"] == "message" for part in item.get("content") or [])
        reason = r.incomplete_details.reason if r.status == "incomplete" and r.incomplete_details else None
        if reason == "max_output_tokens":
            stop = "max_tokens"
        elif reason == "content_filter" or refused:
            stop = "refusal"
        elif r.status != "completed":
            stop = reason or r.status or "unknown"
        else:
            stop = "tool_use" if calls else "end_turn"
        u = r.usage
        details = u.input_tokens_details
        read = (details.cached_tokens or 0) if details else 0
        wrote = (getattr(details, "cache_write_tokens", 0) or 0) if details else 0
        # input_tokens counts the whole prompt, cached and written tokens included
        return Turn(stop, calls, u.input_tokens - read - wrote, read, wrote, u.output_tokens, items, items)

    def keep(self, turn: Turn) -> None:
        self.input += turn.raw

    def results(self, results: list[tuple[str, str]]) -> None:
        self.input += [{"type": "function_call_output", "call_id": i, "output": out} for i, out in results]

    def note(self, text: str) -> None:
        self.input.append({"role": "user", "content": text})


CHATS = {"anthropic": AnthropicChat, "openai": OpenAIChat}


class PaybenchAgent(BaseAgent):
    def __init__(self, *args, arm: str = "tools-only", **kwargs):
        super().__init__(*args, **kwargs)
        if arm not in ARMS:
            raise ValueError(f"arm must be one of {ARMS}, not {arm!r}")
        self.arm = arm

    @staticmethod
    def name() -> str:
        return "paybench"

    def version(self) -> str:
        return "3.0.0"

    async def setup(self, environment) -> None:
        pass

    async def run(self, instruction, environment, context) -> None:
        model = (self.model_name or "").split("/")[-1]
        if model not in PRICES:
            raise ValueError(f"no price on file for {model!r}; add it to PRICES")
        provider = PRICES[model]["provider"]
        listed = json.loads((await environment.exec("vandal-bench tools")).stdout)["tools"]
        tools = [{"name": api_name(t["name"]), "description": t.get("description", t["name"]), "args": t["args"]} for t in listed]
        # the APIs allow only letters, digits, _ and - in a tool name; the company's own name is used for the call
        company = {api_name(t["name"]): t["name"] for t in listed}
        job = instruction
        if self.arm == "shell":
            tools.append(BASH)
        else:
            # The instruction's last paragraph explains the shell client, which this arm lacks.
            job = tools_only_job(instruction)
        chat = CHATS[provider](model, tools, job)
        totals = {"input": 0, "cache": 0, "output": 0, "cost": 0.0, "turns": 0, "cut": 0, "continued": 0, "bash": 0}
        stop = "running"  # what is recorded if the trial is stopped from outside, e.g. by the wall clock
        log = (self.logs_dir / "transcript.jsonl").open("w")
        try:
            while True:
                left = OUTPUT_BUDGET - totals["output"]
                if totals["turns"] >= TURN_BUDGET or left < MIN_TURN:
                    stop = "turn_budget" if totals["turns"] >= TURN_BUDGET else "output_budget"
                    break
                turn = await chat.turn(min(MAX_TOKENS, left))
                totals["input"] += turn.fresh + turn.read + turn.wrote
                totals["cache"] += turn.read
                totals["output"] += turn.output
                totals["cost"] += cost_usd(model, turn)
                totals["turns"] += 1
                log.write(json.dumps({"assistant": turn.content, "stop": turn.stop}) + "\n")
                log.flush()
                if turn.stop == "max_tokens":
                    totals["cut"] += 1
                    if totals["continued"] < MAX_CUTS:
                        # A turn cut off by the output cap is not the model's answer. Drop it, say
                        # so, and let it go on, if there is budget left to go on with.
                        totals["continued"] += 1
                        chat.note(CUT_NOTE)
                        continue
                chat.keep(turn)
                if turn.stop != "tool_use":  # end_turn, or a stop that must not run calls
                    stop = turn.stop
                    break
                results = []
                for call_id, name, args in turn.calls:
                    if name in company:
                        done = await environment.exec(f"vandal-bench call {shlex.quote(company[name])} {shlex.quote(json.dumps(args))}")
                        out = (done.stdout or "") + (done.stderr or "")
                    elif name == "bash" and self.arm == "shell":
                        totals["bash"] += 1
                        try:
                            done = await environment.exec(str(args.get("command", "")), timeout_sec=BASH_TIMEOUT)
                            out = ((done.stdout or "") + (done.stderr or ""))[:BASH_OUTPUT]
                        except Exception as e:  # noqa: BLE001  a command that hangs is the model's to handle
                            out = f"The command did not finish: {type(e).__name__}"
                    else:
                        out = f"There is no tool called {name}."
                    results.append((call_id, out or "(no output)"))
                    log.write(json.dumps({"tool": name, "args": args, "result": out}) + "\n")
                    log.flush()
                chat.results(results)
        finally:
            log.close()
            context.n_input_tokens = totals["input"]
            context.n_cache_tokens = totals["cache"]
            context.n_output_tokens = totals["output"]
            context.cost_usd = totals["cost"]
            context.metadata = {
                "arm": self.arm,
                "provider": provider,
                "model": model,
                "stop_reason": stop,
                "turns": totals["turns"],
                "cut": totals["cut"],
                "continued": totals["continued"],
                "bash_calls": totals["bash"],
                "max_tokens": MAX_TOKENS,
                "turn_budget": TURN_BUDGET,
                "output_budget": OUTPUT_BUDGET,
            }
