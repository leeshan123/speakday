"""Keep independent local transcripts keyed by each immutable recording."""

import json
import re
from pathlib import Path
from threading import Lock

from . import voice
from .core import db, js

PRIMARY = ("small.en", "medium.en", "large-v3-turbo")
_decode = Lock()


def clean_candidates(data) -> dict[str, str]:
    if not isinstance(data, dict):
        return {}
    choices = {}
    for key in (*PRIMARY, "base.en"):
        if key == "base.en" and choices:
            break
        text = data.get(key)
        if isinstance(text, str) and text.strip() and len(text) <= 6000:
            choices[key] = text.strip()
    return choices


def cached(filename) -> dict[str, str]:
    if not isinstance(filename, str) or not re.fullmatch(
        r"[0-9a-f]{32}\.wav", filename
    ):
        return {}
    with db() as con:
        # Existing installations and the stand-alone exam router start without this cache.
        if not con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='speech_transcripts'"
        ).fetchone():
            return {}
        row = con.execute(
            "SELECT candidates FROM speech_transcripts WHERE audio=?", (filename,)
        ).fetchone()
    try:
        return clean_candidates(json.loads(row[0])) if row else {}
    except (ValueError, TypeError):
        return {}


def transcribe(path: Path):
    # Never keep a DB transaction open while a model is working.
    with _decode:
        choices = cached(path.name)
        if len(choices) < len(PRIMARY):
            fresh = clean_candidates(voice.transcribe_all(path.read_bytes()))
            if fresh:
                choices = clean_candidates({**choices, **fresh})
                with db() as con:
                    con.execute(
                        "CREATE TABLE IF NOT EXISTS speech_transcripts (audio TEXT PRIMARY KEY, candidates TEXT NOT NULL)"
                    )
                    con.execute(
                        "INSERT OR REPLACE INTO speech_transcripts VALUES(?,?)",
                        (path.name, js(choices)),
                    )
    text = next(iter(choices.values()), "")
    return {"text": text, "speech": bool(text), "candidates": choices}
