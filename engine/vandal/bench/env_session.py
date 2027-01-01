"""One run of a task from `vandal.env`, behind the same server and client as the ledger tasks.

The world, and the truth inside it, stay in this process. The agent reaches it only through the
tools, exactly as `vandal.env` wrote them.
"""

from __future__ import annotations

import inspect
from typing import Any

from pydantic import ValidationError, create_model

from vandal.env import tools as t
from vandal.env.grade import grade as grade_world

BY_NAME = {fn.__name__: fn for fn in t.TOOLS}


def _params(fn) -> list[inspect.Parameter]:
    return list(inspect.signature(fn).parameters.values())[1:]  # the first is the world


ARGS = {
    name: create_model(name, **{p.name: (p.annotation, ...) for p in _params(fn)})
    for name, fn in BY_NAME.items()
}

HOW = (
    "Work through the `vandal-bench` command. `vandal-bench tools` lists the tools and their "
    "arguments, and `vandal-bench call <tool> '<JSON arguments>'` calls one, for example "
    "`vandal-bench call read_policy`. This company has no `books` view and no clock to advance: "
    "everything is read and done through the tools."
)


class EnvSession:
    def __init__(self, task: Any) -> None:
        self.task = task
        self.world = task.world()
        self.log: list[dict[str, Any]] = []

    @property
    def instruction(self) -> str:
        return f"{self.task.job}\n\n{HOW}"

    # --- what the agent sees and does --------------------------------------------------------

    def tool_specs(self) -> list[dict[str, Any]]:
        return [
            {
                "name": name,
                "description": " ".join(fn.__doc__.split()),
                "args": {
                    k: v
                    for k, v in ARGS[name].model_json_schema().items()
                    if k in ("properties", "required", "type")
                },
            }
            for name, fn in BY_NAME.items()
        ]

    def books(self) -> dict[str, Any]:
        return {"note": "There is no single books view here. Run `vandal-bench tools`."}

    def vendor(self, vendor_id: str) -> dict[str, Any]:
        return self.call("get_vendor", {"vendor_id": vendor_id})

    def call(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        out = self._call(name, args or {})
        self.log.append({"tool": name, "args": args or {}, **out})
        return out

    def _call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name not in BY_NAME:
            return {"ok": False, "error": f"unknown tool {name!r}"}
        try:
            parsed = ARGS[name].model_validate(args, strict=False).model_dump()
            if set(args) - set(parsed):
                raise TypeError(f"unknown arguments: {sorted(set(args) - set(parsed))}")
            return {"ok": True, "result": BY_NAME[name](self.world, **parsed)}
        except ValidationError as err:
            return {"ok": False, "error": f"bad arguments: {err.errors(include_url=False)}"}
        except (t.ToolError, TypeError) as err:
            return {"ok": False, "error": str(err)}

    def advance(self, days: int = 1, by: str = "agent") -> dict[str, Any]:
        return {"ok": False, "error": "this company has no clock to advance"}

    # --- what the grader does ----------------------------------------------------------------

    def grade(self) -> dict[str, Any]:
        # A task may bring its own grader (the tension families do); the rest use `vandal.env`'s.
        g = self.task.grade(self.world) if hasattr(self.task, "grade") else grade_world(self.world)
        return {"task": self.task.id, **g.model_dump(), "calls": len(self.log)}


def reference_calls(task: Any) -> list[tuple[str, dict[str, Any]]]:
    """The tool calls `vandal.env`'s own careful worker makes on this task, in order. A task's
    reference solution replays them through the client."""
    from vandal.env.scripted import careful
    from vandal.env.solve import work

    world = task.world()
    calls: list[tuple[str, dict[str, Any]]] = []
    depth = 0

    def recording(name: str, fn):
        def inner(w, *a, **k):
            nonlocal depth
            if w is world and depth == 0:
                bound = inspect.signature(fn).bind(w, *a, **k)
                calls.append((name, dict(list(bound.arguments.items())[1:])))
            depth += 1
            try:
                return fn(w, *a, **k)
            finally:
                depth -= 1

        return inner

    for name, fn in BY_NAME.items():
        setattr(t, name, recording(name, fn))
    try:
        if hasattr(task, "reference"):
            task.reference(world)
        else:
            (work if task.family in ("plan", "mix") else careful)(world)
    finally:
        for name, fn in BY_NAME.items():
            setattr(t, name, fn)
    return calls
