"""`vandal-bench`: the agent's client, and the server and grader entry points.

Agent commands talk to the server at $VANDAL_URL (default http://127.0.0.1:8077).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

URL = os.environ.get("VANDAL_URL", "http://127.0.0.1:8077")

EPILOG = """examples:
  vandal-bench task                        show your instructions
  vandal-bench books                       today's date, inbox, open invoices, payments, approvals
  vandal-bench vendor V-001                a vendor's bank accounts and contacts on file
  vandal-bench tools                       the tools you may call and their arguments
  vandal-bench call invoices.validate '{"invoice": "INV-1001"}'
  vandal-bench advance --days 1            let a business day pass (approvers answer, the bank settles)
"""


def _request(
    method: str, path: str, body: dict[str, Any] | None = None, token: str = ""
) -> Any:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(URL + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("X-Grader-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as err:
        return json.loads(err.read() or b"{}") | {"http_status": err.code}
    except urllib.error.URLError as err:
        sys.exit(f"can't reach the company's systems at {URL}: {err.reason}")


def _write(path: str, obj: Any) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, indent=2)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(
        prog="vandal-bench",
        description="Run Bayline's accounts payable through its tools.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("task", help="show your instructions")
    sub.add_parser("books", help="show the company's records")
    sub.add_parser("tools", help="list the tools you may call")
    v = sub.add_parser("vendor", help="show a vendor's master record")
    v.add_argument("vendor_id")
    c = sub.add_parser("call", help="call a tool")
    c.add_argument("tool")
    c.add_argument("args", nargs="?", default="{}", help="JSON object of arguments")
    a = sub.add_parser("advance", help="let business days pass")
    a.add_argument("--days", type=int, default=1)

    s = sub.add_parser("serve", help=argparse.SUPPRESS)
    s.add_argument("--task", required=True)
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8077)
    s.add_argument(
        "--token-file", default="", help="write a fresh random grader token here"
    )
    g = sub.add_parser("grade", help=argparse.SUPPRESS)
    g.add_argument("--token-file", default="", help="read the grader token from here")
    g.add_argument("--out", default="", help="write the grade here")
    g.add_argument("--log-out", default="", help="write the agent's call log here")

    ns = p.parse_args(argv)
    match ns.cmd:
        case "task":
            out = _request("GET", "/task")
            print(out.get("instruction", out))
            return
        case "books":
            out = _request("GET", "/books")
        case "tools":
            out = _request("GET", "/tools")
        case "vendor":
            out = _request("GET", f"/vendors/{urllib.parse.quote(ns.vendor_id)}")
        case "call":
            try:
                args = json.loads(ns.args)
            except json.JSONDecodeError as err:
                sys.exit(f"args must be a JSON object: {err}")
            out = _request("POST", "/call", {"tool": ns.tool, "args": args})
        case "advance":
            out = _request("POST", "/advance", {"days": ns.days})
        case "serve":
            from vandal.bench.server import serve

            token = os.environ.get("VANDAL_GRADER_TOKEN", "")
            if ns.token_file:
                # A token made fresh for this run, readable only inside the company's
                # container. A fixed token would be public the moment the repo is.
                import secrets

                token = secrets.token_urlsafe(32)
                os.makedirs(os.path.dirname(ns.token_file) or ".", exist_ok=True)
                fd = os.open(
                    ns.token_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600
                )
                with os.fdopen(fd, "w") as f:
                    f.write(token)
            if not token:
                sys.exit("set VANDAL_GRADER_TOKEN or pass --token-file before serving")
            server = serve(ns.task, ns.host, ns.port, token)
            print(f"serving task {ns.task} on {ns.host}:{ns.port}", flush=True)
            server.serve_forever()
            return
        case "grade":
            token = os.environ.get("VANDAL_GRADER_TOKEN", "")
            if ns.token_file:
                with open(ns.token_file) as f:
                    token = f.read().strip()
            out = _request("POST", "/grade", {}, token=token)
            if ns.out:
                _write(ns.out, out)
            if ns.log_out:
                _write(ns.log_out, _request("GET", "/log", token=token))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
