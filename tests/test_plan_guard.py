"""Speakday's subscription transport always requires a confirmed app-specific grant."""

import io
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server import plan_auth as auth
from server import plan_grade as bridge
from server import plan_routes


@pytest.fixture
def consent(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "_HOME", tmp_path / "qa")
    monkeypatch.setattr(
        bridge.httpx, "get", lambda *a, **k: pytest.fail("unexpected HTTP")
    )
    monkeypatch.setattr(
        bridge.subprocess, "Popen", lambda *a, **k: pytest.fail("unexpected CLI")
    )
    state = dict(connected=True, confirmed=True, generation="own", account="t***")
    monkeypatch.setattr(auth, "status", lambda: state)
    monkeypatch.setattr(auth, "access_token", lambda gen: "fake-test")
    return state


@pytest.mark.parametrize(
    "mutation", [dict(connected=False), dict(confirmed=False), dict(generation="other")]
)
def test_unconfirmed_no_requests(mutation, consent):
    consent.update(mutation)
    with pytest.raises(RuntimeError, match="크레딧"):
        bridge.grade([{"number": 1}], generation="own", model="selected")


def test_no_api_key_and_visible_models_only(monkeypatch, consent):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    def get(url, **kw):
        assert url == "https://api.openai.com/v1/models"
        assert kw["headers"] == {"Authorization": "Bearer fake-test"}
        assert not kw["follow_redirects"] and not kw["trust_env"]
        return SimpleNamespace(
            status_code=200,
            json=lambda: dict(
                models=[
                    dict(visibility="list", slug="visible", display_name="Visible"),
                    dict(visibility="hide", slug="hidden"),
                    dict(visibility="list", slug="not a model"),
                ]
            ),
        )

    monkeypatch.setattr(bridge.httpx, "get", get)
    assert bridge.models("own") == [dict(slug="visible", name="Visible")]
    monkeypatch.setattr(auth, "access_token", lambda gen: "sk-test")
    with pytest.raises(RuntimeError):
        bridge.models("own")


@pytest.mark.parametrize(
    "code,expected", [(401, "다시 연결"), (403, "권한"), (429, "한도"), (500, "응답")]
)
def test_model_failure_no_inference(code, expected, monkeypatch, consent):
    monkeypatch.setattr(
        bridge.httpx, "get", lambda *a, **k: SimpleNamespace(status_code=code)
    )
    with pytest.raises(RuntimeError, match=expected):
        bridge.grade([{"number": 1}], generation="own", model="selected")


def rpc_stream(messages):
    p = SimpleNamespace(
        stdin=io.StringIO(),
        stdout=io.StringIO("".join(json.dumps(m) + "\n" for m in messages)),
    )
    return bridge._Codex(p)


def start():
    return [
        dict(id=1, result={}),
        dict(
            id=3,
            result=dict(
                thread=dict(id="thread", ephemeral=True),
                modelProvider="openai_chatgpt_plan",
                model="selected",
            ),
        ),
    ]


@pytest.mark.parametrize(
    "field,wrong",
    [
        ("modelProvider", "openai"),
        ("model", "replacement"),
        ("serviceTier", "fast"),
        ("thread", dict(ephemeral=False)),
    ],
)
def test_mismatched_provider_never_receives_text(consent, field, wrong):
    replies = start()
    replies[1]["result"][field] = wrong
    client = rpc_stream(replies)
    with pytest.raises(RuntimeError):
        bridge._exchange(client, "/tmp", "selected", "private", lambda: None)
    assert "private" not in client.process.stdin.getvalue()


def test_recheck_before_one_turn(consent):
    client = rpc_stream(start())
    consent["confirmed"] = False
    with pytest.raises(RuntimeError):
        bridge._exchange(
            client, "/tmp", "selected", "private", lambda: bridge._credential("own")
        )
    assert "turn/start" not in client.process.stdin.getvalue()


def test_rate_limit_stops_without_retry_or_leaking_error():
    messages = start() + [
        dict(id=4, result=dict(turn=dict(id="turn"))),
        dict(
            method="turn/completed",
            params=dict(
                threadId="thread",
                turn=dict(
                    id="turn", status="failed", error={"message": "429 do-not-show"}
                ),
            ),
        ),
    ]
    client = rpc_stream(messages)
    with pytest.raises(RuntimeError, match="한도") as caught:
        bridge._exchange(client, "/tmp", "selected", "private", lambda: None)
    assert "do-not-show" not in str(caught.value)
    sent = [json.loads(v) for v in client.process.stdin.getvalue().splitlines()]
    assert [m["method"] for m in sent] == [
        "initialize",
        "initialized",
        "thread/start",
        "turn/start",
    ]
    assert sent[-1]["params"]["sandboxPolicy"] == dict(
        type="readOnly", networkAccess=False
    )


def test_callback_sanitized_and_cross_origin_form_rejected(monkeypatch, consent):
    app = FastAPI()
    app.include_router(plan_routes.router)
    calls = []
    monkeypatch.setattr(auth, "finish", lambda p: calls.append(p))
    with TestClient(app, base_url="http://127.0.0.1:8765", follow_redirects=False) as c:
        assert (
            c.post(
                "/api/plan/connect", headers=dict(origin="http://foreign.invalid")
            ).status_code
            == 403
        )
        assert (
            c.post(
                "/api/plan/connect", headers=dict(origin="http://127.0.0.1:8444")
            ).status_code
            == 403
        )
        for suffix in ["?state=1&state=2", "?code=private&code=other"]:
            assert (
                c.get("/auth/callback" + suffix).headers["location"]
                == "/auth/result/error"
            )
        assert not calls
        r = c.get("/auth/callback?code=private&state=test")
        assert (
            len(calls) == 1
            and r.status_code == 303
            and r.headers["location"] == "/auth/result/ok"
        )
        assert "private" not in str(r.headers) and not r.content
        assert (
            r.headers["cache-control"] == "no-store"
            and r.headers["referrer-policy"] == "no-referrer"
        )
        assert "fake-test" not in c.get("/api/plan").text
