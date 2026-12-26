"""Local sign-in. No bearer credentials in UI responses, browser storage, or query logs."""

from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, StrictBool

from . import plan_auth, plan_grade

router = APIRouter()


def _safe(fn, *args):
    try:
        return fn(*args)
    except RuntimeError as error:
        raise HTTPException(503, str(error)) from None


def summary():
    try:
        state = plan_auth.status()
    except RuntimeError as e:
        return dict(
            connected=False,
            confirmed=False,
            account="",
            generation="",
            available=False,
            reason=str(e),
        )
    if not plan_grade.executable():
        reason = "Mac에 Codex CLI가 필요해요."
    elif not state["connected"]:
        reason = "Speakday에 ChatGPT 구독을 연결해 주세요."
    elif not state["confirmed"]:
        reason = "다른 앱의 크레딧 사용 차단을 확인해 주세요."
    else:
        reason = ""
    return dict(**state, available=not reason, reason=reason or "ChatGPT 구독 연결됨")


@router.get("/api/plan")
def status():
    return summary()


@router.post("/api/plan/connect")
def connect(request: Request):
    # Browsers post a same-origin form in another tab, leaving any edits intact.
    source = urlsplit(request.headers.get("origin", ""))
    if (
        source.scheme != "http"
        or source.netloc != request.url.netloc
        or source.hostname != "127.0.0.1"
    ):
        raise HTTPException(403, "127.0.0.1에서 Speakday를 열어 주세요.")
    port = request.url.port
    if not port:
        raise HTTPException(400, "실행 창에 표시된 주소에서 연결해 주세요.")
    dest = _safe(plan_auth.start, f"http://127.0.0.1:{port}/auth/callback")
    return RedirectResponse(
        dest, status_code=303, headers={"Referrer-Policy": "no-referrer"}
    )


@router.get("/auth/callback")
def callback(request: Request):
    params = request.query_params
    outcome = "error"
    if request.url.hostname == "127.0.0.1" and len(params) == len(params.multi_items()):
        try:
            plan_auth.finish(dict(params))
            outcome = "ok" if plan_auth.status()["connected"] else "denied"
        except RuntimeError:
            if params.get("error") == "access_denied":
                outcome = "denied"
    return RedirectResponse(
        "/auth/result/" + outcome,
        status_code=303,
        headers={"Referrer-Policy": "no-referrer", "Cache-Control": "no-store"},
    )


@router.get("/auth/result/{outcome}")
def result(outcome: str):
    from fastapi.responses import HTMLResponse

    text = {
        "ok": (
            "ChatGPT가 연결됐어요",
            "원래 Speakday 탭으로 돌아가 크레딧 사용 차단을 확인해 주세요. 아직 답안은 보내지 않았어요.",
        ),
        "denied": (
            "구독 권한이 필요해요",
            "사용 권한이 없어 첨삭을 시작하지 않았어요. Speakday에서 다시 연결할 수 있습니다.",
        ),
    }.get(
        outcome,
        (
            "연결을 완료하지 못했어요",
            "원래 탭으로 돌아가 다시 시도해 주세요. 사용하던 탭과 서버를 열어 두고 로그인을 마쳐 주세요.",
        ),
    )
    return HTMLResponse(
        f"""<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Speakday · 구독 연결</title>
    <style>body{{font:16px/1.7 system-ui;background:#f7f9f8;color:#172724;margin:12vh auto;padding:24px;max-width:490px}}b,a{{color:#087858}}h1{{font-size:26px}}</style>
    <b>Speakday</b><h1>{text[0]}</h1><p>{text[1]}</p><a href="/#plan">Speakday 열기</a></html>""",
        headers={
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
        },
    )


class Session(BaseModel):
    generation: str = Field(min_length=1, max_length=200)


class Confirmation(Session):
    enabled: StrictBool


@router.post("/api/plan/confirm")
def confirm(body: Confirmation):
    _safe(plan_auth.confirm, body.generation, body.enabled)
    return summary()


@router.post("/api/plan/models")
def models(body: Session):
    return _safe(plan_grade.models, body.generation)


@router.post("/api/plan/logout")
def logout(body: Session):
    if summary()["generation"] != body.generation:
        raise HTTPException(409, "연결된 계정이 바뀌었어요. 새로고침해 주세요.")
    _safe(plan_auth.logout)
    return summary()
