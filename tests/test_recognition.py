"""Candidate isolation, offline retries and grading without a real account."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from server import core, recognition, tutor, voice

OPTIONS = {
    "small.en": "I can safe time.",
    "medium.en": "I can save time.",
    "large-v3-turbo": "I can save some time.",
}
ROW = dict(number=1, answer=OPTIONS["small.en"], speech=True, candidates=OPTIONS)
RESULT = dict(
    number=1,
    verdict="improve",
    grammar="어휘",
    score=2,
    used=True,
    corrected="I can save time.",
    speech_answer="fabricated text",
)


def test_partial_recovery_and_concurrent_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path)
    a = tmp_path / ("a" * 32 + ".wav")
    b = tmp_path / ("b" * 32 + ".wav")
    a.write_bytes(b"original")
    b.write_bytes(b"other")
    calls = []

    def run(raw):
        calls.append(raw)
        if raw == b"other":
            return {}
        if len(calls) == 1:
            return {
                "small.en": OPTIONS["small.en"],
                "file": "hidden.wav",
                "medium.en": " ",
            }
        return {
            "medium.en": OPTIONS["medium.en"],
            "large-v3-turbo": OPTIONS["large-v3-turbo"],
            "base.en": "ignore",
        }

    monkeypatch.setattr(voice, "transcribe_all", run)
    assert recognition.cached(a.name) == {} and not calls
    assert recognition.transcribe(a)["candidates"] == {"small.en": OPTIONS["small.en"]}
    with ThreadPoolExecutor(3) as pool:
        for result in pool.map(recognition.transcribe, [a] * 3):
            assert result == dict(
                text=OPTIONS["small.en"], speech=True, candidates=OPTIONS
            )
    assert calls == [b"original"] * 2
    assert recognition.cached(a.name) == OPTIONS
    assert recognition.cached("../" + a.name) == {}
    assert recognition.transcribe(b) == dict(text="", speech=False, candidates={})
    assert a.read_bytes() == b"original" and recognition.cached(b.name) == {}


@pytest.mark.parametrize(
    "patch",
    [
        dict(speech=False),
        dict(missing=True),
        dict(answer=""),
        dict(recording_error=True),
    ],
)
def test_ineligible_rows_strip_candidates_and_ignore_fake_choice(patch):
    row = dict(ROW, **patch)
    data = json.loads(tutor.build_prompt([row]).splitlines()[-1])
    assert "candidates" not in data["items"][0]
    grade = dict(
        RESULT, speech_source="medium.en", speech_hold=True, speech_reason="근거"
    )
    checked = tutor.guard_speech([row], [grade], "study")[0]
    assert not any(k.startswith("speech_") for k in checked)


@pytest.mark.parametrize(
    "patch",
    [
        dict(speech_source="invented", speech_reason="정답과 일치"),
        dict(speech_source="medium.en", speech_reason=""),
        dict(speech_source="", speech_reason="의미가 달라요.", speech_hold=True),
        dict(
            speech_source="medium.en",
            speech_hold=True,
            speech_reason="다시 확인해 주세요.",
        ),
        {},
    ],
)
def test_uncertain_or_invalid_choice_cannot_score(patch):
    row = dict(ROW, number=5, context_ready=True)
    grade = dict(RESULT, number=5, **patch)
    out = tutor.guard_speech([row], [grade], "exam")[0]
    assert out["speech_hold"] and out["verdict"] == "unrated" and out["score"] is None
    assert not any(
        out.get(k)
        for k in ("used", "corrected", "grammar", "speech_source", "speech_answer")
    )
    assert row["answer"] == OPTIONS["small.en"]


def test_prompt_and_batch_are_bound_to_an_allowlist_of_exact_transcripts():
    row = dict(
        ROW,
        candidates={**OPTIONS, "path": "hidden.wav", "base.en": "hidden", "other": 99},
    )
    prompt = tutor.build_prompt([row])
    assert "hidden" not in prompt
    assert json.loads(prompt.splitlines()[-1])["items"][0]["candidates"] == OPTIONS
    response = json.loads(prompt.splitlines()[-3])
    response["results"][0].update(
        speech_source="medium.en", speech_reason="시간 절약을 나타내는 동사예요."
    )
    reply = json.dumps(response)
    grade = tutor.parse_result(reply, [row])
    checked = tutor.guard_speech([row], grade, "study")[0]
    assert (
        checked["speech_answer"] == OPTIONS["medium.en"]
        and checked["verdict"] == "correct"
    )
    assert row["answer"] == OPTIONS["small.en"]
    with pytest.raises(ValueError, match="다른 문항"):
        tutor.parse_result(reply, [dict(row, candidates={"small.en": row["answer"]})])


def test_prior_review_uses_confirmed_or_chosen_text_only():
    from server.speech import previous_answer

    assert previous_answer(ROW) == ROW["answer"]
    assert (
        previous_answer(dict(ROW, speech_answer=OPTIONS["medium.en"]))
        == OPTIONS["medium.en"]
    )
    for patch in (
        dict(missing=True),
        dict(speech_suggestion="guess"),
        dict(speech_hold=True),
    ):
        assert previous_answer(dict(ROW, **patch)) == ""
