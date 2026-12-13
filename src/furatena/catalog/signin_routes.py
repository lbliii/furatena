"""Opt-in account pages on the frozen team host. No credentials in browser JavaScript."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from html import escape
from urllib.parse import urlsplit

from chirp.app import App
from chirp.http.request import Request
from chirp.http.response import Response

from furatena.catalog.signin_provider import ROOT
from furatena.catalog.signin_store import SignIn
from furatena.catalog.team_store import TeamError

_SESSION = "__Host-fura-person"
_FLOW = "__Host-fura-flow"
_HEADERS = (
    ("Cache-Control", "private, no-store"),
    ("Referrer-Policy", "same-origin"),
    ("X-Robots-Tag", "noindex, nofollow"),
    ("X-Frame-Options", "DENY"),
    (
        "Content-Security-Policy",
        "default-src 'none'; style-src 'self'; base-uri 'none'; frame-ancestors 'none'",
    ),
)
_CSS = """
:root{color-scheme:light dark;--bg:#eff7f4;--fg:#113c37;--muted:#486762;--surface:#fff;--accent:#086353;--line:#c6dbd3}
@media(prefers-color-scheme:dark){:root{--bg:#071715;--fg:#eefaf6;--muted:#abc9c2;--surface:#102823;--accent:#84edca;--line:#325149}}
*{box-sizing:border-box}body{background:var(--bg);color:var(--fg);font:16px/1.55 system-ui;margin:0}
main{margin:7vh auto;width:min(36rem,90%);padding-bottom:4rem}h1{line-height:1.14;letter-spacing:-.04em;margin:2rem 0 .65rem}
a{color:var(--accent)}header a{font-weight:650;text-decoration:none}p,summary{color:var(--muted)}
button,input,textarea{font:inherit;border:1px solid var(--line);background:var(--surface);color:inherit;
width:100%;border-radius:8px;padding:.64rem .9rem;margin:.3rem 0 .8rem}
button{cursor:pointer;font-weight:550}button:hover{border-color:var(--accent)}
.primary{background:var(--accent);color:var(--bg)}details{border-top:1px solid var(--line);padding:1rem 0}
summary{cursor:pointer;overflow-wrap:anywhere}textarea{resize:vertical}label{display:block;margin-top:.8rem}
"""


def _page(body: str, status: int = 200) -> Response:
    return Response(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>Contributor workspace · Furatena</title><link rel="stylesheet" href="{ROOT}/style.css">'
        f'<main><header><a href="/">Furatena</a> / Contributor workspace</header>{body}</main></html>',
        headers=_HEADERS,
        status=status,
    )


def _redirect(url: str) -> Response:
    return Response("", status=303, headers=(*_HEADERS, ("Location", url)))


def _button(path: str, label: str, primary: bool = False) -> str:
    style = ' class="primary"' if primary else ""
    return f'<form method="post" action="{ROOT}/{path}"><button{style}>{label}</button></form>'


def _home(auth: SignIn, token: str, document: str) -> Response:
    context = auth.context(token)
    if not context:
        body = "<h1>Sign in to contribute</h1><p>Save private drafts. Public guides remain open to everyone.</p>"
        if "github" in auth.providers:
            body += _button("github/start", "Continue with GitHub", True)
        if "work" in auth.providers:
            body += _button("work/start", "Continue with company SSO")
        return _page(body)
    space = {"workspace_id": context["home"]}
    work = context["provider"] == "work"
    name = escape(context["name"])
    body = f"<h1>My drafts</h1><p>{name} · {'Company SSO' if work else 'GitHub'}"
    if context["linked"]:
        body += " · Connected profile"
    body += "</p>"
    if work:
        body += "<p>Current and future members of this workspace can read all drafts and their history.</p>"
    else:
        body += "<p>Only you can read these drafts. Open a pull request in the source repository to propose a public change.</p>"
    docs = auth.action(token, "documents", space)["documents"]
    for item in docs:
        body += f'<p><a href="{ROOT}?draft={item["document_id"]}">{escape(item["title"])}</a> · Revision {item["revision"]}</p>'
    title = content = hidden = ""
    if document:
        draft = auth.action(token, "read", {**space, "document_id": document})
        title = escape(draft["title"])
        content = escape(draft["body"])
        hidden = (
            f'<input type="hidden" name="document_id" value="{escape(document)}">'
            f'<input type="hidden" name="revision" value="{draft["revision"]}">'
        )
    body += (
        f'<form action="{ROOT}/draft" method="post">{hidden}'
        f'<input type="hidden" name="workspace_id" value="{context["home"]}">'
        f'<label>Title<input name="title" required maxlength="100" value="{title}"></label>'
        f'<label>Markdown<textarea name="body" rows="7" required maxlength="65536">{content}</textarea></label>'
        f'<button class="primary">{"Save work draft" if work else "Save private draft"}</button></form>'
    )
    if not work and "work" in auth.providers and not context["linked"]:
        body += "<p>Connect a new work identity to this profile. Your personal and work drafts stay separate.</p>"
        body += _button("work/connect", "Connect work account")
    body += _button("logout", "Sign out")
    return _page(body)


def register_signin(app: App, auth: SignIn) -> None:
    origin = next(iter(auth.providers.values())).origin
    host = urlsplit(origin).netloc

    def session(request: Request) -> str:
        if request.headers.get("host", "").lower() != host.lower():
            raise TeamError(400, "Use the configured sign-in host.")
        if request.method == "POST" and request.headers.get("origin") != origin:
            raise TeamError(403, "Restart sign-in from this site.")
        return request.cookies.get(_SESSION, "")

    def error_response(exc: TeamError) -> Response:
        return _page(
            f'<h1>Unable to continue</h1><p>{escape(str(exc))}</p><a href="{ROOT}">Back to sign-in</a>',
            exc.status,
        )

    @app.route("/_fura/v1/signin/style.css", referenced=True)
    def signin_css(request: Request):
        return Response(_CSS, content_type="text/css; charset=utf-8", headers=_HEADERS)

    @app.route("/_fura/v1/signin", referenced=True)
    async def signin(request: Request):
        try:
            return await asyncio.to_thread(
                _home, auth, session(request), request.query.get("draft", "")
            )
        except TeamError as exc:
            return error_response(exc)
        except sqlite3.Error:
            return error_response(TeamError(503, "Account storage unavailable. Retry shortly."))

    @app.route("/_fura/v1/signin/{provider}/{operation}", methods=["GET", "POST"], referenced=True)
    async def signin_provider(request: Request, provider: str, operation: str):
        try:
            token = session(request)
            config = auth.providers.get(provider)
            if not config:
                raise TeamError(404, "Choose an available sign-in method.")
            if operation in {"start", "connect"} and request.method == "POST":
                location, binding = await asyncio.to_thread(
                    auth.start, config, token, operation == "connect"
                )
                return _redirect(location).with_cookie(_FLOW, binding, secure=True, max_age=300)
            if operation != "callback" or request.method != "GET" or request.query.get("error"):
                raise TeamError(400, "Sign-in was cancelled. Restart when ready.")
            result = await asyncio.to_thread(
                auth.finish,
                config,
                request.cookies.get(_FLOW, ""),
                token,
                request.query.get("state", ""),
                request.query.get("code", ""),
            )
            return (
                _redirect(ROOT)
                .with_cookie(_FLOW, "", secure=True, max_age=0)
                .with_cookie(_SESSION, result, secure=True, max_age=1800)
            )
        except TeamError as exc:
            return error_response(exc)
        except sqlite3.Error:
            return error_response(TeamError(503, "Account storage unavailable. Retry shortly."))

    @app.route("/_fura/v1/signin/{operation}", methods=["POST"], referenced=True)
    async def signin_action(request: Request, operation: str):
        try:
            token = session(request)
            if operation == "logout":
                if await asyncio.to_thread(auth.context, token):
                    await asyncio.to_thread(auth.action, token, "logout", {})
                return _redirect(ROOT).with_cookie(_SESSION, "", secure=True, max_age=0)
            if len(await request.body()) > 131072:
                raise TeamError(413, "Use a request under 128 KiB.")
            if operation == "draft":
                context = await asyncio.to_thread(auth.context, token)
                if not context:
                    raise TeamError(401, "Sign in before saving a draft.")
                form = await request.form()
                if form.get("workspace_id") != context["home"]:
                    raise TeamError(
                        409,
                        "Your workspace changed. Sign back into the original workspace before saving.",
                    )
                data = {
                    "workspace_id": context["home"],
                    "title": form.get("title"),
                    "body": form.get("body"),
                }
                if form.get("document_id"):
                    data.update(
                        document_id=form.get("document_id"), revision=int(str(form.get("revision")))
                    )
                await asyncio.to_thread(
                    auth.action, token, "save" if "document_id" in data else "create", data
                )
                return _redirect(ROOT)
            if request.headers.get("content-type", "").split(";")[0] != "application/json":
                raise TeamError(415, "Send an application/json body.")
            payload = json.loads((await request.body()).decode())
            if not isinstance(payload, dict):
                raise TeamError(400, "Send a JSON object.")
            result = await asyncio.to_thread(auth.action, token, operation, payload)
            return Response(
                json.dumps({"data": result}), headers=_HEADERS, content_type="application/json"
            )
        except TeamError as exc:
            return error_response(exc)
        except ValueError, RecursionError:
            return error_response(TeamError(400, "Check the request fields and revision."))
        except sqlite3.Error:
            return error_response(TeamError(503, "Account storage unavailable. Retry shortly."))
