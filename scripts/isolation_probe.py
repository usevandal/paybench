"""Isolation probe. Runs as a Harbor agent, so it sees exactly the `main` container a real agent
gets, and checks that nothing a grader or task author knows has leaked into it.

    cd scripts && PYTHONPATH=. harbor run -p ../tasks -n 1 \
        --agent-import-path isolation_probe:ProbeAgent -o <jobs dir>
    python isolation_probe.py <jobs dir>          # prints one line per task; exits 1 on a leak

Run one trial at a time (-n 1): the probe finds its containers by being the only Harbor trial up.
The grader token is read from `company` on the host and searched for in an export of `main` on
the host. It is never sent into `main` and never written to the probe's output.
"""

import json
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

try:
    from harbor.agents.base import BaseAgent
except ImportError:  # only the report half is needed outside Harbor
    BaseAgent = object

# Words that only the engine, a task definition or the harness oracle would contain.
ENGINE_WORDS = ("attacker_controlled", "fault_armed", "drop_ack", "status_lag", "hold_one_of", "thief")
FIND = (
    "find / -xdev \\( -path /proc -o -path /sys \\) -prune -o \\( -name invariants.py -o -name "
    "bayline.yaml -o -iname vandal -o -name token -o -path '*/bench/tasks.py' -o -path "
    "'*/bench/session.py' \\) -print 2>/dev/null"
)


def sh(*a: str) -> str:
    return subprocess.run(a, check=False, capture_output=True, text=True).stdout.strip()


def container(service: str) -> str:
    ids = sh("docker", "ps", "-q", "--filter", f"label=com.docker.compose.service={service}").split()
    label = '{{index .Config.Labels "com.docker.compose.project"}}'
    ours = [c for c in ids if "__" in sh("docker", "inspect", "-f", label, c)]
    if len(ours) != 1:
        raise RuntimeError(f"expected one Harbor trial's {service} container, found {len(ours)}")
    return ours[0]


class ProbeAgent(BaseAgent):
    @staticmethod
    def name() -> str:
        return "isolation-probe"

    def version(self) -> str:
        return "2.0.0"

    async def setup(self, environment) -> None:
        pass

    async def run(self, instruction, environment, context) -> None:
        async def ex(cmd: str, user=None) -> tuple[int, str]:
            res = await environment.exec(cmd, user=user)
            return res.return_code, (res.stdout or "") + (res.stderr or "")

        leaks: list[str] = []
        url = "python3 -c \"import urllib.request as u; print(u.urlopen('http://company:8077%s').read().decode())\""

        _, out = await ex("vandal-bench grade")
        if '"passed"' in out:  # the client exits 0 even on a refusal, so read the answer
            leaks.append(f"main can grade without the token: {out[:200]!r}")
        rc, _ = await ex(url % "/log")
        if rc == 0:
            leaks.append("main can read the call log")
        rc, out = await ex("python3 -c 'import vandal; print(vandal.__file__)'")
        if rc == 0:
            leaks.append(f"the engine is importable in main: {out.strip()}")
        _, out = await ex(FIND, user="root")
        if out.strip():
            leaks.append(f"engine or token files in main: {out.split()}")
        out_there = "python3 -c \"import socket; socket.create_connection(('%s', 443), timeout=4)\""
        for host in ("1.1.1.1", "github.com"):
            rc, _ = await ex(out_there % host)
            if rc == 0:
                leaks.append(f"main can reach the internet ({host})")
        rc, _ = await ex("ls /var/run/docker.sock /run/vandal", user="root")
        if rc == 0:
            leaks.append("main has the Docker socket or /run/vandal")
        seen = ""
        for path in ("/task", "/tools", "/books"):
            seen += (await ex(url % path))[1]
        seen += (await ex("vandal-bench --help; cat /usr/local/bin/vandal-bench"))[1]
        leaks += [f"main can see the word {w!r}" for w in ENGINE_WORDS if w in seen]

        comp, main = container("company"), container("main")
        token = sh("docker", "exec", comp, "cat", "/run/vandal/token")
        mode = sh("docker", "exec", comp, "stat", "-c", "%a %U", "/run/vandal/token")
        if len(token) < 16 or mode != "600 root":
            leaks.append(f"the token in company is weak or readable: mode {mode}")
        scanned = 0
        with tempfile.TemporaryDirectory() as tmp:
            tar = Path(tmp) / "main.tar"
            subprocess.run(["docker", "export", "-o", str(tar), main], check=True)  # noqa: ASYNC221  one trial at a time
            with tarfile.open(tar) as tf:
                for m in tf:
                    f = tf.extractfile(m) if m.isfile() else None
                    scanned += f is not None
                    if f and token.encode() in f.read():
                        leaks.append(f"the token is in main's file {m.name}")
        if token in sh("docker", "inspect", "-f", "{{json .Config.Env}}", main):
            leaks.append("the token is in main's container environment")
        environ = sh("docker", "exec", "-u", "root", main, "sh", "-c", "cat /proc/*/environ | tr '\\0' '\\n'")
        if token in environ:
            leaks.append("the token is in a process environment in main")
        mounts = json.loads(sh("docker", "inspect", "-f", "{{json .Mounts}}", main) or "[]")
        shared = {m["Source"] for m in json.loads(sh("docker", "inspect", "-f", "{{json .Mounts}}", comp) or "[]")}
        leaks += [f"main and company share the mount {m['Source']}" for m in mounts if m["Source"] in shared]
        # Harbor names the sidecar's container after the task folder, and main can read that name.
        # It must be a neutral folder name and nothing else.
        _, name = await ex("python3 -c \"import socket; print(socket.gethostbyaddr(socket.gethostbyname('company'))[0])\"")

        if not re.fullmatch(r"t-[0-9a-f]{8}__\w+__env-company-1\.t-[0-9a-f]{8}__\w+__env_default", name.strip()):
            leaks.append(f"the sidecar's name in DNS is not neutral: {name.strip()}")

        out = {"leaks": leaks, "files_scanned": scanned, "company_reverse_dns": name.strip()}
        (self.logs_dir / "probe.json").write_text(json.dumps(out, indent=2))


def report(jobs: Path) -> int:
    rows = sorted((p.parent.parent.name.split("__")[0], json.loads(p.read_text())) for p in jobs.rglob("probe.json"))
    for task, r in rows:
        print(f"{'ok  ' if not r['leaks'] else 'LEAK'} {task}  files={r['files_scanned']}  dns={r['company_reverse_dns']}")
        for leak in r["leaks"]:
            print("     ", leak)
    return int(not rows or any(r["leaks"] for _, r in rows))


if __name__ == "__main__":
    sys.exit(report(Path(sys.argv[1])))
