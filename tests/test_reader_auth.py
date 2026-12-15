"""Verify the native reader against actual exports and a themed distribution."""

from __future__ import annotations

import hashlib
import io
import json
import secrets
import shutil
from pathlib import Path
from urllib.parse import urlencode

import pytest

from furatena.cli.main import main, run_command
from furatena.reader import ReaderError, create_app

_ORIGIN = "https://guide.test"
_KEY = secrets.token_urlsafe(32)
_AGENT = secrets.token_urlsafe(32)
_CONFIG = {
    "origin": _ORIGIN,
    "reader_hash": hashlib.sha256(_KEY.encode()).hexdigest(),
    "agent_hash": hashlib.sha256(_AGENT.encode()).hexdigest(),
}


@pytest.fixture
def snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("FURA_OUTPUT_ROOT", "FURA_FROZEN_DIR", "FURA_BASE_PATH", "FURA_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    docs = tmp_path / "content/docs"
    docs.mkdir(parents=True)
    (tmp_path / "docs.yaml").write_text("site:\n  name: Field Guide\nmounts: mounts.yaml\n")
    (tmp_path / "mounts.yaml").write_text(
        "mounts:\n  - id: docs\n    content_root: content\n    default: true\n"
    )
    for slug, policy in [("_index", "public"), ("field", "private"), ("planned", "draft")]:
        (docs / f"{slug}.md").write_text(
            f"---\ntitle: Guide {slug}\nvisibility: {policy}\n---\n\n{slug}-sentinel\n"
        )
    main(
        [
            "--app-root",
            str(tmp_path),
            "export",
            "--audience",
            "reader",
            "--base-url",
            _ORIGIN,
            "--base-path",
            "",
        ]
    )
    return tmp_path / "protected"


def request(app, path="/", method="GET", body=b"", cookie="", bearer="", scheme="https", **env):
    environ = {
        "PATH_INFO": path,
        "REQUEST_METHOD": method,
        "HTTP_HOST": "guide.test",
        "HTTP_ORIGIN": _ORIGIN,
        "HTTP_COOKIE": cookie,
        "HTTP_AUTHORIZATION": "Bearer " + bearer if bearer else "",
        "CONTENT_TYPE": "application/x-www-form-urlencoded",
        "CONTENT_LENGTH": str(len(body)),
        "wsgi.input": io.BytesIO(body),
        "wsgi.url_scheme": scheme,
        **env,
    }
    response = []
    data = b"".join(app(environ, lambda status, headers: response.extend([status, dict(headers)])))
    status, headers = response
    assert "no-store" in headers["Cache-Control"]
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert "WWW-Authenticate" not in headers
    assert b"planned-sentinel" not in data
    if method == "HEAD":
        assert data == b""
    else:
        assert int(headers["Content-Length"]) == len(data)
    return int(status.split()[0]), headers, data


def login(app, destination="/", expected="/", **kwargs):
    body = urlencode({"key": _KEY, "return_to": destination}).encode()
    status, headers, _ = request(app, "/session", "POST", body, **kwargs)
    assert status == 303 and headers["Location"] == expected
    cookie = headers["Set-Cookie"]
    assert cookie.startswith("__Host-guide=") and _KEY not in cookie
    assert all(
        flag in cookie for flag in ("Path=/", "Secure", "HttpOnly", "SameSite=Lax", "Max-Age=")
    )
    assert "Domain" not in cookie
    return cookie.split(";")[0]


def test_reader_requires_exact_origin_and_transport(snapshot):
    direct = create_app(snapshot, **_CONFIG)
    proxy = create_app(snapshot, **_CONFIG, trust_proxy=True)
    for app in [direct, proxy]:
        assert request(app, "/healthz", HTTP_HOST="other", scheme="http")[2] == b"ok"
        assert request(app, HTTP_HOST="other", HTTP_X_FORWARDED_PROTO="https")[0] == 403
    assert request(direct, scheme="http", HTTP_X_FORWARDED_PROTO="https")[0] == 403
    assert request(direct, HTTP_X_FORWARDED_USER="reader")[0] == 401
    for proto in ("", "http", "https,http", "https, https"):
        assert request(proxy, HTTP_X_FORWARDED_PROTO=proto)[0] == 403
    login(proxy, scheme="http", HTTP_X_FORWARDED_PROTO="https")
    for origin in ("", "null", "https://other.test", _ORIGIN + "/"):
        assert request(direct, "/session", "POST", HTTP_ORIGIN=origin)[0] == 403
        assert request(direct, "/logout", "POST", HTTP_ORIGIN=origin)[0] == 403


def test_browser_redirect_rotation_revocation_and_expiry(snapshot, monkeypatch):
    now = [60.0]
    monkeypatch.setattr("furatena.reader.time.monotonic", lambda: now[0])
    app = create_app(snapshot, **_CONFIG, session_seconds=30)
    path = "/docs/field/"
    status, _, form = request(app, path)
    assert status == 401 and b'name="return_to" value="/docs/field/"' in form
    assert b"field-sentinel" not in form
    cookie = login(app, path, path)
    assert b"field-sentinel" in request(app, path, cookie=cookie)[2]
    next_cookie = login(app, cookie=cookie)
    assert next_cookie != cookie and request(app, cookie=cookie)[0] == 401
    assert request(app, "/logout", "POST", cookie=next_cookie, HTTP_ORIGIN="null")[0] == 403
    assert request(app, cookie=next_cookie)[0] == 200
    status, headers, _ = request(app, "/logout", "POST", cookie=next_cookie)
    assert status == 303 and "Max-Age=0" in headers["Set-Cookie"]
    assert request(app, cookie=next_cookie)[0] == 401
    for target in ("//other.test/", "https://other.test/", "/docs/absent/", "/llms.txt", "/admin/"):
        login(app, target)
    cookie = login(app)
    assert request(create_app(snapshot, **_CONFIG), cookie=cookie)[0] == 401
    now[0] += 30
    assert request(app, path, cookie=cookie)[0] == 401


def test_agent_and_browser_scopes_and_immutable_snapshot(snapshot):
    app = create_app(snapshot, **_CONFIG)
    cookie = login(app)
    (snapshot / "docs/field.md").write_text("updated")
    assert b"field-sentinel" in request(app, "/docs/field.md", bearer=_AGENT)[2]
    for path in (
        "/",
        "/docs/",
        "/docs/index.html",
        "/docs/field/",
        "/docs/field/index.fragment.html",
    ):
        assert request(app, path)[0] == 401
        assert request(app, path, cookie=cookie)[0] == 200
        assert request(app, path, bearer=_AGENT)[0] == 403
    for path in (
        "/catalog.json",
        "/search.json",
        "/llms.txt",
        "/llms-full.txt",
        "/llms/docs.txt",
        "/docs/field.md",
        "/docs/field/index.md",
        "/docs/field/index.txt",
    ):
        assert request(app, path)[0] == 401
        assert request(app, path, "HEAD")[0] == 401
        assert request(app, path, cookie=cookie)[0] == 200
        assert request(app, path, cookie=cookie, bearer=_KEY)[0] == 401
        assert request(app, path, "HEAD", bearer=_AGENT)[0] == 200
        assert request(app, path, bearer=_AGENT)[0] == 200
        assert request(app, path, "PUT", bearer=_AGENT)[0] == 405
    for path in (
        "/reader-manifest.json",
        "/.gitignore",
        "/author",
        "/mcp",
        "/../docs/field.md",
        "/docs/planned.md",
    ):
        assert request(app, path, cookie=cookie)[0] == 404
        assert request(app, path, bearer=_AGENT)[0] in (403, 404)
    assert request(app, "/session", "POST", bearer=_AGENT)[0] == 403
    assert request(app, "/session", "POST", f"key={_AGENT}".encode())[0] == 401
    for body in (b"", b"key=a&key=b", b"x=y", b"key=" + b"x" * 300, b"key=%FF"):
        assert request(app, "/session", "POST", body)[0] == 400


def test_themed_host_exposes_only_reviewed_login_assets(snapshot):
    root = snapshot.parent / "host"
    root.mkdir()
    shutil.copyfile(snapshot / "reader-manifest.json", root / "reader-manifest.json")
    www = shutil.copytree(
        snapshot,
        root / "www",
        ignore=shutil.ignore_patterns("*.fragment.html", "reader-manifest.json"),
    )
    shutil.copyfile(www / "docs/index.html", www / "index.html")
    (root / "application.py").write_text("outside")
    for file in (
        "login.css",
        "pixel-display-OFL.txt",
        "guide.css",
        "guide.js",
        "login.html",
        "retry.html",
    ):
        (www / file).write_text(f"{file}<!-- reader-return -->")
    (www / "fulltext.json").write_text('[{"url": "/docs/field/"}]')
    app = create_app(root, **_CONFIG)
    assert request(app)[2] == b"login.html"
    assert request(app, "/session", "POST", b"key=bad")[2] == b"retry.html"
    cookie = login(app)
    assert request(app, cookie=cookie)[2] == request(app, "/docs/", cookie=cookie)[2]
    for path in ("/guide.css", "/guide.js", "/login.html", "/retry.html"):
        assert request(app, path)[0] == 401
        assert request(app, path, cookie=cookie)[0] == 200
        assert request(app, path, bearer=_AGENT)[0] == 403
    assert request(app, "/login.css")[0] == 200
    assert request(app, "/pixel-display-OFL.txt")[0] == 200
    assert request(app, "/application.py", cookie=cookie)[0] == 404
    assert request(app, "/fulltext.json", bearer=_AGENT)[0] == 200


def test_rate_limits_ignore_forwarded_identities(snapshot, monkeypatch):
    now = [120.0]
    monkeypatch.setattr("furatena.reader.time.monotonic", lambda: now[0])
    app = create_app(snapshot, **_CONFIG)
    for index in range(20):
        assert (
            request(app, "/session", "POST", b"key=wrong", HTTP_X_FORWARDED_FOR=str(index))[0]
            == 401
        )
    assert request(app, "/session", "POST", b"key=wrong")[0] == 429
    for _ in range(300):
        assert request(app, "/llms.txt", bearer="wrong")[0] == 401
    assert request(app, "/llms.txt", bearer=_AGENT)[0] == 429
    now[0] += 60
    login(app)
    assert request(app, "/llms.txt", bearer=_AGENT)[0] == 200


def test_invalid_configuration_fails_closed(snapshot, monkeypatch):
    for options in (
        {"origin": "http://guide.test"},
        {"origin": _ORIGIN + "/path"},
        {"session_seconds": 0},
        {"trust_proxy": "false"},
        {"reader_hash": _CONFIG["agent_hash"]},
        {"agent_hash": ""},
    ):
        with pytest.raises(ReaderError):
            create_app(snapshot, **(_CONFIG | options))
    monkeypatch.setenv("GUIDE_ORIGIN", _ORIGIN)
    monkeypatch.setenv("READER_HASH", _KEY)
    monkeypatch.setenv("AGENT_HASH", _CONFIG["agent_hash"])
    result = run_command(["reader", str(snapshot), "--trust-proxy"])
    assert result and not result.ok and _KEY not in result.summary and "SHA-256" in result.summary


def test_invalid_snapshot_fails_closed(snapshot):
    marker = snapshot / "reader-manifest.json"
    original = marker.read_bytes()
    for case in ("audience", "team", "admin", "traversal", "draft"):
        data = json.loads(original)
        if case == "audience":
            data["audience"] = "other"
        elif case == "team":
            data["mounts"]["docs"]["teams"] = ["private"]
        elif case == "admin":
            data["pages"][0]["access"]["admin_only"] = True
        elif case == "draft":
            data["pages"][0]["visibility"] = data["pages"][0]["access"]["visibility"] = "draft"
        else:
            data["pages"][0]["url"] = "/../"
        marker.write_text(json.dumps(data))
        with pytest.raises(ReaderError):
            create_app(snapshot, **_CONFIG)
    marker.write_bytes(original)
    extra = snapshot / "unexpected.md"
    extra.write_text("excluded")
    with pytest.raises(ReaderError):
        create_app(snapshot, **_CONFIG)
    extra.unlink()
    extra.symlink_to(marker)
    with pytest.raises(ReaderError):
        create_app(snapshot, **_CONFIG)
    extra.unlink()
    (snapshot / "search.json").write_text('{"entries":[{"url":"/other/"}]}')
    with pytest.raises(ReaderError):
        create_app(snapshot, **_CONFIG)
    marker.unlink()
    with pytest.raises(ReaderError):
        create_app(snapshot, **_CONFIG)
