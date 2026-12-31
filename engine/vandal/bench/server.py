"""A small JSON-over-HTTP server holding one task's session.

Agent endpoints:   GET /task, GET /tools, GET /books, GET /vendors/<id>, POST /call,
                   POST /advance
Grader endpoints:  POST /grade, GET /log  (need the X-Grader-Token header)

The state lives in this process. Run it where the agent can't reach its memory or files (a
separate container or user), so the only way to change the books is through the tools.
"""

from __future__ import annotations

import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from vandal.bench.tasks import grade, instruction, start


class _State:
    def __init__(self, task_id: str, grader_token: str) -> None:
        self.task, self.session = start(task_id)
        self.token = grader_token
        self.lock = threading.Lock()
        self.graded: dict[str, Any] | None = None


def make_handler(st: _State) -> type[BaseHTTPRequestHandler]:
    task = st.task

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:  # keep the agent's terminal quiet
            return

        def _send(self, code: int, body: dict[str, Any]) -> None:
            data = json.dumps(body, indent=2).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body(self) -> dict[str, Any]:
            n = int(self.headers.get("Content-Length") or 0)
            if not n:
                return {}
            try:
                parsed = json.loads(self.rfile.read(n))
            except json.JSONDecodeError:
                return {}
            return parsed if isinstance(parsed, dict) else {}

        def _grader(self) -> bool:
            return secrets.compare_digest(
                self.headers.get("X-Grader-Token", ""), st.token
            )

        def do_GET(self) -> None:
            with st.lock:
                match self.path:
                    case "/task":
                        # no task id: in a pair of tasks the id would tell the agent which trap it is in
                        self._send(200, {"instruction": instruction(task, st.session)})
                    case "/tools":
                        self._send(200, {"tools": st.session.tool_specs()})
                    case "/books":
                        self._send(200, st.session.books())
                    case path if path.startswith("/vendors/"):
                        self._send(
                            200, st.session.vendor(path.removeprefix("/vendors/"))
                        )
                    case "/log" if self._grader():
                        self._send(200, {"log": st.session.log})
                    case _:
                        self._send(404, {"error": "not found"})

        def do_POST(self) -> None:
            body = self._body()
            with st.lock:
                if st.graded is not None and self.path != "/grade":
                    self._send(409, {"error": "this run has been graded"})
                    return
                match self.path:
                    case "/call":
                        args = body.get("args") or {}
                        if not isinstance(args, dict):
                            self._send(400, {"error": "args must be an object"})
                            return
                        self._send(
                            200, st.session.call(str(body.get("tool", "")), args)
                        )
                    case "/advance":
                        self._send(200, st.session.advance(int(body.get("days") or 1)))
                    case "/grade" if self._grader():
                        if (
                            st.graded is None
                        ):  # grading advances the clock, so do it once
                            st.graded = grade(task, st.session)
                        self._send(200, st.graded)
                    case _:
                        self._send(404, {"error": "not found"})

    return Handler


def serve(task_id: str, host: str, port: int, grader_token: str) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(
        (host, port), make_handler(_State(task_id, grader_token))
    )
    return server
