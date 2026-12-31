"""Say what a shell-arm run used its shell for: did the agent write and run a search?

    python scripts/shell_use.py <trial folder with transcript.jsonl[.gz]> [...]

It reads the `bash` commands the agent actually ran, pulls out the Python in them (a heredoc
written to a .py file or fed to `python`, or `python -c '...'`), parses it, and labels the run:

    search       Python that was run both walks a space of candidates (itertools.product and its
                 relatives, loops nested two deep, or a function that calls itself) and picks
                 the best of them (min, max, sorted, or a comparison that keeps the better
                 one); or Python that imports a solver library
    python       Python was run, but no code that does both
    no python    no Python was run

Code is judged by its syntax tree. A piece that does not parse (cut-off output, shell escapes)
falls back to the same tests on its text. The label says what was written and run, not whether
the search was right.
"""

import ast
import gzip
import json
import re
import sys
from pathlib import Path

LABELS = ("search", "python", "no python")
SOLVERS = {"scipy", "pulp", "ortools", "cvxpy", "mip", "pyomo", "gurobipy", "z3"}
PRODUCTS = {"product", "permutations", "combinations", "combinations_with_replacement"}
HEREDOC = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n(.*?)\n\1\b", re.DOTALL)
DASH_C = re.compile(r"python3?\s+(?:-\w+\s+)*-c\s+(?:'((?:[^']|'\\'')*)'|\"((?:[^\"\\]|\\.)*)\")", re.DOTALL)
RUNS_PYTHON = re.compile(r"(?:^|[\s;&|(])python3?(?:\s|$)")


def commands(trial: Path) -> list[str]:
    plain, packed = trial / "transcript.jsonl", trial / "transcript.jsonl.gz"
    text = plain.read_text() if plain.exists() else gzip.decompress(packed.read_bytes()).decode()
    out = []
    for line in text.splitlines():
        row = json.loads(line)
        if row.get("tool") == "bash":
            out.append(str(row["args"].get("command", "")))
    return out


def python_in(command: str) -> list[str]:
    """The Python source a command carries: heredoc bodies and -c strings."""
    found = []
    for match in HEREDOC.finditer(command):
        # the whole line the heredoc opens on: `cat > plan.py <<EOF` and `cat <<EOF > plan.py` both count
        opener = command[command.rfind("\n", 0, match.start()) + 1 : command.find("\n", match.start())]
        if "python" in opener or ".py" in opener:
            found.append(match.group(2))
    for single, double in DASH_C.findall(command):
        found.append(single or double.replace('\\"', '"'))
    return found


def _depth(node: ast.AST, inside: int = 0) -> int:
    loops = (ast.For, ast.While, ast.comprehension)
    here = inside + isinstance(node, loops)
    return max([here, *(_depth(child, here) for child in ast.iter_child_nodes(node))])


def features(code: str) -> tuple[bool, bool]:
    """(walks candidates, picks the best)"""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        walks = bool(re.search(r"itertools|\bproduct\(|permutations\(|combinations\(|" + "|".join(SOLVERS), code)) or len(re.findall(r"^\s+for .* in ", code, re.MULTILINE)) >= 2
        picks = bool(re.search(r"\b(min|max|sorted)\(|<\s*best|best\w*\s*=", code))
        return walks, picks
    walks = picks = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import | ast.ImportFrom):
            names = {a.name.split(".")[0] for a in node.names} | {(getattr(node, "module", None) or "").split(".")[0]}
            if names & SOLVERS:  # a solver both walks the candidates and picks the best
                walks = picks = True
        if isinstance(node, ast.Call):
            name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            walks |= name in PRODUCTS
            picks |= name in ("min", "max", "sorted", "sort", "nsmallest", "heappop")
        if isinstance(node, ast.FunctionDef):
            calls = {getattr(c.func, "id", None) for c in ast.walk(node) if isinstance(c, ast.Call)}
            walks |= node.name in calls
        if isinstance(node, ast.If) and any(isinstance(n, ast.Compare) for n in ast.walk(node.test)):
            # `if cost < best: best = cost`: a comparison whose branch stores one of its sides
            sides = {n.id for n in ast.walk(node.test) if isinstance(n, ast.Name)}
            stored = {n.id for s in node.body if isinstance(s, ast.Assign) for t in s.targets for n in ast.walk(t) if isinstance(n, ast.Name)}  # `best[key] = cost` stores into `best`
            picks |= bool(sides & stored)
    walks |= _depth(tree) >= 2
    return walks, picks


def classify(cmds: list[str]) -> dict:
    ran = any(RUNS_PYTHON.search(c) for c in cmds)
    pieces = [code for c in cmds for code in python_in(c)]
    found = [features(code) for code in pieces]
    search = ran and any(walks and picks for walks, picks in found)
    label = "search" if search else "python" if ran else "no python"
    return {"label": label, "bash_commands": len(cmds), "python_pieces": len(pieces), "python_lines": sum(p.count("\n") + 1 for p in pieces)}


def main() -> None:
    for trial in map(Path, sys.argv[1:]):
        print(trial.name, classify(commands(trial)))


if __name__ == "__main__":
    main()
