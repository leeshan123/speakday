"""Check small, sound-alike edits to unconfirmed microphone transcripts locally."""

import re
from functools import lru_cache
from itertools import product

import cmudict

from .recognition import clean_candidates

_WORD = re.compile(r"\w+(?:['’]\w+)*")
_VOICE_PAIRS = ({"B", "P"}, {"D", "T"}, {"G", "K"}, {"V", "F"}, {"Z", "S"})
_MODAL_SAFE = re.compile(
    r"\b(?:can|could|will|would|should|may|might|must)\s+(safe)"
    r"(?=\s+(?:(?:my|our|some|more|your|a lot of)\s+)?(?:time|money|energy|space)\b)",
    re.IGNORECASE,
)


@lru_cache(maxsize=1)
def _dictionary():
    return cmudict.dict()


def _phones(words):
    choices = [_dictionary().get(word, ()) for word in words]
    for variant in product(*choices):
        yield tuple(p.rstrip("012") for word in variant for p in word)


def _sounds_close(a, b, explicit):
    if a == b:
        return True
    # Only a contextual suggestion can justify a short omission in a longer word.
    if len(a) != len(b):
        if not explicit or abs(len(a) - len(b)) != 1 or min(len(a), len(b)) < 3:
            return False
        short, long = sorted((a, b), key=len)
        for i in range(len(long)):
            trimmed = long[:i] + long[i + 1 :]
            changes = [{x, y} for x, y in zip(trimmed, short) if x != y]
            if not changes or (len(changes) == 1 and changes[0] in _VOICE_PAIRS):
                return True
        return False
    different = sum(x != y for x, y in zip(a, b))
    return len(a) >= 3 and (
        different == 1 or (explicit and len(a) >= 4 and different == 2)
    )


def _inflection(left, right):
    short, long = sorted((left, right), key=len)
    if long in (
        short + "s",
        short + "es",
        short + "ed",
        short + "d",
        short + "'s",
        short + "ing",
        short.removesuffix("e") + "ing",
    ):
        return True
    if short.endswith("y") and long in (short[:-1] + "ies", short[:-1] + "ied"):
        return True
    return any(
        {short, long} <= group
        for group in (
            {"am", "is", "are", "was", "were", "be", "been"},
            {"has", "have", "had"},
            {"do", "does", "did"},
            {"a", "an", "the"},
            {"can", "can't", "cannot"},
            {"in", "on", "at", "to", "of", "by", "for", "from", "with"},
        )
    )


def _change(answer, candidate, explicit):
    """Accept one local substitution, never a rewritten answer or added facts."""

    def words(text):
        return [m.group().lower().replace("’", "'") for m in _WORD.finditer(text)]

    a, b = words(answer), words(candidate)
    start = 0
    while start < min(len(a), len(b)) and a[start] == b[start]:
        start += 1
    end_a, end_b = len(a), len(b)
    while end_a > start and end_b > start and a[end_a - 1] == b[end_b - 1]:
        end_a -= 1
        end_b -= 1
    left, right = a[start:end_a], b[start:end_b]
    if not (1 <= len(left) <= 2 and 1 <= len(right) <= 2):
        return None
    if len(left) == len(right) == 1 and _inflection(left[0], right[0]):
        return None
    if any(
        _sounds_close(x, y, explicit) for x in _phones(left) for y in _phones(right)
    ):
        return " ".join(left), " ".join(right)
    return None


def _candidate(row, grade, mode):
    answer = row.get("answer", "").strip()
    if (
        not row.get("speech")
        or not answer
        or row.get("missing")
        or row.get("recording_error")
        or grade.get("verdict") == "blank"
    ):
        return None
    if mode == "exam" and not row.get("context_ready"):
        return None
    # A correction alone isn't evidence. Check the sound and limit edits to the
    # questionable words. Do not use unrelated reference sentences from an exam.
    candidates = [(grade.get("speech_suggestion"), True)]
    if mode == "exam" and row["number"] <= 2:
        # Reading practice already withholds scores. Compare only to a known
        # passage, never to the example for a different question.
        candidates = [(row.get("passage"), False)]
    match = _MODAL_SAFE.search(answer)
    if match and not (mode == "exam" and row["number"] <= 2):
        candidates.append(
            (answer[: match.start(1)] + "save" + answer[match.end(1) :], False)
        )
    if grade.get("verdict") == "improve" and grade.get("grammar") in (
        "어휘",
        "철자",
        "",
    ):
        candidates.append((grade.get("corrected"), False))
    if (
        mode in ("study", "handwriting")
        and grade.get("verdict") != "correct"
        and not grade.get("grammar")
    ):
        candidates.append((row.get("en"), False))
    for candidate, explicit in candidates:
        if not candidate or not isinstance(candidate, str):
            continue
        edit = _change(answer, candidate, explicit)
        if edit:
            before, after = edit
            return (
                candidate,
                f"‘{before}’ 부분에서 ‘{after}’라고 말했을 수 있어요. 녹음을 다시 들어 보세요.",
            )
    return None


def pending(row):
    return bool(row.get("speech_hold") or row.get("speech_suggestion"))


def previous_answer(row):
    """A disputed draft is not evidence of a previous English mistake."""
    if row.get("missing") or pending(row):
        return ""
    return row.get("speech_answer") or row.get("answer", "")


def _words(text):
    return _WORD.findall(text.casefold().replace("’", "'"))


def guard_speech(rows, results, mode):
    """Bind a decision to an actual transcript, never a generated rewrite."""
    by_number = {row["number"]: row for row in rows}
    checked = []
    for result in results:
        row = by_number[result["number"]]
        grade = dict(result)
        for key in (
            "speech_answer",
            "speech_source",
            "speech_reason",
            "speech_hold",
            "speech_suggestion",
        ):
            grade.pop(key, None)
        checked.append(grade)
        if (
            not row.get("speech")
            or not row.get("answer", "").strip()
            or row.get("missing")
            or row.get("recording_error")
            or grade.get("verdict") == "blank"
        ):
            continue
        choices = clean_candidates(row.get("candidates"))
        hold = bool(result.get("speech_hold"))
        explanation = (result.get("speech_reason") or "").strip()
        if choices:
            source = result.get("speech_source")
            # An older grader can only be trusted with the draft if all texts agree.
            unanimous = all(
                _words(t) == _words(row["answer"]) for t in choices.values()
            )
            if not source and unanimous:
                source = next(iter(choices))
            if source not in choices or (not explanation and not unanimous):
                hold = True
                if source:
                    explanation = ""
            if source in choices:
                row = dict(row, answer=choices[source])
            if not hold:
                grade.update(
                    speech_source=source,
                    speech_answer=row["answer"],
                    speech_reason=explanation or "입력한 초안과 인식 결과가 일치해요.",
                )
        candidate = (
            _candidate(row, result, mode)
            if not hold
            or not choices
            or (
                result.get("speech_source") in choices
                and result.get("speech_suggestion")
            )
            else None
        )
        if not hold and not candidate:
            continue
        reason = (
            explanation
            or "어떤 문장을 말했는지 판단하기 어려워요. 녹음을 듣고 답변을 확인해 주세요."
        )
        if candidate:
            grade["speech_suggestion"], reason = candidate
        for key in ("speech_source", "speech_answer", "speech_reason"):
            grade.pop(key, None)
        grade.update(
            speech_hold=True,
            reason=reason,
            verdict="unrated",
            score=None,
            grammar="",
            used=False,
            good="",
            corrected="",
            reminder="",
        )
        if mode != "rewrite" and not (mode == "exam" and row["number"] <= 2):
            grade["expanded"] = ""
    return checked
