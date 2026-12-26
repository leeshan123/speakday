"""Local-only PCM input and Whisper speech recognition. No automatic model downloads."""

import hashlib
import threading
import time
import uuid
import wave
from functools import lru_cache
from io import BytesIO

import numpy as np
from fastapi import HTTPException

from .core import DATA, ROOT

_MODELS = (
    (
        "small.en",
        487614201,
        "c6138d6d58ecc8322097e0f987c32f1be8bb0a18532a3f88f734d1bbf9c41e5d",
    ),
    (
        "medium.en",
        1533774781,
        "cc37e93478338ec7700281a7ac30a10128929eb8f427dda2e865faa8f6da4356",
    ),
    (
        "large-v3-turbo",
        1624555275,
        "1fc70f774d38eb169993ac391eea357ef47c88757ef72ee5943879b7e8e2bc69",
    ),
    (
        "base.en",
        147964211,
        "a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002",
    ),
)
_engines = {}
_retry_after = {}
_lock = threading.Lock()
LIMIT = 16_000 * 2 * 150 + 1024


@lru_cache(maxsize=4)
def _digest(path, inode, modified, changed):
    # Re-read only on replacement or change. Never copy a whole model into Python RAM.
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _installed():
    for name, size, digest in _MODELS:
        path = ROOT / "models" / f"ggml-{name}.bin"
        try:
            info = path.stat()
            if (
                info.st_size == size
                and path.is_file()
                and _digest(path, info.st_ino, info.st_mtime_ns, info.st_ctime_ns)
                == digest
            ):
                yield name, path
        except OSError:
            continue


def _available():
    now = time.monotonic()
    for name, path in _installed():
        if now >= _retry_after.get(name, 0):
            yield name, path


def model_names() -> list[str]:
    """Report verified primary models in display order. Base is a last resort."""
    with _lock:
        names = [name for name, _ in _available()]
    return [name for name in names if name != "base.en"] or names


def model_name() -> str:
    return next(iter(model_names()), "")


def _open(path):
    from pywhispercpp.model import Model

    return Model(
        str(path),
        language="en",
        print_progress=False,
        print_realtime=False,
        no_context=True,
        print_timestamps=False,
        n_threads=4,
        context_params={"use_gpu": False},
        redirect_whispercpp_logs_to=None,
    )


def decode(raw):
    try:
        with wave.open(BytesIO(raw)) as f:
            if (
                f.getnchannels() != 1
                or f.getframerate() != 16_000
                or f.getsampwidth() != 2
            ):
                raise ValueError()
            samples = (
                np.frombuffer(f.readframes(16_000 * 151), dtype="<i2").astype(
                    np.float32
                )
                / 32768
            )
            if not 800 <= len(samples) <= 16_000 * 150:
                raise ValueError()
            return samples
    except (ValueError, wave.Error, EOFError):
        raise HTTPException(
            422,
            "녹음 형식을 확인해 주세요. 150초 이내의 16 kHz 모노 WAV를 사용해 주세요.",
        )


def save(raw):
    decode(raw)
    name = f"{uuid.uuid4().hex}.wav"
    (DATA / "audio" / name).write_bytes(raw)
    return name


def _recognize(raw, *, first_only):
    data = decode(raw)
    if np.abs(data).max() < 0.004:
        return {}
    results = {}
    processed = False
    # Each native model owns mutable decoding state. Run the whole set serially.
    with _lock:
        for name, path in _available():
            if name == "base.en" and processed:
                break
            try:
                if name not in _engines:
                    engine = _open(path)
                    if engine is None or getattr(engine, "_ctx", True) is None:
                        raise RuntimeError("음성 모델을 초기화하지 못했습니다.")
                    _engines[name] = engine
                segments = _engines[name].transcribe(data, language="en")
                text = " ".join(s.text.strip() for s in segments).strip()
            except Exception:
                # Keep other candidates, and don't repeatedly load a failing model
                # for every question in an exam. A later request can try again.
                _engines.pop(name, None)
                _retry_after[name] = time.monotonic() + 60
                continue
            processed = True
            if text:
                results[name] = text
            if first_only:
                break
    if first_only and not processed:
        raise HTTPException(
            503, "Mac 음성 모델을 열 수 없어요. 녹음을 듣고 직접 입력해 주세요."
        )
    return results


def transcribe_all(raw) -> dict[str, str]:
    """Independently transcribe the same samples, without textbook hints or edits."""
    return _recognize(raw, first_only=False)


def transcribe(raw) -> str:
    """Compatibility path for callers that need only one transcript."""
    return next(iter(_recognize(raw, first_only=True).values()), "")
