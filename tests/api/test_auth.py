import stat
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from immich_dog_tagger.api.app import create_app
from immich_dog_tagger.api.auth import PUBLIC_PATHS, SESSION_COOKIE
from immich_dog_tagger.config import ConfigError, load_config
from immich_dog_tagger.services.auth import (
    FAILED_SIGN_IN_WINDOW_SECONDS,
    MAX_FAILED_SIGN_INS,
    SESSION_LIFETIME_SECONDS,
    AuthService,
    TooManyAttemptsError,
)

PASSWORD = "correct horse"


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", PASSWORD)
    return TestClient(create_app())


def sign_in(client, password=PASSWORD, **kwargs):
    return client.post("/auth/login", json={"password": password}, **kwargs)


def test_everything_is_open_without_a_password(api_client):
    assert api_client.get("/dogs").status_code == 200
    assert api_client.get("/auth/status").json() == {
        "required": False,
        "signed_in": True,
    }


def test_every_route_requires_sign_in_unless_listed_as_public(client):
    """Walks the real routes, so a new one can't be left open by accident."""
    checked = 0
    pending = list(client.app.routes)
    while pending:
        route = pending.pop()
        pending.extend(getattr(getattr(route, "original_router", None), "routes", []))
        if not isinstance(route, APIRoute) or route.path in PUBLIC_PATHS:
            continue
        path = route.path_format
        for name in route.param_convertors:
            path = path.replace(f"{{{name}}}", "1")
        for method in route.methods:
            assert client.request(method, path).status_code == 401, (method, path)
            checked += 1

    assert checked > 40
    assert client.get("/docs").status_code == 401
    assert client.get("/openapi.json").status_code == 401


def test_signing_in_and_out(client):
    assert client.get("/auth/status").json() == {"required": True, "signed_in": False}

    assert sign_in(client).status_code == 200
    assert client.get("/auth/status").json()["signed_in"] is True
    assert client.get("/openapi.json").status_code == 200

    assert client.post("/auth/logout").status_code == 204
    assert client.get("/openapi.json").status_code == 401


def test_wrong_password_sets_no_cookie(client):
    response = sign_in(client, "wrong")

    assert response.status_code == 401
    assert "set-cookie" not in response.headers


def test_session_cookie_attributes(client):
    plain = sign_in(client).headers["set-cookie"].lower()
    assert "httponly" in plain and "samesite=strict" in plain
    assert "secure" not in plain

    https = sign_in(client, headers={"X-Forwarded-Proto": "https"})
    assert "secure" in https.headers["set-cookie"].lower()


def test_health_hides_details_until_signed_in(client):
    assert client.get("/health").json() == {"status": "ok"}

    sign_in(client)
    assert "version" in client.get("/health").json()


def test_cross_origin_writes_are_refused_even_when_signed_in(client):
    sign_in(client)

    for site in ("cross-site", "same-site"):
        response = client.post("/auth/logout", headers={"Sec-Fetch-Site": site})
        assert response.status_code == 403


def test_failed_attempts_are_limited(client):
    for _ in range(MAX_FAILED_SIGN_INS):
        assert sign_in(client, "wrong").status_code == 401

    response = sign_in(client)
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


def test_parallel_attempts_cannot_exceed_the_limit(tmp_path):
    service = AuthService(PASSWORD, tmp_path, clock=Clock())

    def guess(number):
        try:
            return service.sign_in(f"guess {number}")
        except TooManyAttemptsError:
            return "limited"

    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(guess, range(20)))

    assert results.count(None) == MAX_FAILED_SIGN_INS


def test_limit_ends_after_the_window(tmp_path):
    clock = Clock()
    service = AuthService(PASSWORD, tmp_path, clock=clock)
    for _ in range(MAX_FAILED_SIGN_INS):
        service.sign_in("wrong")

    with pytest.raises(TooManyAttemptsError):
        service.sign_in(PASSWORD)

    clock.now += FAILED_SIGN_IN_WINDOW_SECONDS
    assert service.sign_in(PASSWORD)


def test_sessions_expire_and_survive_a_restart(tmp_path):
    clock = Clock()
    token = AuthService(PASSWORD, tmp_path, clock=clock).sign_in(PASSWORD)
    restarted = AuthService(PASSWORD, tmp_path, clock=clock)

    assert restarted.is_valid_session(token)
    clock.now += SESSION_LIFETIME_SECONDS + 1
    assert not restarted.is_valid_session(token)


def test_changing_the_password_signs_everyone_out(tmp_path):
    token = AuthService(PASSWORD, tmp_path).sign_in(PASSWORD)

    assert not AuthService("new password", tmp_path).is_valid_session(token)


@pytest.mark.parametrize("token", [None, "", ".", "x", "9999999999.", "9999999999.é"])
def test_malformed_sessions_are_rejected(tmp_path, token):
    assert not AuthService(PASSWORD, tmp_path).is_valid_session(token)


def test_extending_a_session_breaks_its_signature(client):
    sign_in(client)
    expires, _, signature = client.cookies[SESSION_COOKIE].partition(".")
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE, f"{int(expires) + 1}.{signature}")

    assert client.get("/openapi.json").status_code == 401


def test_session_key_is_private_and_absent_when_auth_is_off(tmp_path):
    AuthService("", tmp_path)
    assert not (tmp_path / "session.key").exists()

    AuthService(PASSWORD, tmp_path)
    assert stat.S_IMODE((tmp_path / "session.key").stat().st_mode) == 0o600


def test_password_can_come_from_a_file(monkeypatch, tmp_path):
    secret = tmp_path / "secret"
    secret.write_text(f"{PASSWORD}\n")
    monkeypatch.setenv("APP_PASSWORD_FILE", str(secret))

    config = load_config(load_env_file=False)
    assert config.app_password == PASSWORD
    assert PASSWORD not in repr(config)


def test_unusable_password_file_is_an_error_not_an_open_server(monkeypatch, tmp_path):
    empty = tmp_path / "empty"
    empty.write_text("\n")

    for path in (tmp_path / "missing", empty):
        monkeypatch.setenv("APP_PASSWORD_FILE", str(path))
        with pytest.raises(ConfigError):
            load_config(load_env_file=False)
