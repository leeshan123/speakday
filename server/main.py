"""Local API and same-origin static site on loopback only."""

from __future__ import annotations

import json
import re
import secrets
import unicodedata
from datetime import date
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import plan_grade, plan_routes, recognition, rehearsal, training, voice
from . import study as st
from .speech import pending, previous_answer
from .core import BOOK, DATA, DEMO, ROOT, db, initialize, items, js, today

initialize()
app = FastAPI(title="Speakday", docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def guard(request: Request, call_next):
    host = request.url.hostname
    origin = request.headers.get("origin")
    if (
        host not in ("127.0.0.1", "localhost", "testserver", "::1")
        or (
            origin
            and origin != f"{request.url.scheme}://{request.url.netloc}"
            and request.method != "GET"
        )
        or request.headers.get("sec-fetch-site") == "cross-site"
        and request.url.path.startswith("/api/")
    ):
        return JSONResponse({"detail": "로컬 사이트에서만 이용할 수 있습니다."}, 403)
    if int(request.headers.get("content-length", "0")) > 34 * 1024**2:
        return JSONResponse({"detail": "파일 용량이 너무 큽니다."}, 413)
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


class Setup(BaseModel):
    baseline: int = Field(ge=0, le=395)
    set_start: int = Field(ge=0, le=10000)
    target: date = date.fromisoformat(st.TARGET)


@app.get("/api/health")
def health():
    return {"app": "speakday"}


@app.get("/api/dashboard")
def dashboard():
    with db() as con:
        return st.dashboard(con)


@app.post("/api/setup")
def setup(v: Setup):
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        existing = con.execute("select 1 from study limit 1").fetchone()
        if existing:
            con.execute("update profile set target=?", (v.target.isoformat(),))
        else:
            con.execute(
                "insert or replace into profile values(1,?,?,?,?)",
                (v.baseline, v.set_start, v.target.isoformat(), secrets.token_hex(12)),
            )
        return st.dashboard(con)


@app.get("/api/catalog")
def catalog():
    return items


@app.get("/api/source/{item}")
def source(item: int):
    if DEMO or item not in BOOK:
        raise HTTPException(404)
    for src in (ROOT / "토익스피킹").glob("*.pdf"):
        if "(" + BOOK[item]["book"] + ")" in unicodedata.normalize("NFC", src.name):
            return FileResponse(src, media_type="application/pdf")
    raise HTTPException(404, "교재 폴더에 원본 PDF가 없습니다.")


@app.post("/api/mark/{item}")
def mark(item: int):
    if item not in BOOK:
        raise HTTPException(404)
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        if not con.execute("DELETE FROM marks WHERE item=?", (item,)).rowcount:
            con.execute("insert into marks values(?,?)", (item, today().isoformat()))
        return [r[0] for r in con.execute("select item from marks")]


def get_set(con, seq):
    row = con.execute("select * from study where seq=?", (seq,)).fetchone()
    if not row:
        raise HTTPException(404, "해당 세트를 찾지 못했습니다.")
    return dict(row)


@app.post("/api/study/start")
def start():
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        ph = st.snapshot(con)
        if ph["seed"] == "preview":
            raise HTTPException(409, "처음 시작할 위치를 확인해 주세요.")
        history = st.batches(con)
        if history and not history[-1]["completed"]:
            return st.pack(history[-1])
        priorities = None
        if con.execute("SELECT 1 FROM training WHERE number>0 LIMIT 1").fetchone():
            priorities = {
                x["id"]: x
                for x in training.mastery(con, today())["items"]
                if x["practices"]
            }
        batch = st.build(ph, history, priorities)
        con.execute(
            "insert into study(seq,cycle,round_no,start_at,created,entries) values(:seq,:cycle,:round_no,:start_at,:created,:entries)",
            batch,
        )
        return st.pack(batch)


@app.get("/api/study/{seq}")
def get_study(seq: int):
    with db() as con:
        b = get_set(con, seq)
        result = st.pack(b)
        if result["results"]:
            result["practice"] = training.state(result, training.records(con, seq)[seq])
        result["repeats"] = [
            dict(r)
            for r in con.execute(
                "select * from repeats where seq=? order by id", (seq,)
            )
        ]
        return result


class Answer(BaseModel):
    number: int = Field(ge=1, le=10)
    answer: str = Field(default="", max_length=3000)
    intent: str = Field(default="", max_length=500)
    audio: str | None = None
    speech: bool = False
    missing: bool = False
    done: bool = True
    seconds: int | None = Field(default=None, ge=0, le=86400)
    revision: int


def file_for(name):
    if (
        not re.fullmatch(r"[0-9a-f]{32}\.wav", name)
        or not (DATA / "audio" / name).is_file()
    ):
        raise HTTPException(404, "녹음을 찾을 수 없습니다.")
    return DATA / "audio" / name


@app.post("/api/study/{seq}/answer")
def answer(seq: int, a: Answer):
    if a.audio:
        file_for(a.audio)
    if a.done and not (a.missing or a.answer.strip()):
        raise HTTPException(422, "답변을 입력하거나 모르겠어요를 선택해 주세요.")
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        b = get_set(con, seq)
        if a.revision != b["revision"]:
            raise HTTPException(
                409, "다른 창에서 답변이 변경되었습니다. 다시 열어 주세요."
            )
        es = json.loads(b["entries"])
        x = es[a.number - 1]
        data = dict(
            answer="" if a.missing else a.answer.strip(),
            missing=a.missing,
            audio=a.audio,
            speech=bool(a.speech and a.audio and a.answer.strip() and not a.missing),
            intent=a.intent.strip(),
            done=a.done,
        )
        if a.seconds is not None and b["cycle"] >= 4 and not b["completed"]:
            data["seconds"] = a.seconds
        if all(x.get(k, False) == v for k, v in data.items()):
            return st.pack(b)
        if b["completed"] and not a.done:
            raise HTTPException(409, "완료된 세트는 답변 수정만 가능합니다.")
        if b["completed"]:
            x["edit"] = x.get("edit", 0) + 1
        x.update(data)
        completed = b["completed"] or (
            today().isoformat() if all(y["done"] for y in es) else None
        )
        con.execute(
            "update study set entries=?, completed=?,results=null,engine=null,revision=revision+1 where seq=?",
            (js(es), completed, seq),
        )
        return st.pack(get_set(con, seq))


@app.post("/api/study/{seq}/practice")
def practice(seq: int, req: training.Attempt):
    if req.audio:
        file_for(req.audio)
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        batch = st.pack(get_set(con, seq))
        return training.submit(con, batch, req, today())


@app.get("/api/mastery")
def mastery():
    with db() as con:
        day = today()
        report = training.mastery(con, day)
        saved = con.execute(
            "select session from daily_practice where day=?", (day.isoformat(),)
        ).fetchone()
        if saved:
            session = json.loads(saved[0])
            report["daily"] = dict(
                total=len(session["entries"]),
                done=len(training.records(con, session["seq"])[session["seq"]]),
            )
        else:
            report["daily"] = dict(
                total=min(len(training.due_items(report)), 3), done=0
            )
        return report


@app.post("/api/daily/start")
def start_daily():
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        batch = training.daily_session(con, today(), create=True)
        if not batch:
            raise HTTPException(409, "오늘 예정된 응용 연습이 없어요.")
        return batch


@app.post("/api/daily/practice")
def practice_daily(req: training.Attempt):
    if req.audio:
        file_for(req.audio)
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        day = today()
        if not con.execute(
            "SELECT 1 FROM daily_practice WHERE day=?", (day.isoformat(),)
        ).fetchone():
            raise HTTPException(409, "오늘의 응용 연습을 다시 열어 주세요.")
        batch = training.daily_session(con, day)
        return training.submit(con, batch, req, day, daily=True)


@app.post("/api/study/{seq}/repeat")
def repeat(seq: int, a: Answer):
    if a.audio:
        file_for(a.audio)
    if not a.answer.strip() and not a.audio:
        raise HTTPException(422, "다시 말한 답변을 확인해 주세요.")
    with db() as con:
        b = get_set(con, seq)
        if not b["completed"]:
            raise HTTPException(409, "세트를 먼저 마쳐 주세요.")
        con.execute(
            "insert into repeats(seq,number,answer,audio,day) values(?,?,?,?,?)",
            (seq, a.number, a.answer, a.audio, today().isoformat()),
        )
    return get_study(seq)


@app.post("/api/transcribe")
def transcribe(audio: UploadFile):
    raw = audio.file.read(voice.LIMIT + 1)
    if len(raw) > voice.LIMIT:
        raise HTTPException(413, "150초 이내로 녹음해 주세요.")
    name = voice.save(raw)
    try:
        return {"name": name, **recognition.transcribe(file_for(name))}
    except Exception:
        return {
            "name": name,
            "text": "",
            "speech": False,
            "candidates": {},
            "message": "전사하지 못해 녹음만 저장했습니다. 직접 입력해 주세요.",
        }


@app.get("/api/voice/{name}")
def recording(name: str):
    return FileResponse(file_for(name), media_type="audio/wav")


@app.get("/api/voice/{name}/candidates")
def recording_candidates(name: str):
    return {"candidates": recognition.cached(file_for(name).name)}


@app.post("/api/voice/{name}/candidates")
def analyze_recording(name: str):
    return recognition.transcribe(file_for(name))


@app.get("/api/status")
def status():
    from . import local_tutor

    model = voice.model_name()
    return {
        "codex": plan_routes.summary(),
        "local": local_tutor.local_status(),
        "voice": bool(model),
        "voice_model": model,
        "voice_models": voice.model_names(),
    }


class Grading(BaseModel):
    generation: str = Field(default="", max_length=200)
    model: str = Field(default="", max_length=100)
    engine: Literal["codex", "local", "export", "import", "reference"]
    text: str = Field(default="", max_length=500000)
    revision: int | None = None


def narrow(rows):
    return [
        {
            k: r.get(k, "")
            for k in (
                "number",
                "ko",
                "en",
                "phrase",
                "book",
                "page",
                "row",
                "answer",
                "speech",
                "missing",
                "intent",
                "previous",
                "hinted",
            )
        }
        for r in rows
    ]


def grade_rows(req, rows, mode="study", instruction=""):
    from . import local_tutor, tutor

    prepared = narrow(rows)
    for row, raw in zip(prepared, rows):
        if (
            row["speech"]
            and raw.get("audio")
            and row["answer"].strip()
            and not row["missing"]
        ):
            row["candidates"] = recognition.cached(raw["audio"])
    rows = prepared
    try:
        if req.engine == "export":
            return {"prompt": tutor.build_prompt(rows, mode, instruction)}
        if req.engine == "import":
            out = tutor.parse_result(req.text, rows, mode, instruction)
        elif req.engine == "local":
            out = local_tutor.local_grade(rows, mode, instruction)
        elif req.engine == "reference":
            out = [st.reference(x) for x in rows]
        else:
            out = plan_grade.grade(
                rows, mode, instruction, generation=req.generation, model=req.model
            )
        if len(out) != len(rows) or {a["number"] for a in out} != {
            a["number"] for a in rows
        }:
            raise ValueError("답변 번호가 일치하지 않습니다.")
        out = tutor.guard_speech(rows, out, mode)
        return {"results": sorted(out, key=lambda x: x["number"]), "engine": req.engine}
    except (ValueError, RuntimeError) as e:
        raise HTTPException(422 if isinstance(e, ValueError) else 503, str(e))


@app.post("/api/study/{seq}/grade")
def grade(seq: int, req: Grading):
    with db() as con:
        b = get_set(con, seq)
    if not b["completed"]:
        raise HTTPException(409, "10문장을 모두 마치고 첨삭해 주세요.")
    if req.revision != b["revision"]:
        raise HTTPException(409, "세트를 다시 열어 주세요.")
    result = grade_rows(req, st.entries(b))
    if "prompt" in result:
        return result
    with db() as con:
        if not con.execute(
            "update study set results=?,engine=?,revision=revision+1 where seq=? and revision=?",
            (js(result["results"]), req.engine, seq, b["revision"]),
        ).rowcount:
            raise HTTPException(
                409, "채점 중 답변이 변경되었습니다. 다시 확인해 주세요."
            )
    return get_study(seq)


class Chat(Grading):
    item: int = Field(ge=1, le=395)
    question: str = Field(default="", max_length=1500)
    answer: str = Field(default="", max_length=3000)
    audio: str | None = None
    speech: bool = False
    instruction: str = Field(min_length=1, max_length=1500)


@app.post("/api/tutor")
def chat(req: Chat):
    if req.audio:
        file_for(req.audio)
    source = BOOK[req.item]
    row = {
        **source,
        "number": 1,
        "ko": req.question or source["ko"],
        "answer": req.answer,
        "audio": req.audio,
        "speech": bool(req.speech and req.audio and req.answer.strip()),
        "missing": not bool(req.answer.strip()),
        "intent": req.instruction,
    }
    result = grade_rows(req, [row], "rewrite", req.instruction)
    if "prompt" in result:
        return result
    with db() as con:
        chat_id = con.execute(
            "insert into chats(day,question,instruction,item,answer,result,engine) values(?,?,?,?,?,?,?)",
            (
                today().isoformat(),
                row["ko"],
                req.instruction,
                req.item,
                req.answer,
                js(result["results"][0]),
                req.engine,
            ),
        ).lastrowid
        if req.audio:
            con.execute(
                "INSERT INTO chat_recordings(chat_id,audio,speech) VALUES(?,?,?)",
                (chat_id, req.audio, row["speech"]),
            )
    return result


@app.get("/api/tutor")
def conversations():
    with db() as con:
        return [
            {**dict(c), "result": json.loads(c["result"]), "speech": bool(c["speech"])}
            for c in con.execute(
                "SELECT c.*,r.audio,r.speech FROM chats c LEFT JOIN chat_recordings r "
                "ON r.chat_id=c.id ORDER BY c.id DESC"
            )
        ]


Scope = Literal["weak", "all", "archive"]


def get_review(day, scope):
    with db() as con:
        from .previous import archive, count_notes

        rows = (
            archive() if scope == "archive" else st.review(con, day.isoformat(), scope)
        )
        allrows = st.review(con, day.isoformat(), "all")
        related = [
            b
            for b in st.batches(con)
            if b["completed"] and b["completed"] <= day.isoformat()
        ]
        if related:
            b = related[-1]
            progress = f"{b['cycle']}회독  {min(395, b['start_at'] + st.capacity(b['cycle']))} / 395"
        else:
            progress = "연습 전"
        written = [
            {
                **dict(x),
                "grades": json.loads(x["grades"]),
                "answers": json.loads(x["answers"]),
            }
            for x in con.execute(
                "select * from handwriting where day=? order by id desc",
                (day.isoformat(),),
            )
        ]
        _, errors, _ = st.track(related)
        if scope != "archive":
            report = training.mastery(con, day)
            totals = {x["name"]: x for x in report["errors"]}
            for row in rows:
                item = report["items"][row["id"] - 1]
                if item["level"] and not pending(row):
                    row["mastery"] = training.LEVELS[item["level"]]
                    row["due"] = item["due"]
                if row.get("grammar") and not pending(row):
                    name = training.category(row["grammar"])
                    stats = totals.get(name)
                    if stats and stats["count"] + stats["legacy"] >= 2:
                        row["recurring"] = stats
        if scope == "archive":
            progress = "이전 학습 기준"
            errors = count_notes()
        return dict(
            rows=rows,
            progress=progress,
            all_count=len(allrows),
            speech_count=sum(pending(r) for r in allrows),
            errors=errors.most_common(8),
            written=written,
        )


@app.get("/api/review")
def review(day: date, scope: Scope = "weak"):
    return get_review(day, scope)


def paper_rows(day, scope):
    review = get_review(day, scope)
    if not review["rows"]:
        raise HTTPException(404, "선택한 날짜와 범위에 연습한 문장이 없습니다.")
    return review


@app.get("/api/paper")
def paper(day: date, scope: Scope = "weak", solutions: bool = False):
    from .papers import render

    review = paper_rows(day, scope)
    try:
        pdf = render(
            review["rows"], day.isoformat(), scope, solutions, review["progress"]
        )
    except (ValueError, RuntimeError) as e:
        raise HTTPException(422, str(e))
    kind = "answers" if solutions else "workbook"
    filename = f"speakday-{day}-{scope}-{kind}.pdf"
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment;filename="{filename}"'},
    )


@app.post("/api/handwriting")
def handwritten(day: date, scope: Scope, file: UploadFile):
    from .papers import MAX_PDF_BYTES, recognize

    rows = paper_rows(day, scope)["rows"]
    try:
        pages = recognize(
            file.file.read(MAX_PDF_BYTES + 1), rows, day.isoformat(), scope
        )
        return {"pages": pages, "ids": [[r["seq"], r["number"]] for r in rows]}
    except (ValueError, RuntimeError) as e:
        raise HTTPException(422, str(e))


class Written(Grading):
    day: date
    scope: Scope
    ids: list[list[int]]
    answers: list[str]
    confirmed: bool
    start: int = Field(ge=0, multiple_of=10)


@app.post("/api/handwriting/grade")
def written(req: Written):
    rows = paper_rows(req.day, req.scope)["rows"]
    if not req.confirmed or req.ids != [[r["seq"], r["number"]] for r in rows]:
        raise HTTPException(409, "문항 순서와 인식한 내용을 확인해 주세요.")
    part = rows[req.start : req.start + 10]
    if not part or len(req.answers) != len(part):
        raise HTTPException(422, "문항 수가 일치하지 않습니다.")
    data = [
        {
            **x,
            "previous": previous_answer(x),
            "hinted": True,
            "speech": False,
            "answer": a.strip(),
            "missing": not bool(a.strip()),
            "intent": "",
            "number": i,
        }
        for i, (x, a) in enumerate(zip(part, req.answers), 1)
    ]
    result = grade_rows(req, data, "handwriting")
    if "prompt" not in result:
        with db() as con:
            con.execute(
                "insert into handwriting(day,recorded,answers,grades,engine) values(?,?,?,?,?)",
                (
                    req.day.isoformat(),
                    today().isoformat(),
                    js(narrow(data)),
                    js(result["results"]),
                    req.engine,
                ),
            )
    return result


def ebook(key):
    # Identify by actual PDF content length. The two 15-template filenames are reversed.
    import pymupdf

    size = {"28": 410, "15": 88, "key": 224}.get(key)
    if size and not DEMO:
        for src in (ROOT / "교재").glob("*.pdf"):
            with pymupdf.open(src) as doc:
                if len(doc) == size:
                    return src
    raise HTTPException(404, "교재 폴더에서 전자책을 찾지 못했습니다.")


@app.get("/api/books")
def books():
    if DEMO:
        return []
    guides = []
    for name in ["guide", "templates"]:
        src = ROOT / "data" / f"{name}.json"
        if src.exists():
            guides += json.loads(src.read_text())
    return guides


@app.get("/api/books/{key}")
def open_book(key: str):
    return FileResponse(ebook(key), media_type="application/pdf")


# Only static assets are mounted. Private files are served by validated routes.
from .exam import router as exam_router

app.include_router(exam_router)
app.include_router(plan_routes.router)
app.include_router(rehearsal.router)
if (ROOT / "dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "dist", html=True), name="ui")
