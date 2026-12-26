"""Progress counts source rows. Additional retrieval practice never advances a cycle."""

import json
import random
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from math import ceil

from .core import BOOK, DEMO, js, today
from .previous import (
    BASELINE,
    QUEUE,
    SET_START,
    TARGET_DATE,
    TIPS,
    imported,
    resumes_history,
)
from .speech import pending

N = len(BOOK)
TARGET = TARGET_DATE or (today() + timedelta(days=28)).isoformat()
STEP = (0, 7, 7, 7, 10, 10)


def capacity(cycle):
    return STEP[min(cycle, 5)]


def snapshot(con):
    profile = con.execute("select * from profile").fetchone()
    return (
        dict(profile)
        if profile
        else dict(baseline=BASELINE, set_start=SET_START, target=TARGET, seed="preview")
    )


def batches(con):
    return [dict(row) for row in con.execute("select * from study order by seq")]


def entries(batch):
    return [
        {
            **BOOK[a["id"]],
            **a,
            "round": batch["cycle"],
            "set_no": batch["round_no"],
            "seq": batch["seq"],
        }
        for a in json.loads(batch["entries"])
    ]


def pack(batch, preview=False):
    return {
        **batch,
        "entries": entries(batch),
        "results": json.loads(batch["results"] or "null"),
        "preview": preview,
    }


def cursor(profile, history):
    done = [x for x in history if x["completed"]]
    cycle, offset, num = 1, profile["baseline"], profile["set_start"]
    if done:
        last = done[-1]
        cycle, num = last["cycle"], last["round_no"]
        offset = min(N, last["start_at"] + capacity(cycle))
    if offset >= N:
        cycle, offset, num = cycle + 1, 0, 0
    return cycle, offset, num + 1


def order(profile, cycle):
    queue = list(BOOK)
    if cycle >= 4:
        random.Random(f"{profile['seed']}:{cycle}").shuffle(queue)
        # Same example across books retains each source position but not in the same ten.
        for pos, item in enumerate(queue):
            lo = pos // 10 * 10
            if BOOK[item]["en"] not in {BOOK[n]["en"] for n in queue[lo:pos]}:
                continue
            group = {BOOK[n]["en"] for n in queue[lo : lo + 10]}
            for other, candidate in enumerate(queue):
                alt = other // 10 * 10
                if alt == lo or BOOK[candidate]["en"] in group:
                    continue
                if BOOK[item]["en"] in {BOOK[n]["en"] for n in queue[alt : alt + 10]}:
                    continue
                queue[pos], queue[other] = candidate, item
                break
    return queue


def reviewed(batch):
    grades = {v["number"]: v for v in json.loads(batch["results"] or "[]")}
    for x in entries(batch):
        result = grades.get(x["number"])
        if not result:
            result = reference(x)
        if x["id"] in TIPS:
            result = {
                **result,
                "reminder": (result["reminder"] + " " + TIPS[x["id"]]).strip(),
            }
        yield {
            **x,
            **result,
            "day": batch["completed"],
            "graded": bool(batch["results"]),
            "engine": batch["engine"] or "교재 대조",
        }


def track(history):
    # Derive from the latest saved grading per answer. Regrading cannot double count.
    events = defaultdict(list)
    errors = Counter()
    successes = defaultdict(set)
    for b in history:
        if not b["completed"]:
            continue
        for a in reviewed(b):
            if pending(a):
                continue
            events[a["id"]].append(a)
            if a["verdict"] == "improve" and a["grammar"]:
                errors[a["grammar"]] += 1
            if a["used"] and a["verdict"] == "correct":
                successes[a["phrase"]].add(a["id"])
    return events, errors, successes


def build(profile, history, priorities=None):
    cycle, start, num = cursor(profile, history)
    seq = history[-1]["seq"] + 1 if history else 1
    queue = order(profile, cycle)
    advance = queue[start : start + capacity(cycle)]
    events, errors, successes = track(history)
    carry = resumes_history(profile)

    def priority(i):
        seen = events[i]
        if not seen:
            old = QUEUE.get(i) if carry else None
            if old:
                # Prior answers are never counted as attempts in the local grade history.
                if old["due"] > max(SET_START, profile["set_start"]) + seq:
                    return (9, 0, i)
                return (2.5, old["last"], i)
            return (4 if cycle > 1 or i <= profile["baseline"] else 6, 0, i)
        x = seen[-1]
        distance = seq - x["seq"]
        if distance < 2:
            return (9, x["seq"], i)
        personal = (priorities or {}).get(i)
        if personal and personal["level"] <= 2:
            return (-1 if sum(personal["errors"].values()) >= 2 else 0, x["seq"], i)
        if personal and personal["level"] == 5 and personal["target"]:
            return (5, x["seq"], i)
        if (
            personal
            and personal["due"]
            and personal["due"] <= today().isoformat()
            and not personal["target"]
        ):
            return (1, x["seq"], i)
        if x["verdict"] == "improve" and errors[x["grammar"]] >= 2:
            rank = 0
        elif x["verdict"] in ("blank", "improve"):
            rank = 1
        elif not x["used"]:
            rank = 2
        else:
            # Successful unprompted retrieval across different contexts lengthens the interval.
            interval = min(32, 2 ** min(5, 1 + len(successes[x["phrase"]])))
            rank = 3 if distance >= interval else 5
        return (rank, x["seq"], i)

    fresh = [i for i in BOOK if i not in advance]
    choices = sorted(fresh, key=priority)
    # Do not duplicate the English sentence across books inside the same set.
    used = {BOOK[i]["en"] for i in queue[start : start + capacity(cycle) * 2]}
    reviews = []
    for i in choices:
        if len(advance) + len(reviews) >= 10:
            break
        if BOOK[i]["en"] in used:
            continue
        reviews.append(i)
        used.add(BOOK[i]["en"])
    ids = reviews + advance if cycle <= 3 else advance + reviews
    rows = [
        dict(
            id=i,
            number=n,
            review=i in reviews,
            answer="",
            missing=False,
            audio=None,
            speech=False,
            done=False,
            intent="",
        )
        for n, i in enumerate(ids, 1)
    ]
    return dict(
        seq=seq,
        cycle=cycle,
        round_no=num,
        start_at=start,
        created=today().isoformat(),
        completed=None,
        entries=js(rows),
        results=None,
        engine=None,
        revision=0,
    )


def deadlines(exam, compact=False):
    return [
        (exam - timedelta(days=n)).isoformat()
        for n in ([28, 21, 15, 8, 1] if compact else [29, 22, 15, 8, 1])
    ]


def schedule(cycle, offset, target, when, today_sets, compact=False):
    exam = date.fromisoformat(target)
    # Keep all cycles achievable if the student gets ahead or needs to catch up.
    if cycle > 5:
        return dict(
            left=0,
            today_goal=0,
            remaining=0,
            sets_left=0,
            deadline=(exam - timedelta(days=1)).isoformat(),
            days=(exam - when).days,
        )
    total = 0
    counts = []
    for r in range(cycle, max(5, cycle) + 1):
        count = ceil((N - (offset if r == cycle else 0)) / capacity(r))
        counts.append(count)
        total += count
    days = max(1, (exam - when).days)
    remaining = counts[0]
    cutoff = deadlines(exam, compact)
    deadline = date.fromisoformat(cutoff[cycle - 1])
    left = max(1, (deadline - when).days + 1)
    if cycle >= 2:
        left = min(7, left)
    if cycle == 1 and when > deadline:
        left = max(1, round(days * remaining / total))
    # Allocate the largest days first. A completed set reduces today's balance by one.
    start_budget = remaining + today_sets
    expected = ceil(start_budget / left)
    if cycle >= 2 and when <= date.fromisoformat(cutoff[cycle - 2]):
        expected = 0
    return dict(
        left=max(0, expected - today_sets),
        today_goal=expected,
        remaining=remaining,
        sets_left=total,
        deadline=deadline.isoformat(),
        days=(exam - when).days,
    )


def dashboard(con):
    ph = snapshot(con)
    hist = batches(con)
    cycle, offset, num = cursor(ph, hist)
    day = today()
    current = next((x for x in hist if not x["completed"]), None)
    day_done = [b for b in hist if b["completed"] == day.isoformat()]
    week = [day - timedelta(days=i) for i in range(6, -1, -1)]
    per = Counter(x["completed"] for x in hist)
    counts = [dict(day=d.isoformat(), count=per[d.isoformat()]) for d in week]
    exam = date.fromisoformat(ph["target"])
    end_of_first = next(
        (
            b["completed"]
            for b in hist
            if b["cycle"] == 1 and b["start_at"] + capacity(1) >= N and b["completed"]
        ),
        None,
    )
    # Preserve the agreed four-week plan when the first pass wraps up with 28 days left.
    compact = (
        resumes_history(ph)
        and (end_of_first or day.isoformat()) >= (exam - timedelta(days=28)).isoformat()
        and (cycle == 1 or bool(end_of_first))
    )
    plan = schedule(
        cycle,
        offset,
        ph["target"],
        day,
        sum(b["cycle"] == cycle for b in day_done),
        compact,
    )
    plan["deadlines"] = deadlines(exam, compact)
    history = [
        {
            k: b[k]
            for k in ("seq", "cycle", "round_no", "completed", "engine", "start_at")
        }
        for b in reversed(hist)
    ]
    from . import training

    training.augment_history(con, history, hist)
    weak = [a for b in day_done for a in reviewed(b) if needs_review(a)]
    return dict(
        demo=DEMO,
        imported=imported(),
        confirmed=ph["seed"] != "preview",
        baseline=ph["baseline"],
        target=ph["target"],
        date=day.isoformat(),
        cycle=cycle,
        offset=offset,
        number=num,
        next_seq=len(hist) + 1,
        active=pack(current) if current else None,
        history=history,
        week=counts,
        plan=plan,
        today_sets=len(day_done),
        weak_count=len({x["id"] for x in weak}),
        marked=[x["item"] for x in con.execute("select item from marks")],
        audio_count=sum(bool(a["audio"]) for b in day_done for a in entries(b)),
    )


def reference(row):
    """Conservative local comparison, never mark idiomatic alternatives as errors."""
    norm = lambda s: re.sub(
        r"[^a-z0-9가-힣]+", " ", s.lower().replace("’", "'")
    ).strip()
    blank = row["missing"] or not row["answer"].strip()
    same = norm(row["answer"]) == norm(row["en"]) and bool(norm(row["en"]))
    return dict(
        number=row["number"],
        verdict="blank" if blank else "correct" if same else "unrated",
        corrected="" if blank else row["answer"] if same else "",
        expanded=row["en"],
        good="교재 예문과 같은 문장을 말했어요." if same else "",
        reason="이 문장으로 시작해 보세요."
        if blank
        else "교재와 표현이 달라요. 자연스러운 대체 답변은 첨삭에서 확인해요."
        if not same
        else "",
        grammar="",
        reminder=row["phrase"],
        used=same,
        score=None,
    )


def needs_review(row):
    return not pending(row) and (row["verdict"] != "correct" or not row["used"])


def review(con, day, scope):
    hist = batches(con)
    all_rows = [a for b in hist if b["completed"] == day for a in reviewed(b)]
    if scope == "all":
        return all_rows
    # Include a successful retry alongside the first attempt that triggered review.
    keep = {a["id"] for a in all_rows if needs_review(a)}
    merged = {}
    for a in all_rows:
        key = a["id"]
        if key not in keep or pending(a):
            continue
        if key in merged:
            old = merged[key]
            a["previous"] = (
                old.get("previous")
                or old.get("speech_answer")
                or old["answer"]
                or "무응답"
            )
        merged[key] = a
    return sorted(merged.values(), key=lambda x: (x["seq"], x["number"]))
