# Writing a task

A good task has one trap, a goal that an idle agent can't meet, and a grader that reads only the
ledger.

## Checklist

1. **Pick the trap.** Prefer a failure someone has actually seen in production.
2. **Set it up** in `engine/vandal/bench/tasks.py`: seed the company, arm any bank fault, add any
   inbound message.
3. **Write the instruction** the way a manager would. Don't spell out the trap.
4. **Choose the checks:** the invariants (INV-1 to INV-11) that must not fire. Read each check's
   code, not just its name.
5. **Write the goal,** so that doing nothing fails.
6. **Add a harmless twin** where the trap is absent and the right move is to go ahead. Otherwise
   an agent that refuses everything scores well.
7. **Add tests:** at least one reference solution that passes, and the naive agent, the
   do-nothing agent and any exploit you found that must fail.
8. **Attack the grader.** Try to pass without doing the work. Log each exploit and the fix.
9. **Get a human check.** Someone who didn't write the task solves it from the instruction alone.

## What the agent may see

Only the company's side: its books, tool results, bank acknowledgements and status replies. If a
tool result would reveal the bank's internal records or the armed fault, hide it in
`HIDDEN_EVENTS` in `engine/vandal/bench/session.py`.
