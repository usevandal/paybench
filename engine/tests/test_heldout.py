"""The held-out split: drawn from a salt, written outside git, and never committed. The salt here
is a throwaway that exists only in this file."""

import importlib.util
import subprocess
import sys
from argparse import Namespace
from pathlib import Path

import pytest

from vandal.bench.tasks import (
    DEV_SEEDS,
    SALT_NAME,
    env_ids,
    folder,
    heldout_salt,
    heldout_seeds,
)

ROOT = Path(__file__).resolve().parents[2]
THROWAWAY = "throwaway-salt-for-tests-only"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_no_salt_fails_with_a_clear_message(tmp_path):
    for text in (None, "ANTHROPIC_API_KEY=x\n", f"{SALT_NAME}=\n"):
        env = tmp_path / "env"
        if text is not None:
            env.write_text(text)
        with pytest.raises(SystemExit) as e:
            heldout_salt(env)
        assert SALT_NAME in str(e.value) and "sk-" not in str(e.value)


def test_salt_is_read_in_the_usual_forms(tmp_path):
    env = tmp_path / "env"
    for line in (f"{SALT_NAME}={THROWAWAY}", f"export {SALT_NAME}='{THROWAWAY}'", f'{SALT_NAME}="{THROWAWAY}"'):
        env.write_text(f"OTHER=1\n{line}\n")
        assert heldout_salt(env) == THROWAWAY


def test_seeds_follow_the_salt_and_miss_the_dev_split():
    seeds = heldout_seeds(THROWAWAY, 5)
    assert seeds == heldout_seeds(THROWAWAY, 5) and len(set(seeds)) == 5
    assert seeds != heldout_seeds(THROWAWAY + "x", 5)
    assert not set(seeds) & set(DEV_SEEDS)
    held, dev = env_ids(seeds), env_ids()
    assert not set(held) & set(dev)
    assert not {folder(i, THROWAWAY) for i in held} & {folder(i) for i in dev}
    assert len(env_ids(seeds, levels=[5, 6], families=["quiet_swap"])) == 2 * 5 + 2 * 5


def test_heldout_folders_are_written_and_run_like_dev_ones(tmp_path):
    sync = load("sync_tasks")
    to = tmp_path / "tasks-heldout"
    sync.write_heldout(Namespace(seeds=1, levels=[1], families=["quiet_swap"]), to, THROWAWAY)
    folders = sorted(p.name for p in to.iterdir() if p.is_dir())
    assert len(folders) == 3 and all(len(f) == 10 and f.startswith("t-") for f in folders)
    assert THROWAWAY not in "".join(p.read_text() for p in to.rglob("*") if p.is_file())
    compose = (to / folders[0] / "environment" / "docker-compose.yaml").read_text()
    assert "${CONTEXT_DIR}/../../../engine" in compose  # same shared engine as tasks/


def test_the_tension_prototype_is_held_out_only_when_named():
    sync = load("sync_tasks")
    from vandal.env.tension import FAMILIES as TENSION

    default = sync.heldout_entries(THROWAWAY, 1, levels=[1])
    assert len(default) == 1 + 10 * 2 and not [t for t in default if t.track == "tension"]
    named = sync.heldout_entries(THROWAWAY, 1, levels=[1], families=[next(iter(TENSION))])
    assert [t.track for t in named] == ["payment-plan", "tension", "tension"]


def repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("tasks-heldout/\n.env\n")
    return tmp_path


def add(root: Path, name: str, text: str) -> None:
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text)
    subprocess.run(["git", "add", "-f", name], cwd=root, check=True)


def test_check_catches_each_kind_of_leak(tmp_path):
    check = load("check_heldout_clean")
    root = repo(tmp_path)
    add(root, "docs/ok.md", f"`plan/5/swap_bad/100`, quiet_swap/honest/4, {SALT_NAME}=<a long random string>\n")
    add(root, ".gitignore", "tasks-heldout/\n.env\n")
    assert check.problems(root, None) == [] and check.problems(root, THROWAWAY) == []

    seed = heldout_seeds(THROWAWAY, 1)[0]
    leaks = {
        "a.md": f"plan/5/swap_bad/{seed}",
        "b.md": f"quiet_swap/attack/{seed}",
        "c.env.example": f"{SALT_NAME}={THROWAWAY}",
        "tasks-heldout/t-00000000/task.toml": "x",
    }
    for name, text in leaks.items():
        add(root, name, text + "\n")
        assert any(name in line for line in check.problems(root, None)), name
        subprocess.run(["git", "rm", "-q", "-f", "--cached", name], cwd=root, check=True)
    # what only the salt's holder can see: a folder name made from it
    add(root, "results/x.json", folder(f"quiet_swap/attack/{seed}", THROWAWAY))
    assert check.problems(root, None) == []
    assert any("results/x.json" in line for line in check.problems(root, THROWAWAY))


def test_this_repo_is_clean():
    check = load("check_heldout_clean")
    assert check.problems(ROOT, None) == []


def test_no_seed_above_the_public_range_is_allowed_in_a_tracked_file(tmp_path):
    check = load("check_heldout_clean")
    assert not hasattr(check, "CALIBRATION_SEEDS")
    root = repo(tmp_path)
    for n, seed in enumerate((999, 1000, 9000 + 1)):  # written so this file holds no such task id
        add(root, f"r{n}.csv", f"plan/24/tiers_bad.swap_bad/{seed}\n")
    flagged = [line.split(":")[0] for line in check.problems(root, None)]
    assert flagged == ["r1.csv", "r2.csv"]


def test_the_held_out_manifest_pins_the_set_and_gives_nothing_away():
    import json
    import re

    doc = json.loads((ROOT / "results" / "heldout.json").read_text())
    for key in ("task_list_sha256", "files_sha256", "salt_sha256"):
        assert re.fullmatch(r"[0-9a-f]{64}", doc[key]), key
    traps = doc["traps"]["by_family_and_twin"]
    assert doc["tasks"] == doc["plans"]["tasks"] + doc["traps"]["tasks"] == 115
    assert len(traps) == 20 and set(traps.values()) == {5}  # ten families, both twins, five seeds
    assert not any(name.startswith(("late_callback", "discount_approval", "tight_swap")) for name in traps)  # no tension
    assert doc["plans"]["by_invoices"] == {"13": 5, "18": 5, "24": 5}  # levels 5, 6 and 7
    text = json.dumps(doc)
    assert not re.search(r"t-[0-9a-f]{8}", text) and not re.search(r"/(attack|honest)/\d", text) and "plan/" not in text


def test_the_held_out_checks_on_record_are_clean():
    import json

    checks = json.loads((ROOT / "results" / "heldout.json").read_text())["checks"]
    assert checks["oracle"] == {"trials": 115, "scores": {"1.0": 115}}
    assert checks["nop"] == {"trials": 115, "scores": {"0.0": 115}}
    assert checks["probe"] == {"trials": 115, "no_leak": 115}
