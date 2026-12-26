"""Audio-free grading checks. No real user files, accounts or inference."""

import json

import pytest

from server import tutor


def grade(answer, suggestion="", **changes):
    row = dict(number=1, speech=True, answer=answer, en="")
    result = dict(
        number=1,
        verdict="improve",
        corrected="",
        used=True,
        speech_suggestion=suggestion,
        score=None,
        grammar="어휘",
    )
    result.update(changes)
    return tutor.guard_speech([row], [result], "study")[0]


@pytest.mark.parametrize(
    ("heard", "proposed"),
    [
        ("I like to meat people.", "I like to meet people."),
        ("You can pay the fair here.", "You can pay the fare here."),
        ("I wait for the bust.", "I wait for the bus."),
        ("We sell I scream.", "We sell ice cream."),
        ("This store sells fresh food.", "This store sells fresh fruit."),
        ("They work in a brake room.", "They work in a break room."),
    ],
)
def test_phonetic_candidate_kept_separate(heard, proposed):
    got = grade(heard, proposed)
    assert got["speech_suggestion"] == proposed
    assert got["verdict"] == "unrated" and got["score"] is None
    assert not any(got[key] for key in ("corrected", "used", "good", "grammar"))
    assert "녹음" in got["reason"]


@pytest.mark.parametrize(
    ("heard", "proposed"),
    [
        ("I can saving time.", "I can save time."),
        ("She work at home.", "She works at home."),
        ("There are two book.", "There are two books."),
        ("They was here.", "They were here."),
        ("She eat lunch.", "She ate lunch."),
        ("The course starts in nine.", "The course starts at nine."),
        ("I like dogs.", "I like very small dogs."),
        ("The class starts at six.", "The class starts at twelve."),
        ("I like music.", "I like music!"),
        ("I like music.", "I prefer working in an office."),
        ("I would like a safe place.", ""),
    ],
)
def test_real_grammar_unrelated_rewrite_and_punctuation_are_not_recognition_errors(
    heard, proposed
):
    got = grade(heard, proposed, grammar="동사형", corrected=proposed)
    assert not got.get("speech_suggestion")
    assert got["verdict"] == "improve" and got["grammar"] == "동사형"


def test_speech_prompt_is_bound_to_confirmed_state_and_has_no_audio():
    row = dict(number=1, answer="I can safe time.", speech=True, audio="secret.wav")
    prompt = tutor.build_prompt([row])
    assert "secret.wav" not in prompt and "speech=true" in prompt
    data = json.loads(prompt.splitlines()[-1])
    assert data["items"][0]["speech"] is True
    schema = tutor.Batch.model_json_schema(mode="serialization")["$defs"]["Result"]
    assert set(schema["required"]) == set(schema["properties"])
    template = json.loads(prompt.splitlines()[-3])
    template["results"][0].update(
        verdict="improve", grammar="어휘", speech_suggestion="I can save time."
    )
    typed = dict(row, speech=False)
    with pytest.raises(ValueError, match="다른 문항"):
        tutor.parse_result(json.dumps(template), [typed])
    r = tutor.guard_speech([typed], template["results"], "study")[0]
    assert not r.get("speech_suggestion") and r["grammar"] == "어휘"


def test_repeat_check_normalizes_spoken_numbers_without_editing_transcript():
    from server.local_tutor import _cross_task_repeats

    rows = [
        dict(
            number=n,
            missing=False,
            recording_error=False,
            answer="It takes about " + value + " hours to get there.",
        )
        for n, value in [(1, "two"), (3, "two"), (5, "2")]
    ]
    assert _cross_task_repeats(rows) == {3, 5}
    assert rows[-1]["answer"] == "It takes about 2 hours to get there."


def test_reading_keeps_passage_with_or_without_a_sound_alike():
    row = dict(
        number=1,
        answer="Please right your name.",
        speech=True,
        context_ready=True,
        passage="Please write your name.",
    )
    result = dict(number=1, verdict="unrated", score=None, expanded=row["passage"])
    held = tutor.guard_speech([row], [result], "exam")[0]
    assert held["expanded"] == held["speech_suggestion"] == row["passage"]
    assert held["score"] is None and held["verdict"] == "unrated"
    row["context_ready"] = False
    assert not tutor.guard_speech([row], [result], "exam")[0].get("speech_suggestion")
