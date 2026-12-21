"""Content-Security-Policy helpers for the docs shell."""

from __future__ import annotations

import dataclasses
import re

from chirp.http.request import Request
from chirp.http.response import FileResponse, Response, StreamingResponse
from chirp.middleware.protocol import AnyResponse, Next

from furatena.catalog.paths import BROWSER_ASSETS

_GOOGLE_FONTS_STYLE = "https://fonts.googleapis.com"
_GOOGLE_FONTS_FONT = "https://fonts.gstatic.com"

_STYLE_SRC_RE = re.compile(r"(style-src\s[^;]*)")


def extend_csp_for_google_fonts(csp: str) -> str:
    """Allow the docs shell to load Noto Sans Linear B from Google Fonts."""
    if not csp.strip() or _GOOGLE_FONTS_STYLE in csp:
        return csp

    updated = csp
    match = _STYLE_SRC_RE.search(updated)
    if match is not None:
        style_src = match.group(1)
        if _GOOGLE_FONTS_STYLE not in style_src:
            updated = updated.replace(style_src, f"{style_src} {_GOOGLE_FONTS_STYLE}", 1)
    else:
        updated = f"{updated}; style-src 'self' 'unsafe-inline' {_GOOGLE_FONTS_STYLE}"

    if "font-src " not in updated:
        updated = f"{updated}; font-src 'self' {_GOOGLE_FONTS_FONT} data:"

    if "connect-src " not in updated:
        updated = f"{updated}; connect-src 'self' {_GOOGLE_FONTS_STYLE} {_GOOGLE_FONTS_FONT}"

    return updated


def _csp_value(response: AnyResponse) -> str | None:
    for header, value in response.headers:
        if header.lower() == "content-security-policy":
            return value
    return None


def _replace_csp_header(response: AnyResponse, value: str) -> AnyResponse:
    filtered = tuple(
        (header, val)
        for header, val in response.headers
        if header.lower() != "content-security-policy"
    )
    return dataclasses.replace(response, headers=(*filtered, ("Content-Security-Policy", value)))


def allow_shell_styles(csp: str) -> str:
    """Reuse the response nonce on the shell's style elements, respecting explicit policies."""
    directives = [directive.split() for directive in csp.split(";") if directive.strip()]
    if any(tokens[0].lower() in {"style-src", "style-src-elem"} for tokens in directives):
        return csp
    for tokens in directives:
        if tokens[0].lower() == "script-src":
            for token in tokens[1:]:
                if re.fullmatch(r"'nonce-[a-zA-Z0-9+/_=-]+'", token):
                    return f"{csp}; style-src 'self' {token}"
    return csp


class ExampleFrameMiddleware:
    """Allow same-origin embedding of only the packaged, empty worker host."""

    async def __call__(self, request: Request, next: Next) -> AnyResponse:
        response = await next(request)
        if (
            not isinstance(response, FileResponse)
            or response.path != BROWSER_ASSETS / "examples/runner.html"
        ):
            return response
        headers = tuple(
            (key, value) for key, value in response.headers if key.lower() != "x-frame-options"
        )
        return dataclasses.replace(
            response, headers=(*headers, ("X-Frame-Options", "SAMEORIGIN"))
        ).with_header("Content-Security-Policy", "frame-ancestors 'self'; sandbox allow-scripts")


class ShellStylesCSPMiddleware:
    """Permit only same-origin sheets and the server's nonced shell styles."""

    __slots__ = ("_gateway",)

    def __init__(self, playground_url: str = "") -> None:
        from furatena.catalog.playground_policy import ROUTE, public_endpoint

        self._gateway = public_endpoint(playground_url).removesuffix(ROUTE)

    async def __call__(self, request: Request, next: Next) -> AnyResponse:
        response = await next(request)
        if not isinstance(response, (Response, StreamingResponse, FileResponse)):
            return response
        current = _csp_value(response)
        if not current:
            return response
        updated = allow_shell_styles(current)
        if self._gateway:
            connect = re.search(r"(?:^|;)\s*connect-src\b([^;]*)", updated, re.I)
            if connect is None:
                updated += f"; connect-src 'self' {self._gateway}"
            elif self._gateway not in connect[1].split() and "'none'" not in connect[1].split():
                end = connect.end()
                updated = updated[:end] + " " + self._gateway + updated[end:]
        return response if updated == current else _replace_csp_header(response, updated)


class GoogleFontsCSPMiddleware:
    """Extend the nonce CSP so external Google Fonts assets are permitted."""

    __slots__ = ()

    async def __call__(self, request: Request, next: Next) -> AnyResponse:
        response = await next(request)
        if not isinstance(response, (Response, StreamingResponse, FileResponse)):
            return response

        current = _csp_value(response)
        if current is None:
            return response

        extended = extend_csp_for_google_fonts(current)
        if extended == current:
            return response
        return _replace_csp_header(response, extended)
