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


def _directory(*accounts):
    return json.dumps({"schema_version": 1, "accounts": list(accounts)})


def _personal(app, key):
    code, headers, _ = request(app, "/session", "POST", urlencode({"key": key}).encode())
    assert code == 303
    return headers["Set-Cookie"].split(";")[0]


def _account_app(snapshot, **kwargs):
    return create_app(snapshot, origin=_ORIGIN, agent_hash=_CONFIG["agent_hash"], **kwargs)


def test_personal_login_and_identity_scope(snapshot):
    legacy = create_app(snapshot, **_CONFIG)
    assert request(legacy, "/me.json", cookie=login(legacy))[0] == 404
    alice = {"id": "alice", "key_hash": _CONFIG["reader_hash"]}
    app = _account_app(snapshot, accounts_json=_directory(alice))
    cookie = login(app, "/docs/field/", "/docs/field/")
    assert request(app, "/me.json")[0] == 401
    assert request(app, "/me.json", cookie=cookie, bearer=_AGENT)[0] == 403
    assert request(app, "/me.json", "POST", cookie=cookie)[0] == 405
    assert request(app, "/me.json", "HEAD", cookie=cookie)[0] == 200
    code, headers, body = request(app, "/me.json", cookie=cookie)
    assert code == 200 and headers["Content-Type"] == "application/json"
    assert json.loads(body) == {"id": "alice"}
    assert request(app, "/docs/field.md", bearer=_KEY)[0] == 401
    assert request(app, "/docs/field.md", bearer=_AGENT)[0] == 200
    assert request(app, "/session", "POST", f"key={_AGENT}".encode())[0] == 401
    assert request(app, "/me.json", cookie=cookie, HTTP_X_FORWARDED_USER="bob")[2] == body
    assert request(app, "/logout", "POST", cookie=cookie)[0] == 303
    assert request(app, "/me.json", cookie=cookie)[0] == 401


def test_expiration_is_absolute_and_selective(snapshot, monkeypatch):
    from datetime import datetime

    deadline = "2030-01-01T00:00:00Z"
    now = [datetime.fromisoformat(deadline).timestamp() - 1]
    monkeypatch.setattr("furatena.reader_accounts.time.time", lambda: now[0])
    other = secrets.token_urlsafe(32)
    alice = {"id": "alice", "key_hash": _CONFIG["reader_hash"]}
    bob = {
        "id": "bob",
        "key_hash": hashlib.sha256(other.encode()).hexdigest(),
        "expires_at": deadline,
    }
    app = _account_app(snapshot, accounts_json=_directory(alice, bob))
    a = login(app)
    b = _personal(app, other)
    assert json.loads(request(app, "/me.json", cookie=b)[2]) == {"id": "bob"}
    now[0] += 1
    for path in ("/me.json", "/docs/field/", "/docs/field.md", "/search.json"):
        assert request(app, path, cookie=b)[0] == 401
        assert request(app, path, cookie=a)[0] == 200
    assert request(app, "/session", "POST", f"key={other}".encode())[0] == 401
    assert request(app, "/search.json", bearer=_AGENT)[0] == 200


def test_directory_validation_rejects_mixed_modes_and_ambiguous_credentials(snapshot):
    alice = {"id": "alice", "key_hash": _CONFIG["reader_hash"]}
    valid = _directory(alice)
    for raw in (
        "",
        "{}",
        "[]",
        "null",
        valid.replace('"schema_version": 1', '"schema_version":true'),
        valid.replace('"id":', '"id":"other","id":'),
        _directory(alice, {**alice, "id": "bob"}),
        _directory(alice, {**alice, "key_hash": "2" * 64}),
        _directory({**alice, "key_hash": _CONFIG["agent_hash"]}),
        _directory({**alice, "key_hash": _KEY}),
        _directory({**alice, "enabled": 1}),
        _directory({**alice, "expires_at": "2029-02-29T00:00:00Z"}),
        _directory({**alice, "expires_at": None}),
        _directory({**alice, "id": "a/b"}),
        _directory({**alice, "id": "A" * 65}),
        _directory({**alice, "admin": True}),
    ):
        with pytest.raises(ReaderError) as failure:
            _account_app(snapshot, accounts_json=raw)
        assert _KEY not in str(failure.value) and alice["key_hash"] not in str(failure.value)
    with pytest.raises(ReaderError):
        _account_app(snapshot)
    for mode in (
        {"reader_hash": _CONFIG["reader_hash"]},
        {"reader_hash": ""},
        {"accounts_file": snapshot},
    ):
        with pytest.raises(ReaderError):
            _account_app(snapshot, accounts_json=valid, **mode)
    for raw in (_directory(), _directory({**alice, "enabled": False})):
        app = _account_app(snapshot, accounts_json=raw)
        assert request(app, "/session", "POST", f"key={_KEY}".encode())[0] == 401


def test_file_lifecycle_uses_native_cli_without_affecting_other_readers(snapshot, capsys):
    directory = snapshot.parent / "accounts.json"
    files = [snapshot.parent / name for name in ("alice.key", "bob.key", "new.key")]
    args = ["--accounts-file", str(directory)]
    capsys.readouterr()
    for name, path in zip(("alice", "bob"), files[:2], strict=True):
        main(["reader-account", "add", name, *args, "--key-file", str(path)])
        assert path.stat().st_mode & 0o777 == 0o600
    assert directory.stat().st_mode & 0o777 == 0o600
    app = _account_app(snapshot, accounts_file=directory)
    a1, a2 = (_personal(app, files[0].read_text()) for _ in range(2))
    b = _personal(app, files[1].read_text())
    assert json.loads(request(app, "/me.json", cookie=a1)[2]) == {"id": "alice"}
    assert json.loads(request(app, "/me.json", cookie=b)[2]) == {"id": "bob"}
    main(["reader-account", "rotate", "alice", *args, "--key-file", str(files[2])])
    for old in (a1, a2):
        assert request(app, "/docs/field/", cookie=old)[0] == 401
    assert request(app, "/session", "POST", b"key=" + files[0].read_bytes())[0] == 401
    a3 = _personal(app, files[2].read_text())
    assert request(app, "/docs/field/", cookie=a3)[0] == 200
    assert request(app, "/me.json", cookie=b)[0] == 200
    main(["reader-account", "revoke", "alice", *args])
    assert request(app, "/docs/field/", cookie=a3)[0] == 401
    assert request(app, "/session", "POST", b"key=" + files[2].read_bytes())[0] == 401
    assert request(app, "/me.json", cookie=b)[0] == 200
    assert request(app, "/llms.txt", bearer=_AGENT)[0] == 200
    out, err = capsys.readouterr()
    for path in files:
        key = path.read_text()
        assert len(key) >= 43 and key == key.strip()
        assert key not in out + err + directory.read_text()
        assert hashlib.sha256(key.encode()).hexdigest() not in out + err


def test_provisioning_errors_preserve_existing_files(snapshot):
    root = snapshot.parent
    directory = root / "accounts.json"
    key = root / "alice.key"
    unused = root / "unused.key"
    args = ["--accounts-file", str(directory)]
    main(["reader-account", "add", "alice", *args, "--key-file", str(key)])
    before = directory.read_bytes(), key.read_bytes()
    for action, name, extras in (
        ("add", "alice", ["--key-file", str(unused)]),
        ("add", "bob", ["--key-file", str(key)]),
        ("add", "bob", ["--key-file", str(directory)]),
        ("rotate", "unknown", ["--key-file", str(unused)]),
        ("rotate", "alice", ["--key-file", str(key)]),
        ("rotate", "alice", ["--key-file", str(unused), "--expires-at", "2000-01-01T00:00:00Z"]),
        ("revoke", "unknown", []),
        ("revoke", "alice", ["--key-file", str(unused)]),
        ("add", "bob", []),
    ):
        result = run_command(["reader-account", action, name, *args, *extras])
        assert result and not result.ok
        assert before == (directory.read_bytes(), key.read_bytes())
        assert not unused.exists()


def test_file_missing_corrupt_or_symlinked_invalidates_sessions(snapshot):
    directory = snapshot.parent / "accounts.json"
    valid = _directory({"id": "alice", "key_hash": _CONFIG["reader_hash"]})
    backup = directory.with_suffix(".backup")
    backup.write_text(valid)
    for issue in ("missing", "malformed", "symlink", "agent-collision"):
        directory.write_text(valid)
        app = _account_app(snapshot, accounts_file=directory)
        cookie = login(app)
        directory.unlink()
        if issue == "symlink":
            directory.symlink_to(backup)
        elif issue == "malformed":
            directory.write_text("{")
        elif issue == "agent-collision":
            directory.write_text(_directory({"id": "alice", "key_hash": _CONFIG["agent_hash"]}))
        with pytest.raises(ReaderError):
            _account_app(snapshot, accounts_file=directory)
        assert request(app, "/docs/field/", cookie=cookie)[0] == 503
        assert request(app, "/llms.txt", bearer=_AGENT)[0] == 503
        assert request(app, "/session", "POST", f"key={_KEY}".encode())[0] == 503
        assert request(app, "/healthz")[0] == 200
        directory.unlink(missing_ok=True)
        directory.write_text(valid)
        assert request(app, "/docs/field/", cookie=cookie)[0] == 401
        login(app)


@pytest.fixture
def team_editions(snapshot):
    root = snapshot.parent
    for team in ("blue", "red"):
        (root / f"content/docs/{team}.md").write_text(
            f"---\ntitle: {team} chapter\nvisibility: private\naccess: {{teams: [{team}]}}\n---\n\n{team}-marker\n"
        )
    editions = {}
    for names in (("red",), ("blue",), ("blue", "red")):
        main(
            [
                "--app-root",
                str(root),
                "export",
                "--audience",
                "reader",
                "--base-path",
                "",
                "--base-url",
                _ORIGIN,
                *(arg for name in names for arg in ("--team", name)),
            ]
        )
        editions[names] = root / ("protected-" + "+".join(names))
    return editions


def test_only_exact_membership_selects_files(snapshot, team_editions):
    directory = snapshot.parent / "accounts.json"
    keys = {}
    for groups in ((), *team_editions):
        name = "-".join(groups) or "baseline"
        key = snapshot.parent / (name + ".key")
        main(
            [
                "reader-account",
                "add",
                name,
                "--accounts-file",
                str(directory),
                "--key-file",
                str(key),
                *(arg for group in reversed(groups) for arg in ("--team", group)),
            ]
        )
        keys[groups] = key.read_text()
    app = _account_app(snapshot, accounts_file=directory, team_snapshots=team_editions)
    sessions = {names: _personal(app, key) for names, key in keys.items()}
    for groups, cookie in sessions.items():
        expected = {"id": "-".join(groups) or "baseline"}
        if groups:
            expected["teams"] = list(groups)
        assert json.loads(request(app, "/me.json", cookie=cookie)[2]) == expected
        for team in ("red", "blue"):
            for suffix in (
                "/",
                "/index.html",
                "/index.fragment.html",
                ".md",
                "/index.md",
                "/index.txt",
            ):
                code, _, data = request(
                    app,
                    "/docs/" + team + suffix,
                    cookie=cookie,
                    HTTP_X_FORWARDED_TEAMS=team,
                    QUERY_STRING="team=" + team,
                )
                assert code == (200 if team in groups else 404)
                assert ((team + "-marker").encode() in data) == (team in groups)
            for path in (
                "/catalog.json",
                "/search.json",
                "/llms-full.txt",
                "/llms.txt",
                "/llms/docs.txt",
            ):
                code, _, data = request(app, path, cookie=cookie)
                marker = (
                    team + "-marker" if path == "/llms-full.txt" else "/docs/" + team
                ).encode()
                assert code == 200 and (marker in data) == (team in groups)
                code, _, agent_data = request(app, path, cookie=cookie, bearer=_AGENT)
                assert code == 200 and marker not in agent_data
            assert request(app, "/docs/" + team + ".md", cookie=cookie, bearer=_AGENT)[0] == 404
    partial = _account_app(
        snapshot, accounts_file=directory, team_snapshots={("red",): team_editions[("red",)]}
    )
    code, headers, _ = request(
        partial, "/session", "POST", urlencode({"key": keys[("blue", "red")]}).encode()
    )
    assert code == 401 and "Set-Cookie" not in headers
    assert request(partial, "/docs/red/", cookie=_personal(partial, keys[("red",)]))[0] == 200


def test_membership_reassignment_revokes_only_changed_reader(snapshot, team_editions):
    root = snapshot.parent
    directory = root / "accounts.json"
    opts = ["--accounts-file", str(directory)]
    for name in ("alice", "bob"):
        main(
            ["reader-account", "add", name, *opts, "--key-file", str(root / name), "--team", "blue"]
        )
    app = _account_app(snapshot, accounts_file=directory, team_snapshots=team_editions)
    key = (root / "alice").read_text()
    alice = _personal(app, key)
    bob = _personal(app, (root / "bob").read_text())
    assert request(app, "/docs/blue/", cookie=alice)[0] == 200
    for invalid in (
        [],
        ["--clear-teams", "--team", "red"],
        ["--team", "red", "--team", "red"],
        ["--team", "../red"],
    ):
        result = run_command(["reader-account", "set-teams", "alice", *opts, *invalid])
        assert result and not result.ok
    assert request(app, "/docs/blue/", cookie=alice)[0] == 200
    main(["reader-account", "set-teams", "alice", *opts, "--team", "red"])
    assert request(app, "/docs/blue/", cookie=bob)[0] == 200
    assert request(app, "/me.json", cookie=alice)[0] == 401
    alice = _personal(app, key)
    assert request(app, "/docs/blue/", cookie=alice)[0] == 404
    assert request(app, "/docs/red/", cookie=alice)[0] == 200
    main(["reader-account", "rotate", "alice", *opts, "--key-file", str(root / "updated")])
    assert request(app, "/me.json", cookie=alice)[0] == 401
    newkey = (root / "updated").read_text()
    alice = _personal(app, newkey)
    assert json.loads(request(app, "/me.json", cookie=alice)[2])["teams"] == ["red"]
    main(["reader-account", "set-teams", "alice", *opts, "--clear-teams"])
    assert request(app, "/docs/red/", cookie=alice)[0] == 401
    alice = _personal(app, newkey)
    assert json.loads(request(app, "/me.json", cookie=alice)[2]) == {"id": "alice"}
    assert request(app, "/docs/red/", cookie=alice)[0] == 404
    assert request(app, "/docs/blue/", cookie=bob)[0] == 200


def test_team_markers_cannot_be_swapped_or_downgraded(snapshot, team_editions):
    red = team_editions[("red",)]
    both = team_editions[("blue", "red")]
    for mapping in (
        {("blue",): red},
        {("red",): snapshot},
        {(): snapshot},
        {("red", "blue"): both, ("blue", "red"): both},
        {("blue", "blue"): both},
    ):
        with pytest.raises(ReaderError):
            create_app(snapshot, team_snapshots=mapping, **_CONFIG)
    with pytest.raises(ReaderError):
        create_app(red, **_CONFIG)
    marker = red / "reader-manifest.json"
    for scope in ("mount", "page", "manifest"):
        data = json.loads(marker.read_text())
        original = marker.read_text()
        if scope == "mount":
            data["mounts"]["docs"]["teams"] = ["blue"]
        elif scope == "page":
            data["pages"][0]["access"]["teams"] = ["blue"]
        else:
            data["schema_version"] = 1
        marker.write_text(json.dumps(data))
        with pytest.raises(ReaderError):
            create_app(snapshot, team_snapshots=team_editions, **_CONFIG)
        marker.write_text(original)
    for groups in ("red", ["red", "red"], [""], ["red+blue"], None, ["red", 1]):
        raw = _directory({"id": "alice", "key_hash": _CONFIG["reader_hash"], "teams": groups})
        with pytest.raises(ReaderError):
            _account_app(snapshot, accounts_json=raw, team_snapshots=team_editions)


def test_reader_audit_correlates_decisions_without_recording_inputs(snapshot):
    from furatena.reader_audit import JsonLinesAuditStream

    stream = io.StringIO()
    sink = JsonLinesAuditStream(stream)
    directory = _directory({"id": "alex", "key_hash": _CONFIG["reader_hash"]})
    app = _account_app(snapshot, accounts_json=directory, audit_store=sink)
    assert "X-Furatena-Audit-Id" not in request(app, "/healthz")[1]
    assert not stream.getvalue()
    expected = []

    def probe(path, actor, status, **kwargs):
        code, headers, _ = request(
            app,
            path,
            HTTP_X_FURATENA_AUDIT_ID="spoofed-id",
            HTTP_X_FORWARDED_USER="spoofed-user",
            HTTP_USER_AGENT="spoofed-browser",
            QUERY_STRING="s=secret-query",
            REMOTE_ADDR="192.0.2.88",
            **kwargs,
        )
        event = json.loads(stream.getvalue().splitlines()[-1])
        assert code == status == event["status"]
        assert event["event_id"] == headers["X-Furatena-Audit-Id"] == event["correlation_id"]
        assert event["event_type"] == "furatena.reader.audit"
        assert event["actor"] == actor
        assert event["timestamp"] > 0
        assert event["event_id"] not in expected
        expected.append(event["event_id"])
        assert event["outcome"] == ("allow" if code < 400 else "deny")
        if code != 200:
            assert "document_ref" not in event
        return headers, event

    probe("/docs/field/", "anonymous", 401)
    probe("/session", "anonymous", 401, method="POST", body=b"key=invalid-key")
    probe("/session", "anonymous", 403, method="POST", HTTP_ORIGIN="https://untrusted.invalid")
    probe("/private-name", "anonymous", 405, method="spoofed-method")
    probe("/catalog.json", "anonymous", 401, bearer="fake-agent-key")
    headers, event = probe(
        "/session", "reader:alex", 303, method="POST", body=b"key=" + _KEY.encode()
    )
    cookie = headers["Set-Cookie"].split(";")[0]
    assert event["action"] == "reader.login"
    _, event = probe("/docs/field/", "reader:alex", 200, cookie=cookie)
    reference = event["document_ref"]
    for suffix in ("/index.html", "/index.fragment.html", "/index.md", "/index.txt", ".md"):
        _, event = probe("/docs/field" + suffix, "reader:alex", 200, cookie=cookie)
        assert event["document_ref"] == reference
    _, event = probe("/docs/field.md", "agent", 200, bearer=_AGENT, method="HEAD")
    assert event["method"] == "HEAD" and event["document_ref"] == reference
    probe("/docs/field/", "agent", 403, cookie=cookie, bearer=_AGENT)
    probe("/secret-missing-route.md", "reader:alex", 404, cookie=cookie)
    for path, kind in (
        ("/search.json", "search"),
        ("/me.json", "identity"),
        ("/llms-full.txt", "text"),
        ("/catalog.json", "catalog"),
    ):
        _, event = probe(path, "reader:alex", 200, cookie=cookie)
        assert event["target"] == kind and "document_ref" not in event
    _, event = probe("/logout", "reader:alex", 303, method="POST", cookie=cookie)
    assert event["action"] == "reader.logout"
    assert event["session_effects"] == [{"actor": "reader:alex", "reason": "logout"}]
    probe("/docs/field.md", "anonymous", 401, cookie=cookie)
    app = _account_app(snapshot, accounts_json=directory, audit_store=sink)
    _, event = probe("/docs/field.md", "agent", 200, bearer=_AGENT)
    assert event["document_ref"] == reference
    log = stream.getvalue()
    assert len(log.splitlines()) == len(expected)
    for private in (
        _KEY,
        _AGENT,
        _CONFIG["reader_hash"],
        _CONFIG["agent_hash"],
        "__Host-guide",
        cookie.split("=")[1],
        "field-sentinel",
        "docs/field",
        "Guide field",
        "secret-query",
        "spoofed-",
        "fake-agent-key",
        "invalid-key",
        "192.0.2.88",
        "private-name",
        "secret-missing-route",
        "untrusted.invalid",
    ):
        assert private not in log
    result = run_command(["reader-audit-ref", str(snapshot), reference, "--json"])
    assert result and result.ok and result.data["url"] == "/docs/field/"


def test_audit_edition_lookup_and_membership_transition(snapshot, team_editions):
    from furatena.catalog.audit_store import InMemoryAuditStore
    from furatena.reader_audit import resolve_document_reference

    audit = InMemoryAuditStore()
    directory = snapshot.parent / "members.json"
    alice = {"id": "alex", "key_hash": _CONFIG["reader_hash"]}
    directory.write_text(_directory(alice))
    app = _account_app(
        snapshot, accounts_file=directory, team_snapshots=team_editions, audit_store=audit
    )
    baseline = login(app)
    request(app, "/docs/field/", cookie=baseline)
    base_ref = audit.query()[-1]["document_ref"]
    directory.write_text(_directory({**alice, "teams": ["blue"]}))
    assert request(app, "/docs/field/", cookie=baseline)[0] == 401
    event = audit.query()[-1]
    assert event["session_effects"] == [{"actor": "reader:alex", "reason": "membership_changed"}]
    assert "document_ref" not in event
    cookie = login(app)
    request(app, "/docs/field/", cookie=cookie)
    team_ref = audit.query()[-1]["document_ref"]
    assert team_ref != base_ref
    assert resolve_document_reference(team_editions[("blue",)], team_ref) == "/docs/field/"
    with pytest.raises(ValueError):
        resolve_document_reference(snapshot, team_ref)
    directory.write_text(_directory({**alice, "enabled": False}))
    request(app, "/me.json", cookie=cookie)
    assert audit.query()[-1]["session_effects"][0]["reason"] == "revoked"
    assert not any("blue" in json.dumps(e) for e in audit.query())


def test_audit_expiry_limits_and_invalid_directory(snapshot, monkeypatch):
    from furatena.catalog.audit_store import InMemoryAuditStore

    clock = [120.0]
    monkeypatch.setattr("furatena.reader.time.monotonic", lambda: clock[0])
    audit = InMemoryAuditStore()
    path = snapshot.parent / "accounts.json"
    path.write_text(_directory({"id": "alice", "key_hash": _CONFIG["reader_hash"]}))
    app = _account_app(snapshot, accounts_file=path, audit_store=audit, session_seconds=20)
    cookie = login(app)
    clock[0] += 20
    assert request(app, cookie=cookie)[0] == 401
    assert audit.query()[-1]["session_effects"][0]["reason"] == "session_expired"
    cookie = login(app)
    for _ in range(19):
        request(app, "/session", "POST", b"key=no")
    assert audit.query()[-1]["reason"] == "rate_limited"
    path.write_text("{")
    assert request(app, cookie=cookie)[0] == 503
    last = audit.query()[-1]
    assert last["reason"] == "directory_unavailable" and last["outcome"] == "error"
    assert last["session_effects"][0]["reason"] == "directory_unavailable"


def test_unavailable_audit_aborts_login_reads_and_operator_mutations(snapshot):
    from furatena.reader_accounts import AccountError, update_account
    from furatena.reader_audit import JsonLinesAuditStream

    stream = io.StringIO()
    sink = JsonLinesAuditStream(stream)
    app = create_app(snapshot, **_CONFIG, audit_store=sink)
    cookie = login(app)
    stream.close()
    for path, method, body in (
        ("/session", "POST", b"key=" + _KEY.encode()),
        ("/docs/field/", "GET", b""),
        ("/logout", "POST", b""),
    ):
        code, headers, data = request(app, path, method, body, cookie=cookie)
        assert code == 503 and not data
        assert not {"X-Furatena-Audit-Id", "Location", "Set-Cookie"} & headers.keys()
    assert request(app, "/healthz")[0] == 200
    directory = snapshot.parent / "directory.json"
    keyfile = snapshot.parent / "alice.key"
    with pytest.raises(AccountError):
        update_account("add", "alice", accounts_file=directory, key_file=keyfile, audit_store=sink)
    assert not keyfile.exists() and not directory.exists()


def test_account_auditing_uses_private_files_and_json_only_stdout(snapshot, capsys):
    from furatena.catalog.audit_store import JsonLinesAuditStore

    capsys.readouterr()
    directory = snapshot.parent / "members.json"
    keyfile = snapshot.parent / "new.key"
    logfile = snapshot.parent / "private.jsonl"
    opts = ["--accounts-file", str(directory)]
    main(
        [
            "reader-account",
            "add",
            "alex",
            *opts,
            "--key-file",
            str(keyfile),
            "--audit-file",
            str(logfile),
        ]
    )
    assert logfile.stat().st_mode & 0o777 == 0o600
    capsys.readouterr()
    main(["reader-account", "set-teams", "alex", *opts, "--team", "private-team", "--audit-stdout"])
    event = json.loads(capsys.readouterr().out)
    assert event["account_id"] == "alex" and "private-team" not in json.dumps(event)
    with pytest.raises(SystemExit):
        main(["reader-account", "revoke", "invalid/id", *opts, "--audit-stdout"])
    out, err = capsys.readouterr()
    assert json.loads(out)["outcome"] == "deny" and "invalid/id" not in out and err
    main(["reader-account", "revoke", "alex", *opts, "--audit-file", str(logfile)])
    assert [r["action"] for r in JsonLinesAuditStore(logfile).query()] == [
        "reader.account.add",
        "reader.account.revoke",
    ]
    key = keyfile.read_text()
    assert (
        key not in logfile.read_text()
        and hashlib.sha256(key.encode()).hexdigest() not in logfile.read_text()
    )
    with pytest.raises(ReaderError):
        create_app(snapshot, **_CONFIG, audit_store=JsonLinesAuditStore(snapshot / "logs.jsonl"))
    before = directory.read_bytes()
    result = run_command(
        ["reader-account", "revoke", "alex", *opts, "--audit-file", str(directory)]
    )
    assert result and not result.ok and before == directory.read_bytes()


def test_retained_reader_records_survive_restart_and_never_serve_log_files(snapshot):
    from furatena.reader_audit import JsonLinesAuditStream
    from furatena.reader_retention import SQLiteReaderAuditStore

    stream = io.StringIO()
    path = snapshot.parent / "private" / "access.sqlite"
    with SQLiteReaderAuditStore(path, mirror=JsonLinesAuditStream(stream)) as store:
        app = create_app(snapshot, **_CONFIG, audit_store=store)
        cookie = login(app)
        for protected in ("/private/access.sqlite", "/access.sqlite", "/reader-audit"):
            assert request(app, protected, cookie=cookie)[0] == 404
        code, headers, _ = request(
            app, "/docs/field.md", bearer=_AGENT, QUERY_STRING="key=leak-marker"
        )
        assert code == 200
        identifier = headers["X-Furatena-Audit-Id"]
        mirrored = json.loads(stream.getvalue().splitlines()[-1])
        assert store.query(event_id=identifier) == [mirrored]
        assert mirrored["actor"] == "agent"
        assert "leak-marker" not in stream.getvalue()
        assert _AGENT not in stream.getvalue() and _KEY not in stream.getvalue()
        assert b"field-sentinel" not in path.read_bytes()
    code, headers, body = request(app, "/docs/field.md", cookie=cookie)
    assert code == 503 and not body and "X-Furatena-Audit-Id" not in headers
    with SQLiteReaderAuditStore(path) as reopened:
        assert reopened.query(event_id=identifier) == [mirrored]
