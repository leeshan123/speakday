"""Single-user Sign in with ChatGPT. Never reads API keys or Codex credentials."""

import base64
import fcntl
import hashlib
import json
import os
import re
import secrets
import stat
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx
import jwt

from .demo import DEMO

_HOME = (
    Path(os.environ["TOEIC_HOME"]) / "isolated-authorization"
    if os.getenv("TOEIC_HOME")
    else Path.home()
    / "Library/Application Support"
    / ("Speakday Demo" if DEMO else "Speakday")
)
_ISSUER = "https://auth.openai.com"
_TOKEN = _ISSUER + "/api/accounts/oauth/token"
_RESOURCE = "https://api.openai.com/v1"
_GRANT = "chatgpt.tokens.use.direct"
_SCOPES = "openid profile email offline_access resource.invoke " + _GRANT
_DYNAMIC = "dynamic_agent_client"
_LOCK = threading.RLock()
_pending = None
_LOGIN = "ChatGPT에 다시 로그인해 주세요."
_VERIFY = "로그인 응답을 확인할 수 없어요. 처음부터 다시 시도해 주세요."
_SCOPE = "ChatGPT 요금제 사용 권한이 없습니다. 다시 로그인해 사용 권한을 허용해 주세요."
_CONFIRM = "현재 계정의 외부 앱 크레딧 사용 차단을 직접 확인해 주세요."
_TERMINAL = {
    "invalid_grant",
    "invalid_refresh_token",
    "token_expired",
    "refresh_token_expired",
    "refresh_token_invalidated",
    "refresh_token_reused",
}


class _Failure(RuntimeError):
    """Only these messages may leave the OAuth boundary."""


def _public(fn):
    @wraps(fn)
    def call(*args, **kwargs):
        try:
            with _LOCK:
                return fn(*args, **kwargs)
        except _Failure as error:
            message = str(error)
        except httpx.HTTPError:
            message = (
                "ChatGPT 인증 서버에 연결하지 못했어요. 잠시 후 다시 시도해 주세요."
            )
        except Exception:
            message = "ChatGPT 인증 정보를 확인할 수 없어요. 로그인과 Mac의 저장 권한을 확인해 주세요."
        raise RuntimeError(message) from None

    return call


@contextmanager
def _locked():
    # Lock the directory itself so atomic replacement never changes the lock inode.
    _HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = os.open(_HOME, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        info = os.fstat(directory)
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise _Failure("Speakday 인증 폴더의 소유자 전용 권한을 확인해 주세요.")
        fcntl.flock(directory, fcntl.LOCK_EX)
        path = _HOME / "chatgpt.json"
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            yield {}
        else:
            with os.fdopen(fd, "r", encoding="utf8") as stream:
                info = os.fstat(stream.fileno())
                if (
                    not stat.S_ISREG(info.st_mode)
                    or info.st_uid != os.getuid()
                    or info.st_nlink != 1
                    or stat.S_IMODE(info.st_mode) != 0o600
                ):
                    raise _Failure(
                        "Speakday 인증 파일의 소유자 전용 권한을 확인해 주세요."
                    )
                record = json.load(stream)
            yield record
    finally:
        os.close(directory)


def _save(record):
    fd, name = tempfile.mkstemp(dir=_HOME, prefix=".auth-")
    try:
        with os.fdopen(fd, "w", encoding="utf8") as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(record, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, _HOME / "chatgpt.json")
    finally:
        Path(name).unlink(missing_ok=True)


def _value(obj, key):
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > 65536:
        raise _Failure(_VERIFY)
    return value


def _same(a, b):
    return (
        isinstance(a, str)
        and isinstance(b, str)
        and bool(a)
        and secrets.compare_digest(a.encode(), b.encode())
    )


def _get(url):
    response = httpx.get(url, timeout=10, follow_redirects=False, trust_env=False)
    if response.status_code != 200:
        raise _Failure(_VERIFY)
    return response.json()


def _post(url, form):
    return httpx.post(
        url, data=form, timeout=15, follow_redirects=False, trust_env=False
    )


def _identity(token, client, nonce):
    header = jwt.get_unverified_header(token)
    kid = _value(header, "kid")
    if header.get("alg") != "RS256":
        raise _Failure(_VERIFY)
    keys = _get(_ISSUER + "/.well-known/jwks.json")["keys"]
    matches = [
        k
        for k in keys
        if k.get("kid") == kid
        and k.get("kty") == "RSA"
        and k.get("use", "sig") == "sig"
        and k.get("alg", "RS256") == "RS256"
    ]
    if len(matches) != 1:
        raise _Failure(_VERIFY)
    key = jwt.PyJWK.from_dict(matches[0], algorithm="RS256").key
    claims = jwt.decode(
        token,
        key,
        algorithms=["RS256"],
        issuer=_ISSUER,
        audience=client,
        options={"require": ["iss", "aud", "sub", "exp", "iat"]},
    )
    if nonce is not None and not _same(claims.get("nonce"), nonce):
        raise _Failure(_VERIFY)
    if claims.get("azp", client) != client or (
        isinstance(claims["aud"], list)
        and len(claims["aud"]) > 1
        and not claims.get("azp")
    ):
        raise _Failure(_VERIFY)
    _value(claims, "sub")
    return claims


def _mask(email):
    if isinstance(email, str) and re.fullmatch(r"[\w.+-]+@[\w.-]+", email):
        return email[0] + "***@" + email.split("@")[1][0] + "***"
    return "ChatGPT 사용자"


def _allowed(session):
    return {_GRANT, "resource.invoke"} <= set(session.get("scopes", []))


def _bearer(data):
    value = _value(data, "access_token")
    if value.startswith("sk-") or not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", value):
        raise _Failure(_VERIFY)
    return value


def _session(data, previous=None):
    old = previous or {}
    ttl = data.get("expires_in")
    if (
        type(ttl) is not int
        or ttl <= 0
        or _value(data, "token_type").lower() != "bearer"
    ):
        raise _Failure(_VERIFY)
    # OAuth permits scope omission on refresh when grants are unchanged.
    scopes = data["scope"].split() if "scope" in data else old.get("scopes", [])
    now = time.time()
    return dict(
        access_token=_bearer(data),
        refresh_token=_value(data, "refresh_token"),
        id_token=_value(data, "id_token")
        if not old or "id_token" in data
        else old["id_token"],
        scopes=scopes,
        expires=now + min(ttl, 3600),
        renew_until=now + 30 * 86400,
        earliest=data.get("earliest_refresh_at"),
        generation=old.get("generation") or secrets.token_urlsafe(24),
        confirmed=bool(old.get("confirmed")),
    )


def _drop(record):
    record.pop("session", None)
    _save(record)


@_public
def status() -> dict:
    empty = dict(connected=False, confirmed=False, account="", generation="")
    if not _HOME.exists():
        return empty
    with _locked() as record:
        session = record.get("session")
        if not session or session["renew_until"] <= time.time():
            return empty
        enabled = _allowed(session)
        return dict(
            connected=enabled,
            confirmed=enabled and session["confirmed"] is True,
            account=record["account"],
            generation=session["generation"],
        )


@_public
def start(redirect_uri: str) -> str:
    global _pending
    if (
        not re.fullmatch(
            r"http://127\.0\.0\.1:[0-9]{1,5}/[a-zA-Z0-9_/-]+", redirect_uri
        )
        or not urlsplit(redirect_uri).port
    ):
        raise _Failure("이 Mac의 127.0.0.1 로그인 주소를 확인해 주세요.")
    path = urlsplit(redirect_uri).path
    with _locked() as record:
        if record.get("path", path) != path:
            raise _Failure("처음 등록한 로그인 반환 경로와 일치하지 않습니다.")
        if not record:
            record.update(host=uuid.uuid4().urn, path=path)
            _save(record)
        verifier = secrets.token_urlsafe(64)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        client = record.get("client_id", _DYNAMIC)
        params = dict(
            response_type="code",
            client_id=client,
            ext_agent_host_id=record["host"],
            scope=_SCOPES,
            resource=_RESOURCE,
            redirect_uri=redirect_uri,
            state=state,
            nonce=nonce,
            code_challenge_method="S256",
            code_challenge=challenge,
        )
        session = record.get("session", {})
        if client == _DYNAMIC:
            params["agent_name_hint"] = "Speakday"
        elif session:
            params["id_token_hint"] = session["id_token"]
            if not _allowed(session):
                params["prompt"] = "consent"
        _pending = dict(
            state=state,
            nonce=nonce,
            verifier=verifier,
            uri=redirect_uri,
            client=client,
            host=record["host"],
            created=time.monotonic(),
            generation=session.get("generation"),
        )
        return _ISSUER + "/api/accounts/authorize?" + urlencode(params)


@_public
def finish(params: dict) -> None:
    global _pending
    p = _pending
    if not p or not _same(params.get("state"), p["state"]):
        raise _Failure(_VERIFY)
    _pending = None
    if time.monotonic() - p["created"] > 600 or params.get("iss", _ISSUER) != _ISSUER:
        raise _Failure(_VERIFY)
    if "error" in params:
        raise _Failure("ChatGPT 연결이 취소되었거나 권한을 받지 못했어요.")
    client = params.get("client_id", p["client"])
    if (
        not isinstance(client, str)
        or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,256}", client)
        or client == _DYNAMIC
        or p["client"] not in (_DYNAMIC, client)
    ):
        raise _Failure(_VERIFY)
    with _locked() as record:
        if (
            record["host"] != p["host"]
            or record.get("client_id", _DYNAMIC) != p["client"]
            or record.get("session", {}).get("generation") != p["generation"]
        ):
            raise _Failure(_VERIFY)
        response = _post(
            _TOKEN,
            dict(
                grant_type="authorization_code",
                client_id=client,
                code=_value(params, "code"),
                code_verifier=p["verifier"],
                redirect_uri=p["uri"],
                resource=_RESOURCE,
            ),
        )
        if response.status_code != 200:
            raise _Failure(_LOGIN)
        session = _session(response.json())
        claims = _identity(session["id_token"], client, p["nonce"])
        if claims["sub"] != record.get("subject", claims["sub"]):
            raise _Failure(
                "등록된 ChatGPT 계정과 다릅니다. 기존 계정으로 로그인해 주세요."
            )
        record.update(
            client_id=client,
            subject=claims["sub"],
            account=_mask(claims.get("email")),
            session=session,
        )
        _save(record)
        if not _allowed(session):
            raise _Failure(_SCOPE)


def _current(record, generation):
    session = record.get("session")
    if (
        not session
        or not _same(session["generation"], generation)
        or session["renew_until"] <= time.time()
    ):
        raise _Failure(_LOGIN)
    if not _allowed(session):
        raise _Failure(_SCOPE)
    return session


@_public
def confirm(generation: str, enabled: bool) -> None:
    with _locked() as record:
        session = _current(record, generation)
        session["confirmed"] = enabled is True
        _save(record)


def _refresh(record, session):
    client = record["client_id"]
    response = _post(
        _TOKEN,
        dict(
            grant_type="refresh_token",
            client_id=client,
            refresh_token=session["refresh_token"],
            resource=_RESOURCE,
        ),
    )
    data = response.json()
    if response.status_code != 200:
        code = data.get("error", data.get("code"))
        if isinstance(code, dict):
            code = code.get("code")
        if code in _TERMINAL:
            _drop(record)
            raise _Failure(_LOGIN)
        raise _Failure("ChatGPT 연결을 갱신하지 못했어요. 잠시 후 다시 시도해 주세요.")
    try:
        renewed = _session(data, session)
        if "id_token" in data:
            claims = _identity(renewed["id_token"], client, None)
            if claims["sub"] != record["subject"]:
                raise _Failure(_VERIFY)
    except Exception:
        # A successful rotation invalidates the old refresh token. Never reuse it.
        _drop(record)
        raise _Failure(_LOGIN) from None
    record["session"] = renewed
    if not _allowed(renewed):
        renewed["confirmed"] = False
    _save(record)
    return renewed


@_public
def access_token(generation: str) -> str:
    with _locked() as record:
        session = _current(record, generation)
        if session["confirmed"] is not True:
            raise _Failure(_CONFIRM)
        now = time.time()
        soonest = session.get("earliest")
        if session["expires"] <= now + 90 and (
            not isinstance(soonest, (int, float)) or soonest <= now
        ):
            session = _refresh(record, session)
        if not _allowed(session):
            raise _Failure(_SCOPE)
        if session["expires"] <= time.time() + 5:
            raise _Failure(_LOGIN)
        return _bearer(session)


def _revoke(record):
    for attempt in range(3):
        if attempt:
            time.sleep(0.25 * 2 ** (attempt - 1))
        try:
            metadata = _get(_ISSUER + "/.well-known/openid-configuration")
            endpoint = metadata.get("revocation_endpoint")
            if (
                metadata.get("issuer") != _ISSUER
                or endpoint != _ISSUER + "/api/accounts/oauth/revoke"
            ):
                return False
            response = _post(
                endpoint,
                dict(
                    token=record["session"]["refresh_token"],
                    token_type_hint="refresh_token",
                    client_id=record["client_id"],
                ),
            )
            if response.status_code < 500:
                return response.status_code == 200
        except (httpx.HTTPError, _Failure):
            continue
    return False


@_public
def logout() -> None:
    global _pending
    _pending = None
    if not _HOME.exists():
        return
    with _locked() as record:
        if not record.get("session"):
            return
        try:
            revoked = _revoke(record)
        except Exception:
            revoked = False
        _drop(record)
        if not revoked:
            raise _Failure(
                "Mac에서 로그아웃했어요. 원격 해제를 확인하지 못했으니 ChatGPT 설정에서 앱 연결을 확인해 주세요."
            )
