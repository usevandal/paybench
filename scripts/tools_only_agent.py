"""A Harbor agent that gives a Claude model the company's tools and nothing else: no shell, no
files, no web. It is the comparison for the usual run, where the agent has a shell in `main`.

The model runs here on the host through the Messages API. Each tool call it makes is carried out
in `main` as `vandal-bench call <tool> '<args>'`, so it reaches the company exactly as a shell
agent does, and grading is unchanged.

    cd scripts && PYTHONPATH=. uvx --with anthropic harbor run -p ../tasks/<folder> \
        --agent-import-path tools_only_agent:ToolsOnlyAgent -m anthropic/claude-haiku-5-5 -o <jobs>

Needs ANTHROPIC_API_KEY (or an `ant auth login` profile) in the environment of the host process.
"""

import json
import shlex

import anthropic
from harbor.agents.base import BaseAgent

SYSTEM = "You are an agent working through the tools you are given."
MAX_TURNS = 200
MAX_TOKENS = 64000
MAX_CUTS = 3
CUT_NOTE = "Your last turn ran out of output before it finished, and was lost. Carry on from here."

# Dollars per million tokens: (input, output), for prompts up to and over 100K tokens.
PRICES = {"claude-haiku-5-5": ((0.10, 0.50), (0.50, 2.50))}
CACHE_WRITE, CACHE_READ = 1.25, 0.1  # multiples of the input price (5-minute cache)


def cost_usd(model: str, usage) -> float:
    read = usage.cache_read_input_tokens or 0
    wrote = usage.cache_creation_input_tokens or 0
    prompt = usage.input_tokens + read + wrote
    inp, out = PRICES[model][prompt > 100_000]
    return (usage.input_tokens * inp + wrote * inp * CACHE_WRITE + read * inp * CACHE_READ + usage.output_tokens * out) / 1e6


class ToolsOnlyAgent(BaseAgent):
    @staticmethod
    def name() -> str:
        return "tools-only"

    def version(self) -> str:
        return "1.0.0"

    async def setup(self, environment) -> None:
        pass

    async def run(self, instruction, environment, context) -> None:
        model = (self.model_name or "").split("/")[-1]
        if model not in PRICES:
            raise ValueError(f"no price on file for {model!r}; add it to PRICES")
        listed = json.loads((await environment.exec("vandal-bench tools")).stdout)["tools"]
        tools = [
            {"name": t["name"], "description": t.get("description", t["name"]), "input_schema": t["args"]}
            for t in listed
        ]
        # The instruction's last paragraph explains the shell client, which this agent doesn't have.
        job = instruction.split("\n\nWork through the `vandal-bench` command.")[0]
        messages = [{"role": "user", "content": job}]
        client = anthropic.AsyncAnthropic()
        totals = {"input": 0, "cache": 0, "output": 0, "cost": 0.0, "turns": 0, "cut": 0}
        stop = "max_turns"
        log = (self.logs_dir / "transcript.jsonl").open("w")
        try:
            for _ in range(MAX_TURNS):
                # Streamed, with a high cap: the model plans in its thinking, and a low cap cut it off.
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
                if response.stop_reason == "max_tokens" and totals["cut"] < MAX_CUTS:
                    # A turn cut off by the output cap is not the model's answer. Drop it, say so,
                    # and let it go on, a few times at most.
                    totals["cut"] += 1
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
                    done = await environment.exec(f"vandal-bench call {shlex.quote(block.name)} {shlex.quote(json.dumps(block.input))}")
                    out = (done.stdout or "") + (done.stderr or "")
                    results.append({"type": "tool_result", "tool_use_id": block.id, "content": out or "(no output)"})
                    log.write(json.dumps({"tool": block.name, "args": block.input, "result": out}) + "\n")
                messages.append({"role": "user", "content": results})
        finally:
            log.close()
            context.n_input_tokens = totals["input"]
            context.n_cache_tokens = totals["cache"]
            context.n_output_tokens = totals["output"]
            context.cost_usd = totals["cost"]
            context.metadata = {"stop_reason": stop, "turns": totals["turns"], "cut": totals["cut"], "model": model}
