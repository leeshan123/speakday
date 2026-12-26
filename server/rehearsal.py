"""Independent retry history for completed exercises and the historic error list."""

import json
import re
import threading
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import core, previous, recognition, study, tutor
from .speech import previous_answer


def initialize():
    with core.db() as con:
        con.execute("BEGIN IMMEDIATE")
        con.execute("""
            CREATE TABLE IF NOT EXISTS rehearsal_feedback (
                repeat_id INTEGER PRIMARY KEY REFERENCES repeats(id),
                item INTEGER NOT NULL, request_id TEXT UNIQUE,
                result TEXT, model TEXT, speech INTEGER NOT NULL DEFAULT 0
            )
        """)
        # A recording on its own cannot tell us whether the user already edited the text.
        columns = con.execute("PRAGMA table_info(rehearsal_feedback)")
        if not any(r["name"] == "speech" for r in columns):
            con.execute(
                "ALTER TABLE rehearsal_feedback ADD COLUMN speech INTEGER NOT NULL DEFAULT 0"
            )


router = APIRouter(prefix="/api/rehearsal", dependencies=[Depends(initialize)])
_grading = threading.Lock()


class Attempt(BaseModel):
    seq: int
    number: int = Field(ge=1, le=10)
    item: int
    answer: str = Field(default="", max_length=3000)
    audio: str | None = None
    speech: bool = False
    request_id: str = Field(min_length=8, max_length=64)


class Grading(BaseModel):
    engine: Literal["codex"]
    generation: str = Field(min_length=1, max_length=200)
    model: str = Field(min_length=1, max_length=128)
    item: int


def _source(con, seq, number, item):
    if seq < 0:
        rows = previous.archive()
        index = (-seq - 1) * 10 + number - 1
        row = rows[index] if 1 <= number <= 10 and 0 <= index < len(rows) else None
    else:
        batch = con.execute("SELECT * FROM study WHERE seq=?", (seq,)).fetchone()
        if not batch or not batch["completed"]:
            raise HTTPException(409, "완료한 세트에서만 다시 풀 수 있어요.")
        row = next((r for r in study.reviewed(batch) if r["number"] == number), None)
    if not row or row["id"] != item:
        raise HTTPException(
            409, "문항 번호가 일치하지 않아요. 복습 목록을 다시 열어 주세요."
        )
    return row


_JOIN = """SELECT r.*, f.item, f.model, f.result, f.speech FROM repeats r
           LEFT JOIN rehearsal_feedback f ON f.repeat_id=r.id"""


def _record(row):
    return {
        **dict(row),
        "speech": bool(row["speech"]),
        "result": json.loads(row["result"]) if row["result"] else None,
    }


@router.get("")
def history(seq: int, number: int, item: int):
    with core.db() as con:
        _source(con, seq, number, item)
        rows = con.execute(
            _JOIN
            + " WHERE r.seq=? AND r.number=? AND (f.item IS NULL OR f.item=?) ORDER BY r.id DESC",
            (seq, number, item),
        )
        return [_record(r) for r in rows]


@router.post("")
def save(req: Attempt):
    """Keep the existing repeats table. Never mark a source answer or update its progress."""
    text = req.answer.strip()
    speech = bool(req.speech and text and req.audio)
    if not text and not req.audio:
        raise HTTPException(422, "직접 답을 쓰거나 녹음해 주세요.")
    if req.audio and (
        not re.fullmatch(r"[0-9a-f]{32}\.wav", req.audio)
        or not (core.DATA / "audio" / req.audio).is_file()
    ):
        raise HTTPException(404, "녹음을 찾지 못했어요.")
    with core.db() as con:
        con.execute("BEGIN IMMEDIATE")
        _source(con, req.seq, req.number, req.item)
        existing = con.execute(
            _JOIN + " WHERE f.request_id=?", (req.request_id,)
        ).fetchone()
        if existing:
            if (
                existing["seq"],
                existing["number"],
                existing["answer"],
                existing["audio"],
                bool(existing["speech"]),
            ) != (req.seq, req.number, text, req.audio, speech):
                raise HTTPException(
                    409, "이미 저장한 답변이에요. 복기 기록을 확인해 주세요."
                )
            return _record(existing)
        rid = con.execute(
            "INSERT INTO repeats(seq,number,answer,audio,day) VALUES(?,?,?,?,?)",
            (req.seq, req.number, text, req.audio, core.today().isoformat()),
        ).lastrowid
        con.execute(
            "INSERT INTO rehearsal_feedback(repeat_id,item,request_id,speech) VALUES(?,?,?,?)",
            (rid, req.item, req.request_id, speech),
        )
        return _record(con.execute(_JOIN + " WHERE r.id=?", (rid,)).fetchone())


def _grade(row, req):
    from . import plan_grade

    try:
        out = plan_grade.grade(
            [row], mode="handwriting", generation=req.generation, model=req.model
        )
        if len(out) != 1 or out[0].get("number") != 1:
            raise ValueError("복기 첨삭 결과의 문항 번호가 맞지 않아요.")
        return out[0]
    except (ValueError, RuntimeError) as e:
        raise HTTPException(422 if isinstance(e, ValueError) else 503, str(e)) from e


@router.post("/{rid}/grade")
def grade(rid: int, req: Grading):
    if not _grading.acquire(blocking=False):
        raise HTTPException(
            409, "복기 첨삭이 진행 중이에요. 잠시 후 다시 확인해 주세요."
        )
    try:
        with core.db() as con:
            stored = con.execute(_JOIN + " WHERE r.id=?", (rid,)).fetchone()
            if not stored or stored["item"] not in (None, req.item):
                raise HTTPException(404, "저장한 복기 답변을 찾을 수 없어요.")
            source = _source(con, stored["seq"], stored["number"], req.item)
            if stored["result"]:
                return _record(stored)
            if not stored["answer"].strip():
                raise HTTPException(422, "녹음을 듣고 영문 답변을 먼저 적어 주세요.")
        # Only a server-side cache can supply alternatives. Keep paths out of the grader.
        row = dict(
            core.BOOK[req.item],
            number=1,
            answer=stored["answer"],
            speech=bool(stored["speech"] and stored["audio"]),
            missing=False,
            hinted=True,
            previous=previous_answer(source),
        )
        if row["speech"]:
            row["candidates"] = recognition.cached(stored["audio"])
        result = _grade(row, req)
        result = tutor.guard_speech([row], [result], "handwriting")[0]
        with core.db() as con:
            con.execute(
                """
                INSERT INTO rehearsal_feedback(repeat_id,item,result,model) VALUES(?,?,?,?)
                ON CONFLICT(repeat_id) DO UPDATE SET result=excluded.result, model=excluded.model
                WHERE rehearsal_feedback.result IS NULL
            """,
                (rid, req.item, core.js(result), req.model),
            )
            return _record(con.execute(_JOIN + " WHERE r.id=?", (rid,)).fetchone())
    finally:
        _grading.release()
