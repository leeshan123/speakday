"""Local, self-assessed retrieval after the one optional set grading request."""

import json
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import study as st
from .core import BOOK, js
from .previous import QUEUE, resumes_history
from .speech import pending

LEVELS = ("미확인", "미숙", "이해", "기억", "구사", "응용")
STAGES = {
    1: ("rewrite", "speak"),
    2: ("speak", "speak2"),
    3: ("rewrite", "speak"),
    4: ("apply",),
    5: ("apply",),
}
TIPS = {
    "관사": "단수로 셀 수 있는 명사는 앞에 a, an, the 등이 필요한지 확인하세요.",
    "복수형": "둘 이상이면 명사 끝의 복수형까지 말해 보세요.",
    "과거 시제": "이미 끝난 경험이라면 동사도 과거형인지 확인하세요.",
    "시제": "언제 일어난 일인지 먼저 정한 뒤 동사의 시제를 확인하세요.",
    "전치사": "동사와 전치사를 한 덩어리로 말하고 기간은 for와 함께 연습하세요.",
    "수 일치": "주어가 한 사람인지 여러 사람인지 보고 동사의 형태를 고르세요.",
    "동사형": "조동사 뒤의 동사원형과 동명사, to부정사를 구분하세요.",
}


class Attempt(BaseModel):
    revision: int
    stage: Literal["review", "rewrite", "speak", "speak2", "apply"]
    number: int = Field(default=0, ge=0, le=10)
    answer: str = Field(default="", max_length=6000)
    audio: str | None = None
    rating: Literal["again", "hint", "success"] | None = None
    spoken: bool = False
    applied: bool = False
    seconds: float | None = Field(default=None, ge=0, le=86400, allow_inf_nan=False)


def version(batch, number):
    # A new grade for the same draft does not erase practice. Edits affect only that question.
    if not number:
        return sum(e.get("edit", 0) for e in batch["entries"])
    return batch["entries"][number - 1].get("edit", 0)


def records(con, seq=None):
    by_seq = defaultdict(dict)
    sql = "SELECT seq,number,version,stage,record FROM training"
    rows = (
        con.execute(sql) if seq is None else con.execute(sql + " WHERE seq=?", (seq,))
    )
    for r in rows:
        by_seq[r["seq"]][r["number"], r["version"], r["stage"]] = json.loads(
            r["record"]
        )
    return by_seq


def state(batch, saved, daily=False, summary=False):
    stages = ("apply",) if daily else STAGES[min(5, batch["cycle"])]
    steps = []
    held = [r["number"] for r in batch["results"] if pending(r)]
    grades = {r["number"]: r for r in batch["results"]}
    reviewed = daily or (0, version(batch, 0), "review") in saved
    for stage in stages:
        for entry in batch["entries"]:
            n = entry["number"]
            if n in held:
                continue
            if (
                stage == "rewrite"
                and batch["cycle"] == 3
                and grades[n]["verdict"] not in ("blank", "improve")
            ):
                continue
            step = dict(number=n, stage=stage)
            if not summary:
                if stage == "apply":
                    from .transfer import prompt

                    step["prompt"] = prompt(
                        entry["id"], entry.get("variation", batch["cycle"])
                    )
                else:
                    step["prompt"] = entry["ko"]
            rec = saved.get((n, version(batch, n), stage))
            if rec:
                step["record"] = rec
            steps.append(step)
    done = sum("record" in s for s in steps)
    progress = dict(
        done=done,
        total=len(steps),
        reviewed=reviewed,
        complete=bool(reviewed and steps and done == len(steps)),
    )
    if summary:
        return progress
    return dict(
        **progress, seq=batch["seq"], revision=batch["revision"], steps=steps, held=held
    )


def _norm(answer):
    return re.findall(r"[\w']+", answer.casefold().replace("’", "'"))


def submit(con, batch, req, day, daily=False):
    seq = batch["seq"]
    if not batch.get("results") or req.revision != batch["revision"]:
        raise HTTPException(409, "세트의 최신 첨삭 결과를 열어 주세요.")
    saved = records(con, seq)[seq]
    before = state(batch, saved, daily)
    n = req.number
    if (req.stage == "review") != (n == 0) or n > len(batch["entries"]):
        raise HTTPException(422, "단계와 문항 번호를 확인해 주세요.")
    key = (n, version(batch, n), req.stage)
    entry = batch["entries"][n - 1] if n else None
    record = dict(day=day.isoformat())
    if not n:
        if daily or not before["total"]:
            raise HTTPException(409, "녹음이 보류된 답변부터 확인해 주세요.")
    else:
        if not before["reviewed"]:
            raise HTTPException(409, "먼저 세트 리뷰를 확인해 주세요.")
        if req.rating is None:
            raise HTTPException(422, "연습 결과를 선택해 주세요.")
        answer = req.answer.strip()
        if req.stage == "rewrite" and (req.audio or req.spoken):
            raise HTTPException(422, "재작문은 글로 입력해 주세요.")
        if req.rating == "hint" and not (answer or req.spoken):
            raise HTTPException(422, "힌트를 보고 연습한 답변을 먼저 남겨 주세요.")
        if req.rating == "success":
            if req.stage == "rewrite" and not answer:
                raise HTTPException(422, "직접 쓴 문장을 입력해 주세요.")
            if req.stage != "rewrite" and not (
                (req.spoken and not req.audio) or (req.audio and answer)
            ):
                raise HTTPException(
                    422, "녹음하거나 직접 소리 내어 말한 뒤 확인해 주세요."
                )
            if req.stage == "apply":
                grade = batch["results"][n - 1]
                previous = [
                    entry["en"],
                    grade["corrected"],
                    entry["answer"],
                    grade.get("speech_answer"),
                ]
                if not req.applied or (
                    answer and any(_norm(answer) == _norm(x) for x in previous if x)
                ):
                    raise HTTPException(422, "새로운 상황에서 표현을 직접 써 보세요.")
        record.update(
            answer=answer,
            audio=req.audio,
            rating=req.rating,
            spoken=req.spoken,
            applied=req.applied,
            seconds=req.seconds,
        )
    if key in saved:
        if all(value == saved[key].get(k) for k, value in record.items() if k != "day"):
            return before
        raise HTTPException(409, "이미 기록한 문항입니다. 세트를 다시 열어 주세요.")
    if n:
        first = next((s for s in before["steps"] if "record" not in s), None)
        if not first or (first["number"], first["stage"]) != (n, req.stage):
            raise HTTPException(409, "현재 연습할 문항을 다시 확인해 주세요.")
    con.execute(
        "INSERT INTO training(seq,number,version,stage,item,day,record) VALUES(?,?,?,?,?,?,?)",
        (seq, n, key[1], req.stage, entry["id"] if n else 0, record["day"], js(record)),
    )
    saved[key] = record
    return state(batch, saved, daily)


def augment_history(con, history, batches):
    saved = records(con)
    by_seq = {b["seq"]: b for b in batches}
    for row in history:
        b = by_seq[row["seq"]]
        if b["results"]:
            row["training"] = state(st.pack(b), saved[b["seq"]], summary=True)


ALIASES = {
    "수일치": "수 일치",
    "복수": "복수형",
    "과거": "과거 시제",
    "단수/복수": "단복수",
}


def category(name):
    return ALIASES.get(name, name)


def mastery(con, day):
    """Recompute from the latest grade per question; practice never creates grammar errors."""
    profile = st.snapshot(con)
    prior = QUEUE if resumes_history(profile) else {}
    old = Counter()
    current = Counter()
    levels = {}
    for i in BOOK:
        tags = (
            list(
                dict.fromkeys(category(t.strip()) for t in prior[i]["note"].split("·"))
            )
            if i in prior
            else []
        )
        old.update(tags)
        levels[i] = dict(
            id=i,
            level=1 if tags else 0,
            previous=tags,
            errors={},
            tries=0,
            practices=0,
            correct=0,
            independent=0,
            last="",
            due="",
            streak=0,
            source="legacy" if tags else "",
            target=False,
        )
    valid = set()
    events = []
    for b in st.batches(con):
        if not b["results"] or not b["completed"] or b["completed"] > day.isoformat():
            continue
        for x in st.reviewed(b):
            if pending(x):
                continue
            valid.add((b["seq"], x["number"], x.get("edit", 0)))
            if x["verdict"] == "unrated":
                continue
            item = levels[x["id"]]
            item["tries"] += 1
            if x["verdict"] == "improve" and x["grammar"]:
                err = category(x["grammar"])
                current[err] += 1
                item["errors"][err] = item["errors"].get(err, 0) + 1
            ok = x["verdict"] == "correct"
            item["correct"] += int(ok)
            level = (4 if x.get("audio") and x.get("speech") else 3) if ok else 1
            events.append(
                (b["completed"], b["seq"], 0, x["id"], level, "grade", ok and x["used"])
            )
    for r in con.execute(
        "SELECT * FROM training WHERE number>0 AND day<=? ORDER BY id",
        (day.isoformat(),),
    ):
        if r["seq"] > 0 and (r["seq"], r["number"], r["version"]) not in valid:
            continue
        record = json.loads(r["record"])
        item = levels[r["item"]]
        item["practices"] += 1
        item["independent"] += int(record["rating"] == "success")
        level = {"again": 1, "hint": 2}.get(
            record["rating"], {"rewrite": 3, "apply": 5}.get(r["stage"], 4)
        )
        events.append(
            (
                r["day"],
                r["seq"] if r["seq"] > 0 else 0,
                r["id"],
                r["item"],
                level,
                r["stage"],
                record.get("applied") and level == 5,
            )
        )
    for when, seq, _, i, level, source, used in sorted(events):
        item = levels[i]
        if source == "grade" or source == "apply":
            item["target"] = bool(used)
        item["source"] = source
        if seq:
            item["seq"] = seq
        # A lower-difficulty success does not erase prior evidence of independent use.
        if level >= 3:
            item["level"] = max(level, item["level"])
        else:
            item["level"] = level
        if level >= 3 and (item["last"] != when or item["streak"] == 0):
            item["streak"] += 1
        if level < 3:
            item["streak"] = 0
        item["last"] = when
        interval = (
            1
            if item["streak"] <= 1 or not item["target"]
            else (3 if item["streak"] == 2 else 7)
        )
        item["due"] = (date.fromisoformat(when) + timedelta(days=interval)).isoformat()
    errors = [
        dict(name=k, count=current[k], legacy=old[k], tip=TIPS.get(k, ""))
        for k in old.keys() | current.keys()
    ]
    errors.sort(key=lambda x: (-x["count"], -x["legacy"], x["name"]))
    values = list(levels.values())
    return dict(
        items=values,
        levels=LEVELS,
        aliases=ALIASES,
        counts=[sum(row["level"] == n for row in values) for n in range(6)],
        errors=errors,
        day=day.isoformat(),
    )


def due_items(report):
    due = [x for x in report["items"] if x["due"] and x["due"] <= report["day"]]
    due.sort(
        key=lambda x: (
            x["level"],
            x["target"],
            -sum(x["errors"].values()),
            x["due"],
            x["id"],
        )
    )
    return due


def daily_session(con, day, create=False):
    # Freeze the selection so saving the first item does not change the next one.
    existing = con.execute(
        "select session from daily_practice where day=?", (day.isoformat(),)
    ).fetchone()
    if existing:
        batch = json.loads(existing[0])
    else:
        due = due_items(mastery(con, day))[:3]
        if not due:
            return None
        revision = int(day.strftime("%Y%m%d"))
        entries = []
        for n, item in enumerate(due, 1):
            entries.append(
                dict(
                    BOOK[item["id"]],
                    number=n,
                    variation=5 if item["level"] >= 4 else 4,
                    answer="",
                    missing=True,
                    review=True,
                    seq=-revision,
                    done=True,
                    intent="",
                )
            )
        batch = dict(
            seq=-revision,
            revision=revision,
            cycle=5,
            round_no=0,
            entries=entries,
            results=[st.reference(x) for x in entries],
            completed=day.isoformat(),
        )
        if create:
            con.execute(
                "INSERT INTO daily_practice(day,session) values(?,?)",
                (day.isoformat(), js(batch)),
            )
    batch["practice"] = state(
        batch, records(con, batch["seq"])[batch["seq"]], daily=True
    )
    return batch
