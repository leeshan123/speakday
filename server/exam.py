"""Personal mock tests. Completion and grading are independent transactions."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Literal
from urllib.parse import parse_qs, urlparse
from xml.etree import ElementTree as ET

import httpx
from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, FiniteFloat

from . import plan_grade, recognition, tutor, voice
from .core import BOOK, DATA, DEMO, ROOT, db, js, today

_seed_path = ROOT / "data/exams.json"
if DEMO or not _seed_path.is_file():
    _seed_path = ROOT / "data/demo-exams.json"
SEED = json.loads(_seed_path.read_text(encoding="utf-8"))
TESTS = {v["id"]: v for v in SEED["exams"]}
DURATIONS = [45, 45, 30, 30, 15, 15, 30, 15, 15, 30, 60]
VIDEO = re.compile(r"[a-zA-Z0-9_-]{11}")


def initialize():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS exam_video(
          id TEXT PRIMARY KEY, title TEXT, channel TEXT, published TEXT, added TEXT
        );
        CREATE TABLE IF NOT EXISTS exam_mapping(
          video TEXT PRIMARY KEY REFERENCES exam_video, checked TEXT, starts TEXT, topics TEXT
        );
        CREATE TABLE IF NOT EXISTS exam_attempt(
          id INTEGER PRIMARY KEY, video TEXT REFERENCES exam_video, started TEXT,
          completed TEXT, revision INTEGER DEFAULT 0, results TEXT, engine TEXT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS single_open_exam
          ON exam_attempt(video) WHERE completed IS NULL;
        CREATE TABLE IF NOT EXISTS exam_answer(
          attempt INTEGER REFERENCES exam_attempt, number INTEGER,
          status TEXT, audio TEXT, redo INTEGER DEFAULT 0, answer TEXT DEFAULT '',
          missing INTEGER DEFAULT 0, context TEXT DEFAULT '', passage TEXT DEFAULT '',
          speech INTEGER NOT NULL DEFAULT 0,
          PRIMARY KEY(attempt,number)
        );
        """)
        # Concurrent first requests after an update must not both add the column.
        # Older answers may be hand-edited, so leave their existing grades intact.
        con.execute("BEGIN IMMEDIATE")
        columns = {r["name"] for r in con.execute("PRAGMA table_info(exam_answer)")}
        if "speech" not in columns:
            con.execute(
                "ALTER TABLE exam_answer ADD COLUMN speech INTEGER NOT NULL DEFAULT 0"
            )
        for seed in TESTS.values():
            add_video(con, seed)


router = APIRouter(prefix="/api/exam", dependencies=[Depends(initialize)])


def add_video(con, meta):
    return con.execute(
        "INSERT OR IGNORE INTO exam_video VALUES(?,?,?,?,?)",
        (
            meta["id"],
            meta["title"],
            meta["channel"],
            meta["published"],
            today().isoformat(),
        ),
    ).rowcount


def video_id(link):
    parsed = urlparse(link if "://" in link else "https://" + link)
    if parsed.scheme not in ("http", "https"):
        raise ValueError
    parts = parsed.path.strip("/").split("/")
    key = ""
    if parsed.hostname in ("youtu.be", "www.youtu.be") and len(parts) == 1:
        key = parts[0]
    if parsed.hostname in (
        "youtube.com",
        "www.youtube.com",
        "music.youtube.com",
        "m.youtube.com",
        "www.youtube-nocookie.com",
    ):
        if parts == ["watch"]:
            key = parse_qs(parsed.query).get("v", [""])[0]
        if len(parts) == 2 and parts[0] in ("embed", "shorts", "live"):
            key = parts[1]
    if not VIDEO.fullmatch(key):
        raise ValueError
    return key


def video(con, key):
    meta = con.execute("SELECT * FROM exam_video WHERE id=?", (key,)).fetchone()
    if not meta:
        raise HTTPException(404, "모의고사를 찾지 못했어요.")
    test = TESTS.get(key, {})
    custom = con.execute("SELECT * FROM exam_mapping WHERE video=?", (key,)).fetchone()
    if custom:
        test = {
            "verified": custom["checked"],
            "starts": json.loads(custom["starts"]),
            "topics": json.loads(custom["topics"]),
        }
    return dict(
        **meta,
        verified=test.get("verified"),
        local=key == "local-01",
        video_id=key.split(":")[0],
        custom=bool(custom),
        starts=test.get("starts"),
        topics=test.get("topics", []),
        variants=test.get("variants", {}),
        schedule=test.get("schedule"),
        lesson=test.get("lesson"),
        durations=DURATIONS,
    )


def feed(channel_id):
    """Fetch only a fixed public YouTube feed. Never request user-provided URLs."""
    res = httpx.get(
        "https://www.youtube.com/feeds/videos.xml",
        params={"channel_id": channel_id},
        timeout=6.0,
    )
    res.raise_for_status()
    data = res.content
    if len(data) > 2_000_000 or b"<!DOCTYPE" in data.upper():
        raise ValueError
    entries = []
    for entry in ET.fromstring(data).findall("{*}entry"):
        key, title, pub = (
            entry.findtext("{*}" + k, "") for k in ("videoId", "title", "published")
        )
        if not VIDEO.fullmatch(key) or not re.search(
            r"모의\s*고사|Q1\s*[~-]\s*Q11|mock test", title, re.I
        ):
            continue
        try:
            day = date.fromisoformat(pub[:10])
        except ValueError:
            continue
        entries.append(
            dict(
                id=key,
                title=title.split(" | ")[0][:180],
                channel=SEED["channels"][channel_id],
                published=day.isoformat(),
            )
        )
    return entries


@router.get("/list")
def catalogue():
    with db() as con:
        cards = []
        for v in con.execute(
            "SELECT id FROM exam_video ORDER BY published DESC,added DESC,rowid DESC"
        ):
            meta = video(con, v["id"])
            history = con.execute(
                """
                SELECT a.id, started, completed, engine, count(b.number) done FROM exam_attempt a
                LEFT JOIN exam_answer b ON b.attempt=a.id WHERE video=? GROUP BY a.id ORDER BY a.id DESC
                """,
                (v["id"],),
            )
            meta["history"] = [dict(h) for h in history]
            cards.append(meta)
        return cards


@router.post("/refresh")
def refresh():
    failed, count = [], 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = {key: pool.submit(feed, key) for key in SEED["channels"]}
        for key, job in jobs.items():
            try:
                entries = job.result()
            except (httpx.HTTPError, ET.ParseError, ValueError):
                failed.append(SEED["channels"][key])
                continue
            with db() as con:
                for entry in entries:
                    count += add_video(con, entry)
                    con.execute(
                        "UPDATE exam_video SET channel=?,published=? WHERE id=? AND published=''",
                        (entry["channel"], entry["published"], entry["id"]),
                    )
    return {"added": count, "failed": failed}


class Link(BaseModel):
    url: str = Field(min_length=1, max_length=2000)
    title: str = Field(default="", max_length=160)
    part: int = Field(default=1, ge=1, le=99)


@router.post("/add")
def add(body: Link):
    try:
        yt_id = video_id(body.url.strip())
        key = yt_id if body.part == 1 else f"{yt_id}:{body.part}"
    except ValueError:
        raise HTTPException(422, "유튜브 영상 주소를 확인해 주세요.")
    with db() as con:
        if con.execute("SELECT 1 FROM exam_video WHERE id=?", (key,)).fetchone():
            return dict(id=key, added=False)
    meta = dict(
        id=key,
        channel="직접 추가",
        published="",
        title=body.title.strip() or "직접 추가한 영상 · " + key,
    )
    try:
        res = httpx.get(
            "https://www.youtube.com/oembed",
            params={
                "url": "https://www.youtube.com/watch?v=" + yt_id,
                "format": "json",
            },
            timeout=4,
        )
        res.raise_for_status()
        info = res.json()
        meta.update(
            channel=info["author_name"][:100],
            title=body.title.strip() or info["title"][:180],
        )
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        pass
    with db() as con:
        if body.part > 1:
            source = con.execute(
                "SELECT * FROM exam_video WHERE id=?", (yt_id,)
            ).fetchone()
            if source:
                meta.update(
                    channel=source["channel"],
                    published=source["published"],
                    title=body.title.strip() or source["title"],
                )
            meta["title"] += " · 영상 내 " + str(body.part) + "회차"
        return dict(id=key, added=bool(add_video(con, meta)))


class Mapping(BaseModel):
    id: str
    starts: list[FiniteFloat] = Field(min_length=11, max_length=11)
    topics: list[str] = Field(min_length=11, max_length=11)
    confirmed: bool


@router.post("/mapping")
def register(body: Mapping):
    if not body.confirmed or any(not 1 <= len(t.strip()) <= 2500 for t in body.topics):
        raise HTTPException(422, "11문항의 질문과 자료를 모두 확인해 주세요.")
    previous_end = 0
    for start, duration in zip(body.starts, DURATIONS):
        if start < previous_end or start > 43200:
            raise HTTPException(422, "답변 구간이 겹치거나 시간이 범위를 벗어났어요.")
        previous_end = start + duration
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        v = video(con, body.id)
        if v["verified"]:
            raise HTTPException(409, "이미 확인된 모의고사예요.")
        con.execute(
            "INSERT INTO exam_mapping VALUES(?,?,?,?)",
            (body.id, today().isoformat(), js(body.starts), js(body.topics)),
        )
        return video(con, body.id)


def attempt(con, aid):
    a = con.execute("SELECT * FROM exam_attempt WHERE id=?", (aid,)).fetchone()
    if not a:
        raise HTTPException(404, "응시 기록을 찾지 못했어요.")
    answers = []
    for row in con.execute(
        "SELECT * FROM exam_answer WHERE attempt=? ORDER BY number", (aid,)
    ):
        entry = dict(row)
        entry["audio"] = bool(entry["audio"])
        entry["missing"] = bool(entry["missing"])
        entry["speech"] = bool(entry["speech"])
        answers.append(entry)
    test = video(con, a["video"])
    refs = TESTS.get(a["video"], {}).get("refs") or [
        7,
        7,
        7,
        7,
        120,
        120,
        267,
        4,
        4,
        4,
        65,
    ]
    return {
        **a,
        "exam": test,
        "answers": answers,
        "refs": [BOOK[i] for i in refs] if a["completed"] else [],
        "results": json.loads(a["results"] or "null"),
    }


class Start(BaseModel):
    id: str


@router.post("/start")
def start(body: Start):
    with db() as con:
        video(con, body.id)
        con.execute(
            "INSERT OR IGNORE INTO exam_attempt(video,started) VALUES(?,?)",
            (body.id, today().isoformat()),
        )
        aid = con.execute(
            "SELECT id FROM exam_attempt WHERE video=? AND completed IS NULL",
            (body.id,),
        ).fetchone()[0]
        return attempt(con, aid)


@router.get("/attempt/{aid}")
def load_attempt(aid: int):
    with db() as con:
        return attempt(con, aid)


@router.post("/attempt/{aid}/answer")
def record(
    aid: int,
    number: int = Form(ge=1, le=11),
    status: Literal["recorded", "blank", "failed"] = Form(),
    audio: UploadFile | None = None,
    redo: bool = Form(False),
):
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        a = attempt(con, aid)
        previous = len(a["answers"])
        if redo:
            if (
                not a["completed"]
                or number > previous
                or a["answers"][number - 1]["status"] != "failed"
                or status != "recorded"
            ):
                raise HTTPException(
                    409, "응시 후 녹음에 실패한 문항만 다시 녹음할 수 있어요."
                )
        elif number <= previous:
            return a  # An interrupted network response may be retried.
        elif a["completed"] or number != previous + 1:
            raise HTTPException(409, "문항을 순서대로 완료해 주세요.")
        name = None
        if status == "recorded":
            if not audio:
                raise HTTPException(422, "녹음 파일이 없어요.")
            raw = audio.file.read(voice.LIMIT + 1)
            if len(raw) > voice.LIMIT:
                raise HTTPException(413, "녹음이 너무 길어요.")
            name = voice.save(raw)
        if redo:
            con.execute(
                """UPDATE exam_answer SET audio=?,status='recorded',redo=1,
                    answer='',missing=0,speech=0 WHERE attempt=? AND number=?""",
                (name, aid, number),
            )
        else:
            con.execute(
                """INSERT INTO exam_answer(attempt,number,status,audio,missing)
                           VALUES(?,?,?,?,?)""",
                (aid, number, status, name, status == "blank"),
            )
        # This commit owns completion. Nothing in the grading path can advance the count.
        con.execute(
            """UPDATE exam_attempt SET revision=revision+1,results=NULL,engine=NULL,
                completed=CASE WHEN ?=11 AND completed IS NULL THEN ? ELSE completed END WHERE id=?""",
            (number, today().isoformat(), aid),
        )
        return attempt(con, aid)


@router.get("/attempt/{aid}/audio/{number}")
def replay(aid: int, number: int):
    with db() as con:
        rec = con.execute(
            "SELECT audio FROM exam_answer WHERE attempt=? AND number=?", (aid, number)
        ).fetchone()
        if not rec or not rec[0] or not (DATA / "audio" / rec[0]).is_file():
            raise HTTPException(404, "녹음 파일이 없어요.")
        return FileResponse(DATA / "audio" / rec[0], media_type="audio/wav")


def _recording_path(aid: int, number: int):
    with db() as con:
        rec = con.execute(
            """SELECT b.audio FROM exam_answer b JOIN exam_attempt a ON a.id=b.attempt
                        WHERE a.id=? AND b.number=? AND a.completed IS NOT NULL
                        AND b.status='recorded'""",
            (aid, number),
        ).fetchone()
        if not rec or not rec[0] or not (DATA / "audio" / rec[0]).is_file():
            raise HTTPException(404, "응시를 마친 뒤 저장된 녹음을 확인해 주세요.")
    return DATA / "audio" / rec[0]


@router.get("/attempt/{aid}/transcribe/{number}")
def candidates(aid: int, number: int):
    path = _recording_path(aid, number)
    return {"candidates": recognition.cached(path.name)}


@router.post("/attempt/{aid}/transcribe/{number}")
def transcribe(aid: int, number: int):
    return recognition.transcribe(_recording_path(aid, number))


class TextAnswer(BaseModel):
    number: int
    answer: str = Field(max_length=5000)
    missing: bool
    speech: bool | None = None
    context: str = Field(default="", max_length=2500)
    passage: str = Field(default="", max_length=3000)


class Draft(BaseModel):
    revision: int
    answers: list[TextAnswer] = Field(min_length=11, max_length=11)


def check_version(a, revision):
    if not a["completed"]:
        raise HTTPException(409, "11문항이 모두 끝난 뒤에 채점할 수 있어요.")
    if revision != a["revision"]:
        raise HTTPException(
            409, "응시 기록이 바뀌었어요. 저장된 응시 기록을 다시 열어 주세요."
        )


@router.post("/attempt/{aid}/save")
def save(aid: int, body: Draft):
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        a = attempt(con, aid)
        check_version(a, body.revision)
        changed = False
        for old, row in zip(a["answers"], body.answers):
            if row.number != old["number"]:
                raise HTTPException(422, "문항 번호를 확인해 주세요.")
            if old["status"] == "failed":
                continue
            new = row.model_dump(exclude={"number"})
            if new["missing"]:
                new["answer"] = ""
            # Older clients omit speech. Preserve a matching transcript on edits
            # to the question, but treat new text as typed unless flagged by ASR.
            if new["speech"] is None:
                new["speech"] = old["speech"] and new["answer"] == old["answer"]
            new["speech"] = bool(
                new["speech"]
                and old["status"] == "recorded"
                and old["audio"]
                and new["answer"].strip()
            )
            if any(new[k] != old[k] for k in new):
                changed = True
                con.execute(
                    """UPDATE exam_answer SET answer=:answer,missing=:missing,
                    context=:context,passage=:passage,speech=:speech
                    WHERE attempt=:aid AND number=:number""",
                    dict(new, aid=aid, number=row.number),
                )
        if changed:
            con.execute(
                "UPDATE exam_attempt SET revision=revision+1,results=NULL,engine=NULL WHERE id=?",
                (aid,),
            )
        return attempt(con, aid)


def grading_rows(a):
    test = a["exam"]
    # The public attempt only carries an audio flag. Resolve recording names
    # server-side, and never run a recognizer during export or (re)grading.
    with db() as con:
        recordings = dict(
            con.execute(
                """SELECT number,audio FROM exam_answer
                   WHERE attempt=? AND status='recorded' AND audio IS NOT NULL
                   AND speech=1 AND missing=0""",
                (a["id"],),
            )
        )
    rows = []
    for entry in a["answers"]:
        n = entry["number"]
        failed = entry["status"] == "failed"
        if not failed and not entry["missing"] and not entry["answer"].strip():
            raise HTTPException(
                422, f"{n}번의 전사문을 확인하거나 무응답을 선택해 주세요."
            )
        topic = test["topics"][n - 1] if test["topics"] else ""
        passage = (
            (
                topic
                if test["local"]
                else entry["passage"] or (topic if test["custom"] else "")
            )
            if n <= 2
            else ""
        )
        context = entry["context"].strip() or (
            "" if str(n) in test["variants"] else topic
        )
        if test["schedule"] and 8 <= n <= 10:
            context += "\n" + js(test["schedule"])
        info = (
            a["refs"][n - 1]
            if context and n > 2
            else dict(book="", page=None, row=None, en="", phrase="")
        )
        speech = bool(
            entry.get("speech")
            and entry["status"] == "recorded"
            and not entry["missing"]
            and entry["answer"].strip()
            and recordings.get(n)
        )
        row = {
            **info,
            "number": n,
            "ko": context,
            "answer": entry["answer"],
            "missing": entry["missing"],
            "speech": speech,
            "recording_error": failed,
            "passage": passage,
            "context_ready": bool(passage.strip() if n <= 2 else context),
        }
        if speech:
            row["candidates"] = recognition.cached(recordings[n])
        rows.append(row)
    return rows


class Review(BaseModel):
    generation: str = Field(default="", max_length=200)
    model: str = Field(default="", max_length=100)
    revision: int
    method: Literal["prompt", "import", "codex", "mac"]
    text: str = Field(default="", max_length=180000)


@router.post("/attempt/{aid}/review")
def review(aid: int, body: Review):
    with db() as con:
        a = attempt(con, aid)
        check_version(a, body.revision)
    rows = grading_rows(a)
    try:
        if body.method == "prompt":
            return {"prompt": tutor.build_prompt(rows, "exam")}
        if body.method == "import":
            results = tutor.parse_result(body.text, rows, mode="exam")
        elif body.method == "mac":
            from .local_tutor import local_grade

            results = local_grade(rows, "exam")
        else:
            results = plan_grade.grade(
                rows, "exam", generation=body.generation, model=body.model
            )
        if sorted(r["number"] for r in results) != list(range(1, 12)):
            raise ValueError("문항이 누락되었어요. 다시 채점해 주세요.")
        results = sorted(results, key=lambda r: r["number"])
        results = tutor.guard_speech(rows, results, "exam")
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    with db() as con:
        changed = con.execute(
            """UPDATE exam_attempt SET results=?,engine=?,revision=revision+1
                       WHERE id=? AND revision=?""",
            (js(results), body.method, aid, body.revision),
        )
        if not changed.rowcount:
            raise HTTPException(
                409, "채점 중 답변이 수정되었어요. 최신 응시 기록을 확인해 주세요."
            )
        return attempt(con, aid)
