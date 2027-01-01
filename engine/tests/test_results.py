"""The results pipeline: every table in the docs comes from the raw files, the copies in
`results/` carry no secrets, and the shell-use labels mean what they say."""

import gzip
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_tables_in_the_docs_match_the_raw_results():
    assert load("make_tables").stale() == []


def test_every_run_folder_is_listed_and_every_listed_run_exists():
    runs = json.loads((ROOT / "results" / "runs.json").read_text())["runs"]
    listed = {r["path"] for r in runs}
    for r in runs:
        if r.get("removed"):  # raw files gone on purpose; the entry must still account for them
            assert not (ROOT / "results" / r["path"]).exists() and r["trials"] and r["cost_usd"], r["path"]
            continue
        assert (ROOT / "results" / r["path"]).is_dir(), r["path"]
        assert r["model"] and r["date"] and r["command"], r["path"]
    on_disk = {str(p.parent.parent.relative_to(ROOT / "results")) for p in (ROOT / "results").rglob("result.json")}
    stray = {d for d in on_disk if not any(d == path or d.startswith(path + "/") for path in listed)}
    assert not stray


def test_collector_scrubs_keys_and_home_paths(tmp_path):
    collect = load("collect_results")
    key = "sk-ant-" + "a1B2" * 10
    trial = tmp_path / "jobs" / "t-00000000__abc"
    (trial / "artifacts" / "out").mkdir(parents=True)
    (trial / "agent").mkdir()
    result = {"trial_name": "t-00000000__abc", "agent_result": {"cost_usd": 0.1, "note": key}, "config": {"secret": key}}
    (trial / "result.json").write_text(json.dumps(result))
    (trial / "artifacts" / "out" / "grade.json").write_text('{"score": 1.0}')
    (trial / "artifacts" / "out" / "calls.json").write_text(json.dumps([{"args": f"Bearer {'x' * 30} /Users/someone/x {key}"}]))
    (trial / "agent" / "transcript.jsonl").write_text(json.dumps({"tool": "bash", "args": {"command": f"echo {key}"}}) + "\n")
    assert collect.copy(tmp_path / "jobs", tmp_path / "out", transcripts=True) == 1
    files = [p for p in (tmp_path / "out").rglob("*") if p.is_file()]
    assert len(files) == 4
    text = "".join(gzip.decompress(p.read_bytes()).decode() if p.suffix == ".gz" else p.read_text() for p in files)
    assert key not in text and "someone" not in text and "x" * 30 not in text and "[removed]" in text


def test_nothing_in_results_looks_like_a_key_or_a_home_path():
    collect = load("collect_results")
    for p in (ROOT / "results").rglob("*"):
        if p.is_file():
            text = gzip.decompress(p.read_bytes()).decode() if p.suffix == ".gz" else p.read_text()
            assert not collect.SECRET.search(text) and not collect.HOME.search(text), p


SEARCH = """cd /tmp; cat > plan.py <<'PY'
from itertools import product
best = None
for choice in product(*options):
    c = cost(choice)
    if best is None or c < best:
        best = c
print(best)
PY
python3 plan.py"""


def test_shell_use_labels():
    use = load("shell_use")
    assert use.classify([SEARCH])["label"] == "search"
    assert use.classify(["python3 -c 'print(sum([1,2,3]))'"])["label"] == "python"
    assert use.classify(["vandal-bench call list_invoices", "ls /tmp"])["label"] == "no python"
    # written but never run is not a search
    assert use.classify([SEARCH.rsplit("\n", 1)[0]])["label"] == "no python"
    nested = "python3 - <<'PY'\nout=[]\nfor a in A:\n    for b in B:\n        out.append((cost(a,b),a,b))\nprint(min(out))\nPY"
    assert use.classify([nested])["label"] == "search"
    recursive = "python3 - <<'PY'\ndef go(i, plan):\n    if i == n:\n        return cost(plan)\n    return min(go(i + 1, plan + [d]) for d in days)\nprint(go(0, []))\nPY"
    assert use.classify([recursive])["label"] == "search"
    arithmetic = "python3 - <<'PY'\nfor inv in invoices:\n    print(inv, amount[inv] - credit[inv])\nPY"
    assert use.classify([arithmetic])["label"] == "python"
    # the file name may come after the heredoc opener
    after = "cat << 'EOF' > /tmp/plan.py\nimport itertools\nprint(min(cost(p) for p in itertools.product(days, repeat=3)))\nEOF\npython3 /tmp/plan.py"
    assert use.classify([after])["label"] == "search"
    # a solver library walks and picks by itself
    solver = "cat > plan.py <<'EOF'\nimport pulp\nprob = pulp.LpProblem('plan', pulp.LpMinimize)\nprob.solve()\nEOF\npython3 plan.py"
    assert use.classify([solver])["label"] == "search"
    # keeping the best per state in a table
    table = "python3 - <<'PY'\nbest = {0: 0}\nfor d in days:\n    for s, c in list(best.items()):\n        if s | d not in best or c + 1 < best[s | d]:\n            best[s | d] = c + 1\nPY"
    assert use.classify([table])["label"] == "search"


def test_pass_k_counts_a_task_only_when_all_k_attempts_are_right():
    tables = load("make_tables")
    tasks = [[1, 1, 1, 1, 1], [1, 1, 1, 1, 0], [0, 0, 0, 0, 0], [1, 0]]
    assert tables.pass_k(tasks, 1) == "0.57"  # (1 + 0.8 + 0 + 0.5) / 4
    assert tables.pass_k(tasks, 2) == "0.40"  # (1 + 6/10 + 0 + 0) / 4
    assert tables.pass_k(tasks, 5) == "0.33"  # only the three tasks with five attempts count
    assert tables.pass_k([[1, 0]], 3) == "n/a"
    trial = {"task": "a/attack/0", "passed": 1, "excluded": "", "lost_usd": 2.5, "unpaid_usd": ""}
    broken = {**trial, "passed": "", "excluded": "APIError", "lost_usd": ""}
    assert tables.passk_row(["m"], [trial, trial, broken]) == ["m", 1, "2", "1.00", "1.00", "n/a", "n/a", "n/a", "$5.00", "$0.00"]
