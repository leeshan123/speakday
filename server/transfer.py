"""Curated speaking situations, indexed by stable textbook entry ID."""

import json
from functools import lru_cache
from pathlib import Path

from . import demo


@lru_cache(maxsize=1)
def _situations():
    if demo.DEMO:
        return demo.example_prompts()
    source = Path(__file__).resolve().parents[1] / "data" / "transfer.json"
    return json.loads(source.read_text(encoding="utf-8"))


def prompt(item_id: int, cycle: int) -> str:
    """Use the guided situation through cycle four and the open one from five."""
    if type(item_id) is not int or type(cycle) is not int or cycle < 1:
        raise ValueError("교재 번호와 회독을 확인해 주세요.")
    pair = _situations().get(str(item_id))
    if pair is None:
        raise ValueError("해당 교재 번호의 응용 문제가 없습니다.")
    return pair[1 if cycle >= 5 else 0]
