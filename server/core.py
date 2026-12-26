"""Single-user storage. Source PDFs are always read-only."""

import json
import os
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import demo

ROOT = Path(__file__).resolve().parents[1]
DEMO = demo.DEMO
DATA = Path(
    os.getenv("TOEIC_HOME") or ROOT / (".demo-local" if DEMO else ".local")
).resolve()

# Demo and personal catalogs use the same numeric IDs for different sentences.
# Never attach a pre-existing personal database to an example catalog or vice versa.
_demo_marker = DATA / ".demo-catalog"
if DEMO:
    if DATA == (ROOT / ".local").resolve() or (
        (DATA / "speakday.sqlite3").exists() and not _demo_marker.is_file()
    ):
        raise RuntimeError("예제 모드에서는 개인 학습 폴더를 사용할 수 없습니다.")
elif _demo_marker.exists() or DATA == (ROOT / ".demo-local").resolve():
    raise RuntimeError("개인 교재와 예제 학습 폴더를 구분해 주세요.")
DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
if DEMO and not _demo_marker.is_file():
    _demo_marker.touch(mode=0o600)
(DATA / "audio").mkdir(exist_ok=True)
items = (
    demo.example_items()
    if DEMO
    else json.loads((ROOT / "data/items.json").read_text(encoding="utf-8"))
)
assert [x["id"] for x in items] == list(range(1, 396))
assert list(Counter(x["book"] for x in items).values()) == [70, 78, 85, 71, 91]
assert len({(x["book"], x["page"], x["row"]) for x in items}) == 395
BOOK = {x["id"]: x for x in items}


def today():
    return datetime.now(ZoneInfo("Asia/Seoul")).date()


def js(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


@contextmanager
def db():
    con = sqlite3.connect(DATA / "speakday.sqlite3", timeout=15)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA foreign_keys=ON")
        with con:
            yield con
    finally:
        con.close()


def initialize():
    with db() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript("""
        CREATE TABLE IF NOT EXISTS profile (
          id INTEGER PRIMARY KEY CHECK(id=1), baseline INTEGER NOT NULL,
          set_start INTEGER NOT NULL, target TEXT NOT NULL, seed TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS study (
          seq INTEGER PRIMARY KEY, cycle INTEGER NOT NULL, round_no INTEGER NOT NULL,
          start_at INTEGER NOT NULL, created TEXT NOT NULL, completed TEXT,
          entries TEXT NOT NULL, results TEXT, engine TEXT, revision INTEGER NOT NULL DEFAULT 0
        );
        CREATE UNIQUE INDEX IF NOT EXISTS only_active ON study((1)) WHERE completed IS NULL;
        CREATE TABLE IF NOT EXISTS training (
          id INTEGER PRIMARY KEY, seq INTEGER NOT NULL, number INTEGER NOT NULL,
          version INTEGER NOT NULL, stage TEXT NOT NULL, item INTEGER NOT NULL,
          day TEXT NOT NULL, record TEXT NOT NULL,
          UNIQUE(seq, number, version, stage)
        );
        CREATE TABLE IF NOT EXISTS daily_practice (
          day TEXT PRIMARY KEY, session TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS chats(
          id INTEGER PRIMARY KEY, day TEXT, question TEXT, instruction TEXT, item INTEGER, answer TEXT, result TEXT, engine TEXT
        );
        CREATE TABLE IF NOT EXISTS chat_recordings(
          chat_id INTEGER PRIMARY KEY REFERENCES chats(id) ON DELETE CASCADE,
          audio TEXT NOT NULL, speech INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS marks(
          item INTEGER PRIMARY KEY, day TEXT
        );
        CREATE TABLE IF NOT EXISTS handwriting(
          id INTEGER PRIMARY KEY, day TEXT, recorded TEXT, answers TEXT, grades TEXT, engine TEXT
        );
        CREATE TABLE IF NOT EXISTS repeats(
          id INTEGER PRIMARY KEY, seq INTEGER, number INTEGER, answer TEXT, audio TEXT, day TEXT
        );
        """)
