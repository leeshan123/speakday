"""Optional history imported from local study materials."""

import json
from collections import Counter

from .core import BOOK, DEMO, ROOT


def _private(name, default):
    path = ROOT / "data" / name
    if DEMO or not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


_SETTINGS = _private("personal.json", {})
TARGET_DATE = _SETTINGS.get("target")
TIPS = {int(i): text for i, text in _SETTINGS.get("tips", {}).items()}


def previous():
    queue = {}
    for x in _private("previous.json", []):
        i = x["id"]
        if i not in BOOK or i in queue or x["due"] != x["last"] + 2:
            raise ValueError("이전 오답 ID를 확인하세요.")
        if any(x[k] != BOOK[i][k] for k in ("book", "page", "row")):
            raise ValueError("기존 교재와 연결되지 않는 오답이 있습니다.")
        queue[i] = x
    return queue


QUEUE = previous()
BASELINE = _SETTINGS.get("baseline", max(QUEUE, default=0))
SET_START = _SETTINGS.get(
    "set_start", max((x["last"] for x in QUEUE.values()), default=0)
)
if not max(QUEUE, default=0) <= BASELINE <= len(BOOK) or SET_START < 0:
    raise ValueError("이전 교재의 진도와 마지막 세트 번호를 확인하세요.")


def imported():
    return dict(baseline=BASELINE, set_start=SET_START, errors=len(QUEUE))


def resumes_history(profile):
    return BASELINE > 0 and profile["baseline"] >= BASELINE


def count_notes():
    return Counter(n for q in QUEUE.values() for n in q["note"].split("·"))


def archive():
    rows = []
    for index, x in enumerate(QUEUE.values()):
        item = BOOK[x["id"]]
        rows.append(
            {
                **item,
                "number": index % 10 + 1,
                "set_no": index // 10 + 1,
                "round": 1,
                "verdict": "improve",
                "used": False,
                "score": None,
                "missing": False,
                "seq": -(index // 10 + 1),
                "answer": "",
                "reason": x["note"],
                "hinted": True,
                "grammar": x["note"],
                "legacy": x["last"],
                "corrected": "",
                "expanded": "",
                "good": "",
                "reminder": TIPS.get(item["id"], ""),
            }
        )
    return rows
