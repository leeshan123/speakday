"""Isolated synthetic OAuth responses. No real credentials, sign-ins or network."""

import base64
import hashlib
import json
import stat
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest

from server import plan_auth as auth

URI = "http://127.0.0.1:8765/auth/callback"
CLIENT = "oaiapp_test"
DISCOVERY = dict(
    issuer=auth._ISSUER, revocation_endpoint=auth._ISSUER + "/api/accounts/oauth/revoke"
)


@pytest.fixture()
def fake(tmp_path, monkeypatch):
    home = tmp_path / "dedicated"
    monkeypatch.setattr(auth, "_HOME", home)
    monkeypatch.setattr(auth, "_pending", None)
    monkeypatch.setattr(auth.time, "sleep", lambda delay: None)
    monkeypatch.setattr(
        auth.httpx, "post", lambda *a, **k: pytest.fail("unexpected external POST")
    )
    monkeypatch.setattr(
        auth.httpx, "get", lambda *a, **k: pytest.fail("unexpected external GET")
    )
    state = SimpleNamespace(
        path=home / "chatgpt.json",
        calls=[],
        revocations=[],
        claims={},
        fail=False,
        data=dict(
            access_token="test-access",
            id_token="test-id",
            refresh_token="test-renewal",
            token_type="Bearer",
            expires_in=3600,
            scope=auth._SCOPES,
        ),
        metadata=DISCOVERY.copy(),
        status=200,
    )

    def get(url):
        if url == auth._ISSUER + "/.well-known/jwks.json":
            return {"keys": [{"kid": "only", "kty": "RSA"}]}
        assert url == auth._ISSUER + "/.well-known/openid-configuration"
        return state.metadata

    def post(url, form):
        if url == DISCOVERY["revocation_endpoint"]:
            state.revocations.append(form)
        else:
            assert url == auth._TOKEN
            state.calls.append(form)
        if state.fail:
            raise httpx.ConnectError("private test-renewal")
        return httpx.Response(state.status, json=state.data)

    def decode(token, key, **kwargs):
        assert token == "test-id" and key == "fake-key"
        assert kwargs["algorithms"] == ["RS256"]
        assert kwargs["issuer"] == auth._ISSUER and kwargs["audience"] == CLIENT
        assert {"iss", "aud", "exp", "sub", "iat"} <= set(kwargs["options"]["require"])
        return dict(
            dict(
                aud=CLIENT,
                sub="synthetic",
                email="student@example.invalid",
                nonce=state.request["nonce"],
            ),
            **state.claims,
        )

    monkeypatch.setattr(auth, "_get", get)
    monkeypatch.setattr(auth, "_post", post)
    monkeypatch.setattr(
        auth.jwt, "get_unverified_header", lambda _: dict(kid="only", alg="RS256")
    )
    monkeypatch.setattr(
        auth.jwt.PyJWK, "from_dict", lambda *a, **kw: SimpleNamespace(key="fake-key")
    )
    monkeypatch.setattr(auth.jwt, "decode", decode)
    return state


def begin(fake, uri=URI):
    request = urlsplit(auth.start(uri))
    assert request.hostname == "auth.openai.com"
    fake.request = dict(parse_qsl(request.query))
    return dict(state=fake.request["state"], code="fake-code", client_id=CLIENT)


def login(fake):
    auth.finish(begin(fake))
    return auth.status()["generation"]


def expiring(fake):
    generation = login(fake)
    auth.confirm(generation, True)
    with auth._locked() as record:
        record["session"]["expires"] = 1
        auth._save(record)
    return generation


def test_pkce_storage_consent_and_returning_account(fake):
    assert not auth.status()["connected"] and not fake.path.exists()
    first = login(fake)
    request, exchange = fake.request, fake.calls[-1]
    assert request["client_id"] == "dynamic_agent_client"
    assert request["ext_agent_host_id"].startswith("urn:uuid:")
    assert request["agent_name_hint"] == "Speakday"
    assert request["redirect_uri"] == exchange["redirect_uri"] == URI
    assert request["resource"] == exchange["resource"] == auth._RESOURCE
    assert exchange["client_id"] == CLIENT
    assert "client_secret" not in exchange
    digest = hashlib.sha256(exchange["code_verifier"].encode()).digest()
    assert request["code_challenge"] == base64.urlsafe_b64encode(
        digest
    ).decode().rstrip("=")
    assert request["code_challenge_method"] == "S256"
    assert stat.S_IMODE(fake.path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(fake.path.stat().st_mode) == 0o600
    assert auth.status() == dict(
        account="s***@e***", connected=True, confirmed=False, generation=first
    )
    with pytest.raises(RuntimeError, match="크레딧"):
        auth.access_token(first)
    auth.confirm(first, True)
    assert auth.access_token(first) == "test-access"
    second = begin(fake, URI.replace("8765", "8766"))
    assert fake.request["ext_agent_host_id"] == request["ext_agent_host_id"]
    assert fake.request["client_id"] == CLIENT and "agent_name_hint" not in fake.request
    assert fake.request["id_token_hint"] == "test-id"
    assert all(
        request[k] != fake.request[k] for k in ("state", "nonce", "code_challenge")
    )
    second.pop("client_id")
    auth.finish(second)
    assert not auth.status()["confirmed"] and auth.status()["generation"] != first
    for action in (lambda: auth.confirm(first, True), lambda: auth.access_token(first)):
        with pytest.raises(RuntimeError):
            action()


@pytest.mark.parametrize(
    "uri",
    [
        "http://localhost:8765/auth/callback",
        "https://127.0.0.1:8765/auth/callback",
        "http://127.0.0.1:90000/auth/callback",
        URI + "?next=outside",
        URI + "#frag",
    ],
)
def test_only_exact_loopback(fake, uri):
    with pytest.raises(RuntimeError):
        auth.start(uri)
    assert not fake.path.exists()


@pytest.mark.parametrize(
    "new",
    [
        dict(client_id="dynamic_agent_client"),
        dict(client_id=""),
        dict(iss="https://other.invalid"),
        dict(error="access_denied"),
        dict(state="not-current"),
    ],
)
def test_callback_refused_before_exchange(fake, new):
    params = begin(fake)
    with pytest.raises(RuntimeError):
        auth.finish({**params, **new})
    assert not fake.calls and not auth.status()["connected"]


def test_nonce_and_replay(fake):
    params = begin(fake)
    fake.claims["nonce"] = "wrong"
    with pytest.raises(RuntimeError):
        auth.finish(params)
    with pytest.raises(RuntimeError):
        auth.finish(params)
    assert len(fake.calls) == 1 and not auth.status()["connected"]


def test_signature_rejection_is_sanitized(fake, monkeypatch):
    def reject(*a, **k):
        raise auth.jwt.InvalidSignatureError("test-id sensitive content")

    monkeypatch.setattr(auth.jwt, "decode", reject)
    with pytest.raises(RuntimeError) as caught:
        login(fake)
    assert "test-id" not in str(caught.value) and not auth.status()["connected"]


def test_scope_from_exchange_required(fake):
    fake.data["scope"] = "openid resource.invoke"
    with pytest.raises(RuntimeError, match="권한"):
        auth.finish({**begin(fake), "scope": auth._SCOPES})
    state = auth.status()
    assert not state["connected"] and not state["confirmed"]
    with pytest.raises(RuntimeError):
        auth.confirm(state["generation"], True)
    begin(fake)
    assert fake.request["client_id"] == CLIENT and fake.request["prompt"] == "consent"


def test_invalid_returning_identity_cannot_replace_previous_account(fake):
    generation = login(fake)
    callback = begin(fake)
    with pytest.raises(RuntimeError):
        auth.finish({**callback, "client_id": "oaiapp_other"})
    fake.claims["sub"] = "different"
    with pytest.raises(RuntimeError):
        login(fake)
    assert auth.status()["generation"] == generation


def test_refresh_rotates_atomically_and_preserves_confirmation(fake):
    generation = expiring(fake)
    fake.data.update(access_token="replacement", refresh_token="next-renewal")
    fake.data.pop("scope")
    fake.data.pop("id_token")
    assert auth.access_token(generation) == "replacement"
    assert fake.calls[-1] == dict(
        grant_type="refresh_token",
        client_id=CLIENT,
        refresh_token="test-renewal",
        resource=auth._RESOURCE,
    )
    assert auth.access_token(generation) == "replacement" and len(fake.calls) == 2
    assert "test-renewal" not in fake.path.read_text()
    auth.confirm(generation, False)
    with pytest.raises(RuntimeError):
        auth.access_token(generation)


def test_refresh_scope_loss_blocks(fake):
    generation = expiring(fake)
    fake.data["scope"] = "openid"
    with pytest.raises(RuntimeError, match="권한"):
        auth.access_token(generation)
    assert not auth.status()["confirmed"]


def test_refresh_error_transient_then_terminal(fake):
    generation = expiring(fake)
    fake.fail = True
    with pytest.raises(RuntimeError) as caught:
        auth.access_token(generation)
    assert "test-renewal" not in str(caught.value) and auth.status()["connected"]
    fake.fail, fake.status, fake.data = False, 400, {"error": "invalid_grant"}
    with pytest.raises(RuntimeError):
        auth.access_token(generation)
    assert not auth.status()["connected"]
    begin(fake)
    assert fake.request["client_id"] == CLIENT and "id_token_hint" not in fake.request


@pytest.mark.parametrize("fails", [True, False])
def test_revocation_clears_tokens_even_when_offline(fake, fails):
    generation = login(fake)
    fake.fail = fails
    if fails:
        with pytest.raises(RuntimeError, match="원격"):
            auth.logout()
    else:
        auth.logout()
    assert len(fake.revocations) == (3 if fails else 1)
    assert fake.revocations[0] == dict(
        token="test-renewal", token_type_hint="refresh_token", client_id=CLIENT
    )
    assert "session" not in json.loads(fake.path.read_text())
    with pytest.raises(RuntimeError):
        auth.access_token(generation)


def test_refuse_insecure_storage(fake):
    generation = login(fake)
    fake.path.chmod(0o644)
    with pytest.raises(RuntimeError):
        auth.confirm(generation, True)


def test_never_accept_api_key_or_injected_header(fake):
    for value in ("sk-synthetic", "a\nb"):
        fake.data["access_token"] = value
        with pytest.raises(RuntimeError):
            login(fake)
        assert not auth.status()["connected"]


def test_rotation_is_serialized(fake):
    generation = expiring(fake)
    fake.data.update(access_token="new-access", refresh_token="new-refresh")
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(auth.access_token, [generation] * 4))
    assert responses == ["new-access"] * 4
    assert len(fake.calls) == 2


def test_unsafe_discovery_does_not_forward_token(fake):
    login(fake)
    fake.metadata["revocation_endpoint"] = "https://untrusted.invalid/logout"
    with pytest.raises(RuntimeError, match="원격"):
        auth.logout()
    assert not fake.revocations and not auth.status()["connected"]


def test_expired_pending_login_and_expired_refresh(fake):
    params = begin(fake)
    auth._pending["created"] -= 601
    with pytest.raises(RuntimeError):
        auth.finish(params)
    assert not fake.calls
    generation = expiring(fake)
    with auth._locked() as record:
        record["session"]["renew_until"] = 1
        auth._save(record)
    with pytest.raises(RuntimeError):
        auth.access_token(generation)
    assert not auth.status()["connected"] and len(fake.calls) == 1
