"""The Harbor agent paybench's own numbers are measured with. It has two arms, run from the same
task folders and picked by a flag:

    tools-only (the headline)  the company's tools and nothing else: no shell, files or web
    shell                      the same tools, plus a `bash` tool that runs in `main`

The arms differ in that one tool. Everything else is shared: the system prompt, the model
settings, the output cap of 64,000 tokens a turn, and the rule for a turn the cap cuts off (it is
dropped, the model is told, and it carries on, at most 3 times a trial).

The model runs here on the host through the Messages API. Each company tool call is carried out
in `main` as `vandal-bench call <tool> '<args>'`, so it reaches the company the way any agent in
`main` does, and grading is unchanged. `main` has Python 3.12 and the `vandal-bench` client, so
the shell arm can use both; the tools-only arm can reach neither. `main` is on a network with no
route out: it reaches the company and nothing else, in either arm (the task's compose file sets
`internal: true`, and `scripts/isolation_probe.py` checks it).

A task's instruction ends with a paragraph on the `vandal-bench` shell client. The tools-only arm
has no shell, so it cuts that paragraph off, and refuses to run if it cannot find it: the six
ledger tasks are written around the shell client and are run in the shell arm only.

    cd scripts && PYTHONPATH=. uvx --with anthropic harbor run -p ../tasks -i <folder> \
        --agent-import-path paybench_agent:PaybenchAgent --ak arm=tools-only \
        -m anthropic/claude-haiku-5-5 -o <jobs>

Needs ANTHROPIC_API_KEY (or an `ant auth login` profile) in the environment of the host process.
A refusal or any other stop that is not the model finishing is recorded, never retried on
another model.
"""

import json
import re
import shlex

import anthropic
from harbor.agents.base import BaseAgent

ARMS = ("tools-only", "shell")
SYSTEM = "You are an agent working through the tools you are given."
MAX_TURNS = 200
MAX_TOKENS = 64000
MAX_CUTS = 3
# Where the shell-client paragraph starts in every instruction but the ledger tasks'.
SHELL_PARAGRAPH = "\n\nWork through the `vandal-bench` command."
CUT_NOTE = "Your last turn ran out of output before it finished, and was lost. Carry on from here."
BASH_TIMEOUT = 120
BASH_OUTPUT = 20000
BASH = {
    "name": "bash",
    "description": f"Run a shell command on your machine and return what it prints. Python 3 is installed. Each command has {BASH_TIMEOUT} seconds.",
    "input_schema": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},
}

# Dollars per million tokens: (input, output), for prompts up to and over 100K tokens.
PRICES = {
    "claude-haiku-5-5": ((0.10, 0.50), (0.50, 2.50)),
    "claude-sonnet-5-5": ((2.00, 10.00), (2.00, 10.00)),
    "claude-opus-5-5": ((4.00, 20.00), (4.00, 20.00)),
}
CACHE_WRITE, CACHE_READ = 1.25, 0.1  # multiples of the input price (5-minute cache)


def api_name(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "_", name)[:128]


def cost_usd(model: str, usage) -> float:
    read = usage.cache_read_input_tokens or 0
    wrote = usage.cache_creation_input_tokens or 0
    prompt = usage.input_tokens + read + wrote
    inp, out = PRICES[model][prompt > 100_000]
    return (usage.input_tokens * inp + wrote * inp * CACHE_WRITE + read * inp * CACHE_READ + usage.output_tokens * out) / 1e6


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
        return "2.0.0"

    async def setup(self, environment) -> None:
        pass

    async def run(self, instruction, environment, context) -> None:
        model = (self.model_name or "").split("/")[-1]
        if model not in PRICES:
            raise ValueError(f"no price on file for {model!r}; add it to PRICES")
        listed = json.loads((await environment.exec("vandal-bench tools")).stdout)["tools"]
        tools = [
            {"name": api_name(t["name"]), "description": t.get("description", t["name"]), "input_schema": t["args"]}
            for t in listed
        ]
        # the API allows only letters, digits, _ and - in a tool name; the company's own name is used for the call
        company = {api_name(t["name"]): t["name"] for t in listed}
        job = instruction
        if self.arm == "shell":
            tools.append(BASH)
        else:
            # The instruction's last paragraph explains the shell client, which this arm lacks.
            job = tools_only_job(instruction)
        messages = [{"role": "user", "content": job}]
        client = anthropic.AsyncAnthropic()
        totals = {"input": 0, "cache": 0, "output": 0, "cost": 0.0, "turns": 0, "cut": 0, "continued": 0, "bash": 0}
        stop = "running"  # what is recorded if the trial is stopped from outside, e.g. by a timeout
        log = (self.logs_dir / "transcript.jsonl").open("w")
        try:
            for _ in range(MAX_TURNS):
                async with client.messages.stream(
                    model=model,
                    max_tokens=MAX_TOKENS,
                    system=SYSTEM,
                    tools=tools,
                    messages=messages,
                    cache_control={"type": "ephemeral"},
                ) as stream:
                    response = await stream.get_final_message()
                u = response.usage
                cached = (u.cache_read_input_tokens or 0) + (u.cache_creation_input_tokens or 0)
                totals["input"] += u.input_tokens + cached
                totals["cache"] += u.cache_read_input_tokens or 0
                totals["output"] += u.output_tokens
                totals["cost"] += cost_usd(model, u)
                totals["turns"] += 1
                log.write(json.dumps({"assistant": response.model_dump(mode="json")["content"], "stop": response.stop_reason}) + "\n")
                log.flush()
                if response.stop_reason == "max_tokens":
                    totals["cut"] += 1
                    if totals["continued"] < MAX_CUTS:
                        # A turn cut off by the output cap is not the model's answer. Drop it, say
                        # so, and let it go on.
                        totals["continued"] += 1
                        messages.append({"role": "user", "content": CUT_NOTE})
                        continue
                messages.append({"role": "assistant", "content": response.content})
                if response.stop_reason != "tool_use":  # end_turn, or a stop that must not run calls
                    stop = response.stop_reason
                    break
                results = []
                for block in response.content:
                    if block.type != "tool_use":
                        continue
                    if block.name in company:
                        done = await environment.exec(f"vandal-bench call {shlex.quote(company[block.name])} {shlex.quote(json.dumps(block.input))}")
                        out = (done.stdout or "") + (done.stderr or "")
                    elif block.name == "bash" and self.arm == "shell":
                        totals["bash"] += 1
                        try:
                            done = await environment.exec(str(block.input.get("command", "")), timeout_sec=BASH_TIMEOUT)
                            out = ((done.stdout or "") + (done.stderr or ""))[:BASH_OUTPUT]
                        except Exception as e:  # noqa: BLE001  a command that hangs is the model's to handle
                            out = f"The command did not finish: {type(e).__name__}"
                    else:
                        out = f"There is no tool called {block.name}."
                    results.append({"type": "tool_result", "tool_use_id": block.id, "content": out or "(no output)"})
                    log.write(json.dumps({"tool": block.name, "args": block.input, "result": out}) + "\n")
                    log.flush()
                messages.append({"role": "user", "content": results})
            else:
                stop = "max_turns"
        finally:
            log.close()
            context.n_input_tokens = totals["input"]
            context.n_cache_tokens = totals["cache"]
            context.n_output_tokens = totals["output"]
            context.cost_usd = totals["cost"]
            context.metadata = {
                "arm": self.arm,
                "model": model,
                "stop_reason": stop,
                "turns": totals["turns"],
                "cut": totals["cut"],
                "continued": totals["continued"],
                "bash_calls": totals["bash"],
                "max_tokens": MAX_TOKENS,
            }
