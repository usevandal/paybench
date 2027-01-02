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


def test_no_transcript_is_tracked_in_git():
    import subprocess

    tracked = subprocess.run(["git", "ls-files", "results"], cwd=ROOT, capture_output=True, text=True, check=False)
    if tracked.returncode:  # not a git checkout
        return
    assert not [f for f in tracked.stdout.splitlines() if "transcript" in Path(f).name and f != "results/transcripts.json"]


def test_transcripts_pack_and_fetch_round_trip(tmp_path):
    t = load("transcripts")
    results = tmp_path / "results"
    for trial, text in (("t-1__a", b"one"), ("t-2__b", b"two")):
        (results / "dev/m/run" / trial).mkdir(parents=True)
        (results / "dev/m/run" / trial / t.NAME).write_bytes(gzip.compress(text, mtime=0))
    (results / "transcripts.json").write_text(json.dumps({"release": "transcripts", "base": "", "runs": {}}))
    assert t.pack(tmp_path / "out", results) == ["dev/m/run"]
    assert t.pack(tmp_path / "out", results) == []  # the same files make the same archive
    entry = json.loads((results / "transcripts.json").read_text())["runs"]["dev/m/run"]
    assert entry["transcripts"] == 2 and entry["asset"] == "dev__m__run.tar"
    kept = {p.parent.name: p.read_bytes() for p in results.rglob(t.NAME)}
    for p in list(results.rglob(t.NAME)):
        p.unlink()
    base = (tmp_path / "out").as_uri()
    assert t.fetch(results=results, base=base) == 1
    assert {p.parent.name: p.read_bytes() for p in results.rglob(t.NAME)} == kept
    assert t.fetch(results=results, base=base) == 0  # nothing to do the second time


def test_fetch_refuses_an_archive_that_does_not_match_the_manifest(tmp_path):
    import pytest

    t = load("transcripts")
    results = tmp_path / "results"
    (results / "dev/m/run/t-1__a").mkdir(parents=True)
    (results / "dev/m/run/t-1__a" / t.NAME).write_bytes(gzip.compress(b"one", mtime=0))
    (results / "transcripts.json").write_text(json.dumps({"release": "transcripts", "base": "", "runs": {}}))
    t.pack(tmp_path / "out", results)
    (results / "dev/m/run/t-1__a" / t.NAME).unlink()
    (tmp_path / "out" / "dev__m__run.tar").write_bytes(b"something else")
    with pytest.raises(SystemExit, match="does not match"):
        t.fetch(results=results, base=(tmp_path / "out").as_uri())


def test_every_shell_trial_the_tables_label_is_in_the_kept_file_and_every_transcript_is_in_the_manifest():
    import csv

    t = load("transcripts")
    kept = {row["trial"] for row in csv.DictReader((ROOT / "results" / "shell_use.csv").open())}
    shell = {f"{row['run']}/{row['trial']}" for row in csv.DictReader((ROOT / "results" / "trials.csv").open()) if row["arm"] == "shell"}
    assert kept and kept <= shell
    listed = t.manifest()["runs"]
    known = {r["path"] for r in json.loads((ROOT / "results" / "runs.json").read_text())["runs"]}
    assert set(listed) <= known
    for run in {p.parent.parent.relative_to(ROOT / "results").as_posix() for p in (ROOT / "results").rglob(t.NAME)} & known:
        assert listed[run]["transcripts"] == len(t.local(run)), run  # run `transcripts.py pack` and upload


def test_trap_groups_are_frozen_and_the_rule_only_proposes():
    tables = load("make_tables")
    frozen = json.loads((ROOT / "results" / "trap_groups.json").read_text())
    passed = {"track": "trap", "excluded": "", "passed": 1}
    trials = [{**passed, "family": f} for f in (*frozen["harder"], *frozen["baseline"])]
    mover = frozen["baseline"][0]
    harder, baseline, text = tables.trap_groups([*trials, {**passed, "family": mover, "passed": 0}])
    assert list(harder) == frozen["harder"] and mover in baseline  # the tables keep the frozen groups
    assert f"`{mover}` to harder" in text and "keep the frozen groups" in text


def test_a_plan_is_valid_unless_something_other_than_cost_is_wrong():
    tables = load("make_tables")
    for run in json.loads((ROOT / "results" / "runs.json").read_text())["runs"]:
        for t in tables.load(run):
            if t["track"] != "plan" or t["excluded"]:
                continue
            kinds = {f.split(":")[0] for f in t["failures"].split(";") if f}
            assert t["valid"] == int(kinds <= {"not_cheapest"})
            assert t["passed"] <= t["valid"]
            if t["label"]:
                assert t["label"] == "reported_done_unscheduled" and not t["timed_out"] and not t["valid"]


def test_tools_only_arm_cuts_the_shell_paragraph_from_every_task_but_the_ledger_ones():
    import re
    import types

    import pytest

    for name in ("anthropic", "harbor", "harbor.agents", "harbor.agents.base"):
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules["harbor.agents.base"].BaseAgent = getattr(sys.modules["harbor.agents.base"], "BaseAgent", object)
    agent = load("paybench_agent")
    from vandal.bench import env_session

    assert env_session.HOW.startswith(agent.SHELL_PARAGRAPH.strip())
    seen = {"ledger": 0, "other": 0}
    for toml in sorted((ROOT / "tasks").glob("t-*/task.toml")):
        track = re.search(r'^track = "([^"]+)"', toml.read_text(), re.MULTILINE)[1]
        instruction = (toml.parent / "instruction.md").read_text()
        if track == "ledger":
            seen["ledger"] += 1
            with pytest.raises(ValueError, match="shell arm only"):
                agent.tools_only_job(instruction)
            continue
        seen["other"] += 1
        job = agent.tools_only_job(instruction)
        assert job and "vandal-bench" not in job and instruction.startswith(job)
        assert instruction.count(agent.SHELL_PARAGRAPH) == 1
    assert seen["ledger"] == 6 and seen["other"] > 100
    with pytest.raises(ValueError):
        agent.tools_only_job("Pay the invoices.\n\nUse the `vandal-bench` tool.")


def test_no_task_says_its_network_is_public():
    for toml in (ROOT / "tasks").glob("t-*/task.toml"):
        assert "network_mode" not in toml.read_text().split("[environment]")[1], toml
        assert "internal: true" in (toml.parent / "environment" / "docker-compose.yaml").read_text()


def test_superseded_tasks_were_run_again_under_the_budget_and_feed_no_table():
    import csv

    runs = json.loads((ROOT / "results" / "runs.json").read_text())["runs"]
    rows = list(csv.DictReader((ROOT / "results" / "trials.csv").open()))
    budget = {r["path"] for r in runs if r.get("limit") == "budget"}
    seen = 0
    for run in runs:
        for task, why in (run.get("superseded_tasks") or {}).items():
            old = [r for r in rows if r["run"] == run["path"] and r["task"] == task]
            again = [r for r in rows if r["run"] in budget and r["task"] == task and r["model"] == run["model"]]
            assert old and why and all(r["superseded"] == why for r in old), task
            assert len(again) >= len(old), "a superseded task needs as many attempts under the budget"
            seen += len(old)
    assert seen == sum(bool(r["superseded"]) for r in rows) > 0
    assert all(r["limit"] in ("", "budget") for r in rows)
