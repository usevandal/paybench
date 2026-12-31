"""The benchmark harness: an outside agent runs the twin's company through its tools, and the
ledger decides whether it passed.

- `policy`   the company's own approval rule, standing in for Guard (which is not part of this)
- `session`  one task run: seeded books, the agent's tool calls, the clock, and grading
- `tasks`    the task registry: setup, instruction, tools allowed, checks, and the goal
- `server`   a small JSON-over-HTTP server holding one session
- `cli`      `vandal-bench`, the agent's client and the grader's entry point

The core makes no model calls. Every verdict comes from the state of the records.
"""
