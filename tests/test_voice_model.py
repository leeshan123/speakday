"""Model choice and fallback with tiny local fixtures. No recordings or network."""

import hashlib
import wave
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi import HTTPException


def _wav(amplitude=500):
    buffer = BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(amplitude.to_bytes(2, "little") * 1600)
    return buffer.getvalue()


@pytest.fixture
def voice(tmp_path, monkeypatch):
    monkeypatch.setenv("TOEIC_HOME", str(tmp_path))
    from server import voice

    monkeypatch.setattr(voice, "ROOT", tmp_path)
    monkeypatch.setattr(voice, "_engines", {})
    monkeypatch.setattr(voice, "_retry_after", {})
    (tmp_path / "models").mkdir()
    models = []
    for name in ("small.en", "base.en"):
        content = name.encode()
        models.append((name, len(content), hashlib.sha256(content).hexdigest()))
        (tmp_path / "models" / f"ggml-{name}.bin").write_bytes(content)
    monkeypatch.setattr(voice, "_MODELS", models)
    return voice


def _transcribe(samples, **options):
    assert len(samples) == 1600 and options == {"language": "en"}
    return [SimpleNamespace(text=" She go "), SimpleNamespace(text="to school. ")]


@pytest.mark.parametrize(
    "case", ["ok", "missing", "corrupt", "exception", "no_context"]
)
def test_model_selection_and_unaltered_transcript(voice, monkeypatch, case):
    small = voice.ROOT / "models/ggml-small.en.bin"
    assert voice.model_name() == "small.en"
    if case == "missing":
        small.unlink()
    if case == "corrupt":
        small.write_bytes(b"x" * len(b"small.en"))
    opened = []

    def load(path):
        opened.append(path)
        if path == small:
            if case == "exception":
                raise MemoryError()
            if case == "no_context":
                return SimpleNamespace(_ctx=None)
        return SimpleNamespace(transcribe=_transcribe)

    monkeypatch.setattr(voice, "_open", load)
    assert voice.transcribe(_wav()) == "She go to school."
    assert voice.model_name() == ("small.en" if case == "ok" else "base.en")
    assert voice.transcribe(_wav()) == "She go to school."
    assert len(opened) == (2 if case in {"exception", "no_context"} else 1)
    assert (small in opened) == (case not in {"missing", "corrupt"})


def test_silence_and_no_model(voice, monkeypatch):
    monkeypatch.setattr(voice, "_open", lambda _: pytest.fail("unexpected native model"))
    assert voice.transcribe(_wav(0)) == ""
    monkeypatch.setattr(voice, "_MODELS", [])
    assert voice.model_name() == ""
    with pytest.raises(HTTPException) as exc:
        voice.transcribe(_wav())
    assert exc.value.status_code == 503


def test_no_active_model_if_both_fail_initialization(voice, monkeypatch):
    monkeypatch.setattr(voice, "_open", lambda path: None)
    with pytest.raises(HTTPException):
        voice.transcribe(_wav())
    assert voice.model_name() == ""


@pytest.fixture
def ensemble(voice, monkeypatch):
    models = list(voice._MODELS)
    for name in ("medium.en", "large-v3-turbo"):
        content = name.encode()
        models.insert(-1, (name, len(content), hashlib.sha256(content).hexdigest()))
        (voice.ROOT / "models" / f"ggml-{name}.bin").write_bytes(content)
    monkeypatch.setattr(voice, "_MODELS", models)
    return voice


PRIMARY = ["small.en", "medium.en", "large-v3-turbo"]


def test_same_pcm_english_cpu_and_model_reuse(ensemble, monkeypatch):
    from pywhispercpp import model

    loaded, seen = [], []

    def stub(path, **config):
        name = next(k for k in PRIMARY if path.endswith(k + ".bin"))
        loaded.append(name)
        assert config["language"] == "en" and config["n_threads"] == 4
        assert config["context_params"]["use_gpu"] is False
        assert config["no_context"] and not config.get("initial_prompt")

        def transcribe(samples, **options):
            seen.append((name, samples.tobytes()))
            return _transcribe(samples, **options)

        return SimpleNamespace(transcribe=transcribe)

    # Exercise the production Model constructor, without loading native weights.
    monkeypatch.setattr(model, "Model", stub)
    assert ensemble.model_names() == PRIMARY
    assert ensemble.model_name() == PRIMARY[0]
    assert ensemble.transcribe_all(_wav(0)) == {}
    assert not loaded
    for _ in range(2):
        assert ensemble.transcribe_all(_wav()) == dict.fromkeys(PRIMARY, "She go to school.")
    assert loaded == PRIMARY
    assert [name for name, samples in seen] == PRIMARY * 2
    assert len({samples for name, samples in seen}) == 1
    assert ensemble.transcribe(_wav()) == "She go to school."
    assert len(seen) == 7


@pytest.mark.parametrize("problem", ["missing", "invalid", "load", "recognition", "blank"])
def test_one_model_problem_does_not_discard_others(ensemble, monkeypatch, problem):
    target = ensemble.ROOT / "models/ggml-medium.en.bin"
    if problem == "missing":
        target.unlink()
    if problem == "invalid":
        target.write_bytes(b"x" * len(b"medium.en"))

    def open_stub(path):
        if path == target:
            if problem == "load":
                raise MemoryError()
            if problem == "recognition":
                def broken(*args, **kwargs):
                    raise RuntimeError("decoder error")
                return SimpleNamespace(transcribe=broken)
            if problem == "blank":
                return SimpleNamespace(transcribe=lambda *args, **kwargs: [])
            pytest.fail("unverified model")
        assert "base.en" not in path.name
        return SimpleNamespace(transcribe=_transcribe)

    monkeypatch.setattr(ensemble, "_open", open_stub)
    assert list(ensemble.transcribe_all(_wav())) == [PRIMARY[0], PRIMARY[2]]
    assert ensemble.model_names() == (PRIMARY if problem == "blank" else [PRIMARY[0], PRIMARY[2]])


def test_base_only_when_all_primary_models_fail_and_retry_later(ensemble, monkeypatch):
    now = [500.0]
    monkeypatch.setattr(ensemble, "time", SimpleNamespace(monotonic=lambda: now[0]))

    def open_stub(path):
        if "base.en" not in path.name and now[0] < 560:
            raise MemoryError()
        return SimpleNamespace(transcribe=_transcribe)

    monkeypatch.setattr(ensemble, "_open", open_stub)
    assert ensemble.transcribe_all(_wav()) == {"base.en": "She go to school."}
    assert ensemble.model_names() == ["base.en"]
    now[0] += 61
    assert list(ensemble.transcribe_all(_wav())) == PRIMARY
    assert ensemble.model_names() == PRIMARY


def test_blank_results_do_not_trigger_base_model(ensemble, monkeypatch):
    def open_stub(path):
        assert "base.en" not in path.name
        return SimpleNamespace(transcribe=lambda *a, **kw: [])

    monkeypatch.setattr(ensemble, "_open", open_stub)
    assert ensemble.transcribe_all(_wav()) == {}
    assert list(ensemble._engines) == PRIMARY
    monkeypatch.setattr(ensemble, "_MODELS", [])
    assert ensemble.transcribe_all(_wav()) == {}
    assert ensemble.model_names() == []


def test_concurrent_batches_are_serialized(ensemble, monkeypatch):
    import time
    from concurrent.futures import ThreadPoolExecutor

    seen = []

    def transcribe(samples, **options):
        seen.append(samples[0])
        time.sleep(0.003)
        return _transcribe(samples, **options)

    monkeypatch.setattr(ensemble, "_open", lambda _: SimpleNamespace(transcribe=transcribe))
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(ensemble.transcribe_all, [_wav(500), _wav(800), _wav(900)]))
    assert all(list(result) == PRIMARY for result in results)
    assert len(set(seen)) == 3
    assert all(len(set(seen[i:i+3])) == 1 for i in (0, 3, 6))
