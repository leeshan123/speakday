"""Paired daily PDFs and local, opt-in transcription. No database or grading calls."""

import base64
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unicodedata
from collections import Counter
from datetime import date
from itertools import groupby
from pathlib import Path

import pymupdf
from PIL import Image
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas


# The isolated PDF rasterizer also runs this file as a standalone script.
def speech_pending(row):
    return bool(row.get("speech_hold") or row.get("speech_suggestion"))


ROOT = Path(__file__).resolve().parents[1]
MAX_PDF_BYTES = 32 * 1024 * 1024
MAX_OCR_ROWS = 500
WIDTH, HEIGHT = 595, 842
LEFT, RIGHT = 36, WIDTH - 36
PER_PAGE, START, PITCH = 5, 106, 135
# The same constants drive the rendered paper and every answer crop.
BOX_LEFT, BOX_RIGHT, BOX_TOP, BOX_BOTTOM = LEFT + 2, RIGHT - 2, 33, 126
BAR_X, BAR_Y, BAR_H = 201, 804, 9
INK, TEAL, GRAY, LINE = "#152E37", "#00715F", "#506771", "#CCDCD9"
MINT, TINT, RUST = "#DEF4EC", "#F2F8F6", "#A0441C"
FONT = "SpeakDayGothic"
_LOCK = threading.Lock()
_OCR_LOCK = threading.Lock()
VERDICTS = {
    "correct": "정답",
    "improve": "다시 연습",
    "blank": "무응답",
    "unrated": "확인 대기",
}


class _InvalidPaper(ValueError):
    """A user-facing validation failure, separate from PDF parser errors."""


def _fonts():
    if FONT not in pdfmetrics.getRegisteredFontNames():
        # Embed just the used glyphs. Offline PDF viewers need no Korean font pack.
        buf = pymupdf.Font("korea").buffer
        pdfmetrics.registerFont(TTFont(FONT, io.BytesIO(buf)))


def _text(s):
    return " ".join(unicodedata.normalize("NFC", str(s or "")).split())


def _runs(s, bold=False):
    for latin, chars in groupby(s, lambda c: ord(c) <= 255):
        yield (
            ("Helvetica-Bold" if bold else "Helvetica") if latin else FONT,
            "".join(chars),
        )


def _width(s, size, bold=False):
    return sum(pdfmetrics.stringWidth(t, f, size) for f, t in _runs(s, bold))


def _wrap(s, size, limit, bold=False):
    line = ""
    for word in _text(s).split():
        if line and _width(line + " " + word, size, bold) > limit:
            yield line
            line = ""
        if _width(word, size, bold) > limit:
            for c in word:
                if _width(line + c, size, bold) > limit:
                    yield line
                    line = ""
                line += c
        else:
            line = (line + " " + word).strip()
    if line:
        yield line


def _put(c, x, y, s, size=10, color=INK, bold=False, align="left", limit=None):
    """Use top-origin baselines throughout. Korean runs get a light synthetic bold."""
    s = _text(s)
    if limit:
        size = min(size, size * limit / max(1, _width(s, size, bold)))
    if align != "left":
        x -= _width(s, size, bold) / (2 if align == "center" else 1)
    c.setFillColor(color)
    c.setStrokeColor(color)
    for face, part in _runs(s, bold):
        c.setFont(face, size)
        if face == FONT and bold:
            c.setLineWidth(size * 0.030)
            c.drawString(x, HEIGHT - y, part, mode=2)
        else:
            c.drawString(x, HEIGHT - y, part)
        x += pdfmetrics.stringWidth(part, face, size)


def _box(c, x, y, w, h, color, radius=0):
    c.setFillColor(color)
    c.roundRect(x, HEIGHT - y - h, w, h, radius, stroke=0, fill=1)


def _rule(c, y, x=LEFT, end=RIGHT, color=LINE, weight=0.65):
    c.setLineWidth(weight)
    c.setStrokeColor(color)
    c.line(x, HEIGHT - y, end, HEIGHT - y)


def _header(c, day, scope, solutions, count, progress):
    for i, h in enumerate((8, 17, 24, 13, 6)):
        _box(c, LEFT + i * 5, 38 - h / 2, 3, h, TEAL, 1.5)
    _put(c, LEFT + 31, 42, "말하기 복습", 11, TEAL, True)
    _put(c, RIGHT, 42, day.replace("-", ".  "), 11, INK, True, "right")
    title = {"weak": "취약 문장", "all": "전체 문제", "archive": "기존 오답"}[scope]
    _put(
        c,
        LEFT,
        79,
        title + ("   /   정답과 해설" if solutions else "   /   영작 연습지"),
        20,
        INK,
        True,
    )
    _put(
        c,
        RIGHT,
        76,
        f"{count}문항   ·   {progress}" if progress else f"{count}문항",
        10,
        GRAY,
        False,
        "right",
        255,
    )
    _rule(c, 96, color=INK, weight=1.3)


def _footer(c, page, code=None):
    _rule(c, 789)
    _put(
        c,
        LEFT,
        812,
        "각 칸에 영어로 써 보세요."
        if code
        else "다른 표현도 뜻과 문법이 맞으면 정답입니다.",
        9,
        GRAY,
    )
    if code:
        # This remains readable after annotation apps flatten the PDF to images.
        for bit, value in enumerate(code):
            if value == "1":
                c.setFillColor(INK)
                c.rect(
                    BAR_X + 2 * bit, HEIGHT - BAR_Y - BAR_H, 2, BAR_H, fill=1, stroke=0
                )
    _put(c, RIGHT, 812, f"{page:02d} 쪽", 10, INK, True, "right")
    c.showPage()


def _page_codes(rows, day, scope):
    positions = [[r["id"], r["round"], r["set_no"], r["number"], r["ko"]] for r in rows]
    payload = json.dumps(
        ["paper-v1", day, scope, positions], ensure_ascii=False
    ).encode()
    identity = hashlib.sha256(payload).digest()
    for i in range(0, len(rows), PER_PAGE):
        key = hashlib.sha256(identity + str(i).encode()).digest()[:10]
        yield "11010010" + "".join(f"{byte:08b}" for byte in key) + "01001011"


def _worksheet(c, rows, day, scope, progress):
    for index, code in enumerate(_page_codes(rows, day, scope)):
        _header(c, day, scope, False, len(rows), progress)
        for slot, r in enumerate(rows[index * PER_PAGE : (index + 1) * PER_PAGE]):
            y = START + slot * PITCH
            if slot:
                _rule(c, y - 1)
            _box(c, LEFT, y + 5, 26, 23, MINT, 6)
            _put(c, LEFT + 13, y + 20, f"{r['number']:02d}", 11, TEAL, True, "center")
            _put(c, LEFT + 36, y + 21, r["ko"], 12.5, INK, True, limit=393)
            _put(
                c,
                RIGHT,
                y + 20,
                (
                    f"복습 {r['set_no']}세트"
                    if r.get("legacy")
                    else f"{r['round']}회독 · {r['set_no']}세트"
                ),
                9,
                GRAY,
                False,
                "right",
                82,
            )
            for offset in (62, 91, 120):
                _rule(c, y + offset, color="#DDE7E6", weight=0.5)
        _footer(c, index + 1, code)


def _details(row):
    """Yield labels, values and emphasis. Never attribute a sample to a silent learner."""
    if row.get("legacy"):
        yield "교재 원문", row["en"], True
        yield "이전 학습", f"{row['legacy']}세트에서 다시 보기로 한 내용", False
        yield "확인할 점", row["reason"], False
        yield "핵심 표현", row["phrase"], False
        if row["reminder"]:
            yield "활용 방법", row["reminder"], False
        yield "출처", f"{row['book']}  ·  {row['page']}쪽 {row['row']}행", False
        return
    v = row["verdict"]
    corrected = _text(row.get("corrected"))
    previous = _text(row.get("previous"))
    draft = _text(row.get("answer"))
    answer = _text(row.get("speech_answer")) or draft
    absent = v == "blank" or row.get("missing") or not answer
    if corrected and not absent and corrected != row["en"]:
        yield (
            ("잘 쓴 답" if v == "correct" and corrected == answer else "다듬은 답"),
            corrected,
            True,
        )
    else:
        yield "교재 원문", row["en"], True
    if previous:
        yield "처음 쓴 답", previous, False
    fallback = "확인 대기" if v == "unrated" else "무응답"
    yield (
        ("다시 쓴 답" if previous else "내 답변"),
        (fallback if absent else answer),
        False,
    )
    if row.get("speech_answer"):
        if draft != answer:
            yield "인식 초안", draft, False
        yield "채점 기준", f"{row['speech_source']} · {row['speech_reason']}", False
    if corrected and not absent and corrected != row["en"]:
        yield "교재 원문", row["en"], False
    if not absent and row.get("good"):
        yield "잘한 점", row["good"], False
    if row.get("reason"):
        yield ("시작 방법" if absent else "확인할 점"), row["reason"], False
    if row.get("speech_suggestion"):
        yield "인식 후보", row["speech_suggestion"], True
    if speech_pending(row):
        yield "녹음 확인", "채점을 보류하고 오답 집계에서 제외했어요.", False
    if not absent and row.get("grammar"):
        yield "문법", row["grammar"], False
    if row.get("mastery"):
        yield (
            "숙련도",
            row["mastery"] + (" · 다음 복습 " + row["due"] if row.get("due") else ""),
            False,
        )
    if row.get("recurring"):
        info = row["recurring"]
        yield (
            "반복 실수",
            f"{info['name']} · 이번 학습 {info['count']}회 · 이전 오답 {info['legacy']}문장  {info['tip']}",
            False,
        )
    if row.get("expanded") and row["expanded"] not in (row["en"], corrected):
        yield "AL 예시", row["expanded"], False
    yield (
        ("활용한 표현" if row.get("used") and not absent else "핵심 표현"),
        row["phrase"],
        False,
    )
    if row.get("reminder") and row["reminder"] != row["phrase"]:
        yield "활용 방법", row["reminder"], False
    yield "출처", f"{row['book']}  ·  {row['page']}쪽 {row['row']}행", False


def _recap(group, progress):
    pending = [r for r in group if speech_pending(r)]
    repeat = [
        r
        for r in group
        if not speech_pending(r) and (r["verdict"] != "correct" or not r.get("used"))
    ]
    if pending:
        yield "녹음 확인", "  ·  ".join(f"{r['number']}번" for r in pending), False
    yield (
        "다시 풀 번호",
        "  ·  ".join(f"{r['number']}번" for r in repeat) or "없음",
        True,
    )
    phrases = dict.fromkeys(r["phrase"] for r in repeat or group)
    yield "기억할 표현", "   ·   ".join(phrases), False
    issues = Counter(
        r["grammar"] for r in group if r["verdict"] == "improve" and r.get("grammar")
    )
    if issues:
        yield (
            "핵심 문법",
            "   ·   ".join(f"{g} ({n}회)" for g, n in issues.most_common()),
            False,
        )
    if progress:
        yield "최근 진도", progress, False


def _solutions(c, rows, day, scope, progress):
    page, y = 1, 109
    _header(c, day, scope, True, len(rows), progress)

    def new_page():
        nonlocal page, y
        _footer(c, page)
        page += 1
        y = 109
        _header(c, day, scope, True, len(rows), progress)

    def block(title, tag, details, status=None):
        nonlocal y
        lines = []
        for label, value, strong in details:
            size = 11.8 if strong else (9 if label == "출처" else 10.4)
            for i, s in enumerate(_wrap(value, size, RIGHT - LEFT - 100, strong)):
                lines.append((label if not i else "", s, size, strong))
        # Keep each entry together where possible, and mark continuations for long answers.
        total = 49 + 16 * len(lines)
        if y > 109 and y + min(total, 670) > 782:
            new_page()
        first = True
        while lines:
            if y + 65 > 782:
                new_page()
            heading = title if first else title + "  (계속)"
            accent = RUST if status in ("improve", "blank") else TEAL
            _box(c, LEFT, y, RIGHT - LEFT, 29, MINT if not status else TINT, 5)
            _put(c, LEFT + 10, y + 19, heading, 11.3, INK, True, limit=363)
            _put(c, RIGHT - 10, y + 19, tag, 9.5, accent, True, "right", 130)
            y += 45
            n = max(1, (782 - y) // 16 + 1)
            for label, s, size, strong in lines[:n]:
                _put(c, LEFT + 10, y, label, 9.2, TEAL if strong else GRAY, True)
                _put(
                    c,
                    LEFT + 88,
                    y,
                    s,
                    size,
                    TEAL if strong else GRAY if label == "출처" else INK,
                    strong,
                )
                y += 16
            lines = lines[n:]
            first = False
            y += 4

    for (cycle, num), grouped in groupby(rows, lambda r: (r["round"], r["set_no"])):
        group = list(grouped)
        name = f"복습 {num}세트" if scope == "archive" else f"{cycle}회독 · {num}세트"
        for r in group:
            status = r["verdict"]
            block(
                f"{r['number']:02d}    {r['ko']}",
                name + "  /  " + VERDICTS[status],
                _details(r),
                status,
            )
        block(f"{name}   복습 정리", f"{len(group)}문항", _recap(group, progress))
    _footer(c, page)


def _validate(rows, day, scope):
    if not rows:
        raise ValueError("선택한 날짜와 범위에 복습할 문장이 없습니다.")
    if scope not in ("weak", "all", "archive"):
        raise ValueError("복습 범위를 확인해 주세요.")
    date.fromisoformat(day)


def render(
    rows: list[dict], day: str, scope: str, solutions: bool, progress: str
) -> bytes:
    _validate(rows, day, scope)
    # ReportLab's dynamic font subsetting uses a shared registry.
    with _LOCK:
        _fonts()
        buf = io.BytesIO()
        c = Canvas(buf, pagesize=(WIDTH, HEIGHT), invariant=1, pageCompression=1)
        c.setTitle(f"{day} " + ("정답과 해설" if solutions else "영작 연습지"))
        c.setAuthor("SpeakDay")
        (_solutions if solutions else _worksheet)(c, rows, day, scope, progress)
        c.save()
        return buf.getvalue()


def _page_image(page):
    """Normalize unrotated exports without stretching pages of another shape."""
    rect = page.rect
    if (
        page.rotation
        or not 150 <= rect.width <= 3600
        or abs(rect.width / rect.height - WIDTH / HEIGHT) > 0.008
    ):
        raise _InvalidPaper(
            "문제지의 크기나 방향이 달라졌습니다. 원래 비율의 세로 PDF로 저장해 주세요."
        )
    if sum(w * h for _, _, w, h, *_ in page.get_images()) > 48_000_000:
        raise _InvalidPaper(
            "고해상도 이미지가 너무 큽니다. PDF 화질을 낮춰 다시 저장해 주세요."
        )
    mat = pymupdf.Matrix(2 * WIDTH / rect.width, 2 * HEIGHT / rect.height)
    pix = page.get_pixmap(
        matrix=mat, colorspace=pymupdf.csRGB, alpha=False, annots=True
    )
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _read_code(image):
    band = image.crop(
        (BAR_X * 2, (BAR_Y + 2) * 2, (BAR_X + 192) * 2, (BAR_Y + BAR_H - 2) * 2)
    )
    pixels = band.convert("L").resize((96, 1), Image.Resampling.BOX).tobytes()
    return "".join("1" if x < 148 else "0" for x in pixels)


def _rasterize(pdf, codes, count):
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        if not doc.is_pdf or doc.needs_pass or doc.xref_length() > 60_000:
            raise _InvalidPaper(
                "암호가 없고 크기 제한을 넘지 않는 문제지 PDF가 필요합니다."
            )
        if len(doc) != len(codes):
            raise _InvalidPaper(
                f"이 문제지는 {len(codes)}쪽이어야 합니다. 날짜와 선택 범위를 확인해 주세요."
            )
        for page, code in enumerate(codes):
            image = _page_image(doc[page])
            if _read_code(image) != code:
                raise _InvalidPaper(
                    f"{page + 1}쪽의 문제 번호를 확인할 수 없습니다. 날짜, 범위, 순서와 하단 표시를 확인해 주세요."
                )
            for slot in range(PER_PAGE):
                i = page * PER_PAGE + slot
                if i >= count:
                    break
                y = START + slot * PITCH
                box = image.crop(
                    (
                        BOX_LEFT * 2,
                        (y + BOX_TOP) * 2,
                        BOX_RIGHT * 2,
                        (y + BOX_BOTTOM) * 2,
                    )
                )
                gray = box.convert("L")
                if sum(gray.histogram()[:180]) > 20:
                    gray.point(lambda n: n if n < 205 else 255).save(f"ink{i}.png")
                box.thumbnail((620, 120))
                box.quantize(colors=96, method=Image.Quantize.FASTOCTREE).save(
                    f"view{i}.png"
                )


def _worker():
    """Decode untrusted uploads in a short-lived, resource-limited child process."""
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (45, 45))
    # Some macOS versions do not support a process address-space limit.
    try:
        mem = 1536 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
    except (OSError, ValueError):
        pass
    codes, count = json.loads(sys.argv[2])
    try:
        _rasterize(sys.stdin.buffer.read(MAX_PDF_BYTES + 1), codes, count)
    except _InvalidPaper as exc:
        print(str(exc))
        sys.exit(1)
    except Exception:
        print("문제지 PDF를 열 수 없습니다. 손상되거나 잘린 파일인지 확인해 주세요.")
        sys.exit(1)


def _decode(pdf, codes, count, directory):
    cmd = [
        sys.executable,
        "-I",
        str(Path(__file__).resolve()),
        "--raster",
        json.dumps([codes, count]),
    ]
    try:
        result = subprocess.run(
            cmd,
            input=pdf,
            stdout=subprocess.PIPE,
            cwd=directory,
            stderr=subprocess.DEVNULL,
            timeout=55,
        )
    except subprocess.TimeoutExpired:
        raise ValueError(
            "문제지 처리 시간이 초과되었습니다. PDF 크기와 형식을 확인해 주세요."
        ) from None
    if result.returncode:
        raise ValueError(
            result.stdout.decode("utf-8", "replace").strip()
            or "문제지 PDF를 처리할 수 없습니다."
        )


def _transcribe(images):
    if not images:
        return []
    source = ROOT / "tools" / "handwriting.swift"
    binary = ROOT / "tmp" / "handwriting"
    try:
        if (
            not binary.is_file()
            or binary.stat().st_mtime_ns < source.stat().st_mtime_ns
        ):
            with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as folder:
                output = Path(folder) / "handwriting"
                subprocess.run(
                    [
                        "/usr/bin/swiftc",
                        "-module-cache-path",
                        str(Path(folder) / "swift-cache"),
                        str(source),
                        "-o",
                        str(output),
                    ],
                    check=True,
                    timeout=120,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                os.replace(output, binary)
        run = subprocess.run(
            [str(binary), *map(str, images)],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=150,
        )
        texts = json.loads(run.stdout)
        if (
            not isinstance(texts, list)
            or len(texts) != len(images)
            or not all(isinstance(v, str) and len(v) <= 2000 for v in texts)
        ):
            raise ValueError("Unexpected OCR result")
        return texts
    except (OSError, ValueError, subprocess.SubprocessError):
        raise RuntimeError(
            "Mac에서 필기 인식을 실행하지 못했습니다. 개발자 명령줄 도구와 Apple Vision을 확인하거나 해설본으로 복습해 주세요."
        ) from None


def recognize(pdf: bytes, rows: list[dict], day: str, scope: str) -> list[dict]:
    """Return ungraded candidates only. A blank transcription is not a wrong answer."""
    _validate(rows, day, scope)
    if len(pdf) > MAX_PDF_BYTES or len(rows) > MAX_OCR_ROWS:
        raise ValueError("필기 인식은 32MB 이내, 500문항 이하의 PDF만 지원합니다.")
    if not pdf.startswith(b"%PDF-"):
        raise ValueError("필기한 문제지를 PDF로 내보낸 뒤 올려 주세요.")
    codes = list(_page_codes(rows, day, scope))
    (ROOT / "tmp").mkdir(exist_ok=True)
    with (
        _OCR_LOCK,
        tempfile.TemporaryDirectory(prefix="answers-", dir=ROOT / "tmp") as folder,
    ):
        directory = Path(folder)
        _decode(pdf, codes, len(rows), directory)
        candidates = [directory / f"ink{i}.png" for i in range(len(rows))]
        images = [p for p in candidates if p.exists()]
        recognized = dict(zip(images, _transcribe(images)))
        answers = []
        for i, image in enumerate(candidates):
            view = (directory / f"view{i}.png").read_bytes()
            answers.append(
                {
                    "text": recognized.get(image, ""),
                    "preview": "data:image/png;base64,"
                    + base64.b64encode(view).decode("ascii"),
                }
            )
        return answers


if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--raster":
    _worker()
