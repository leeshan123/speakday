"""Exercise the public catalog without opening personal files or the local store."""

import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from server.demo import example_items, example_prompts


def test_examples_have_unique_questions_and_matching_practice():
    items = example_items()
    prompts = example_prompts()
    assert [x["id"] for x in items] == list(range(1, 396))
    assert list(Counter(x["book"] for x in items).values()) == [70, 78, 85, 71, 91]
    assert len({x["ko"] for x in items}) == len({x["en"] for x in items}) == 395
    assert len({s for pair in prompts.values() for s in pair}) == 790
    for item in items:
        assert item["phrase"] in item["en"]
        guided, independent = prompts[str(item["id"])]
        assert item["ko"] not in (guided, independent)


@pytest.fixture
def clone(tmp_path):
    source = Path(__file__).resolve().parents[1] / "server"
    package = tmp_path / "server"
    package.mkdir()
    for filename in ("__init__.py", "core.py", "demo.py", "transfer.py"):
        shutil.copyfile(source / filename, package / filename)

    def run(code, home=None):
        env = os.environ.copy()
        env.pop("TOEIC_HOME", None)
        env.pop("PYTHONPATH", None)
        if home is not None:
            env["TOEIC_HOME"] = str(home)
        return subprocess.run(
            [sys.executable, "-B", "-c", code],
            cwd=tmp_path,
            check=False,
            env=env,
            capture_output=True,
            text=True,
        )

    return run


def test_clone_uses_its_own_database_and_stable_catalog(tmp_path, clone):
    store = tmp_path / ".local"
    store.mkdir()
    sentinel = store / "speakday.sqlite3"
    sentinel.write_bytes(b"untouched")
    command = """
from server import core, transfer
assert core.DEMO and core.DATA == core.ROOT / ".demo-local"
core.initialize()
print(core.BOOK[1]["en"], transfer.prompt(1, 4), transfer.prompt(395, 5))
"""
    first, second = clone(command), clone(command)
    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert first.stdout == second.stdout
    assert (tmp_path / ".demo-local" / "speakday.sqlite3").is_file()
    assert sentinel.read_bytes() == b"untouched"


def test_demo_rejects_unknown_store_and_reverse_switch(tmp_path, clone):
    custom = tmp_path / "custom"
    command = "from server import core; core.initialize()"
    assert clone(command, custom).returncode == 0
    assert (custom / "speakday.sqlite3").is_file()
    unknown = tmp_path / "other"
    unknown.mkdir()
    (unknown / "speakday.sqlite3").touch()
    assert "예제 모드" in clone(command, unknown).stderr
    catalog = tmp_path / "data"
    catalog.mkdir()
    (catalog / "items.json").write_text(json.dumps(example_items()))
    assert "개인 교재" in clone(command, custom).stderr
    assert clone(command).returncode == 0
    assert (tmp_path / ".local" / "speakday.sqlite3").is_file()
