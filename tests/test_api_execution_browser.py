"""Exercise the installed reader against both real Pounce playground deployments."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.request import urlopen

import pytest
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import async_playwright, expect

pytestmark = [pytest.mark.browser, pytest.mark.browser_smoke, pytest.mark.browser_full]
HOST = "127.0.0.1"
FURA = str(Path(sys.executable).with_name("fura"))
OPERATION = "/api/rest/atlas-api/listwidgets/"
ROUTE = "/_api/try-it"
WIDGETS = [{"id": "widget-1", "name": "Example widget"}]


def _port() -> int:
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


@contextmanager
def _pounce(command: list[str], cwd: Path, env: dict[str, str], ready: str) -> Iterator[None]:
    log = cwd / "server.log"
    with log.open("wb") as output:
        proc = subprocess.Popen(command, cwd=cwd, env=env, stdout=output, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 30
            while proc.poll() is None and time.monotonic() < deadline:
                try:
                    with urlopen(ready, timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.1)
            else:
                pytest.fail(f"Server failed to start at {ready}\n{log.read_text(errors='replace')}")
            yield
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)


@contextmanager
def _reader(root: Path, embedded: bool) -> Iterator[tuple[str, str]]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("FURA_")}
    env.update(PYTHON_GIL="0", PYTHONUNBUFFERED="1")
    subprocess.run(
        [FURA, "init", ".", "--name", "Atlas", "--starter", "api-portal"],
        cwd=root,
        env=env,
        check=True,
    )
    with (root / "content/docs/get-started.md").open("a") as guide:
        guide.write(
            "\n\n::::{code-tabs}\n```js\nconsole.log(2)\n```\n```python\nprint(1 + 2)\n```\n::::\n"
        )
    subprocess.run(
        [FURA, "build", "--catalog-only", "--workers", "1"], cwd=root, env=env, check=True
    )
    policy = root / "policy.json"
    port = str(_port())
    service = f"http://{HOST}:{port}"

    def write_policy(origin: str) -> None:
        policy.write_text(
            json.dumps(
                {
                    "origins": [origin],
                    "tenant": "default",
                    "site": "default",
                    "mount": "docs",
                    "edition": "latest",
                    "operations": {
                        "listWidgets": {
                            "method": "GET",
                            "path": "/widgets",
                            "collection": "widgets",
                        }
                    },
                    "seed": {"widgets": WIDGETS},
                    "ttl_seconds": 900,
                    "max_sessions": 100,
                }
            )
        )

    if embedded:
        write_policy(service)
        env.update(FURA_SERVER_WORKERS="1", FURA_PLAYGROUND_CONFIG=str(policy))
        command = [FURA, "serve", "--preview", "--host", HOST, "--port", port]
        with _pounce(command, root, env, service + OPERATION):
            yield service, service + ROUTE
        return

    # A project site on GitHub Pages is mounted below the account origin.
    public = root / "public" / "project"
    subprocess.run(
        [FURA, "build", str(public), "--base-path", "/project"],
        cwd=root,
        env={**env, "FURA_PLAYGROUND_URL": service + ROUTE},
        check=True,
    )
    handler = partial(SimpleHTTPRequestHandler, directory=str(public.parent))
    with ThreadingHTTPServer((HOST, 0), handler) as server:
        origin = f"http://{HOST}:{server.server_port}"
        write_policy(origin)
        env.update(PORT=port, FURA_PLAYGROUND_HOST=HOST)
        command = [
            sys.executable,
            "-m",
            "furatena.catalog.playground",
            str(policy),
            str(public / "catalog/api-operations.json"),
        ]
        with _pounce(command, root, env, service + "/healthz"):
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                yield origin, service + ROUTE
            finally:
                server.shutdown()
                thread.join(timeout=5)


@pytest.mark.parametrize("embedded", [False, True], ids=["static-cors", "embedded-preview"])
@pytest.mark.asyncio
async def test_api_portal_sandbox_lifecycle(tmp_path: Path, embedded: bool) -> None:
    async with async_playwright() as playwright:
        try:
            browser = await playwright.chromium.launch()
        except PlaywrightError as exc:
            if os.environ.get("CI"):
                raise
            pytest.skip(f"Chromium unavailable: {exc}")
        try:
            with _reader(tmp_path, embedded) as (origin, endpoint):
                context = await browser.new_context(
                    viewport={"width": 320, "height": 844}, has_touch=True
                )
                page = await context.new_page()
                page.set_default_timeout(10000)
                panel = page.locator(".fura-request")
                async with page.expect_response(endpoint) as described:
                    await page.goto(
                        origin + ("" if embedded else "/project") + OPERATION,
                        wait_until="domcontentloaded",
                    )
                description = await described.value
                assert description.ok
                assert description.headers["access-control-allow-origin"] == origin
                await expect(panel.locator("[data-preview]")).to_contain_text(
                    "GET https://api.example.com/widgets"
                )
                await expect(panel.get_by_role("radio", name="Live")).to_be_hidden()
                await panel.get_by_role("radio", name="Sandbox").check()
                run = panel.get_by_role("button", name="Run in sandbox")
                async with page.expect_response(endpoint) as created:
                    await run.click()
                first = (await (await created.value).json())["session"]
                assert first not in await page.content()
                response = panel.locator("[data-response]")
                await expect(response).to_contain_text("Example widget")
                assert json.loads(await response.inner_text()) == WIDGETS

                await page.get_by_role("button", name="Open client").click()
                client = page.get_by_role("dialog", name="API client")
                await expect(client.locator("[data-response-metrics]")).to_contain_text("ms")
                assert await client.locator(".fura-client-route code").evaluate("""e => {
                    const text = document.createRange();
                    text.selectNodeContents(e);
                    return text.getClientRects().length === 1;
                }""")
                await client.get_by_label("Find in response").fill("widget-1")
                await expect(client.locator(".fura-matches code")).to_have_text("/0/id")
                await expect(response).to_be_visible()
                await client.get_by_role("button", name="Compact").click()
                assert "\n" not in await response.inner_text()
                await client.get_by_role("button", name="Pin response").click()
                await run.click()
                await expect(client.locator(".fura-client-search [role=status]")).to_have_text(
                    "0 changes"
                )
                await client.get_by_role("button", name="Unpin").click()
                assert await client.evaluate("e=>e.scrollWidth<=e.clientWidth")
                await page.keyboard.press("Escape")
                await expect(response).to_be_visible()

                # Same tab resumes the session. Reset rotates its token and
                # keeps that replacement out of the request preview and markup.
                await page.reload(wait_until="domcontentloaded")
                await panel.get_by_role("radio", name="Sandbox").check()
                async with page.expect_response(endpoint) as reset:
                    await panel.get_by_role("button", name="Reset sandbox").click()
                replacement = (await (await reset.value).json())["session"]
                assert replacement != first
                async with page.expect_response(endpoint) as executed:
                    await run.click()
                payload = (await executed.value).request.post_data_json
                assert payload and payload["session"] == replacement
                await expect(response).to_contain_text("Example widget")
                assert json.loads(await response.inner_text()) == WIDGETS
                assert replacement not in await page.content()
                assert await page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                )

                await panel.get_by_role("button", name="Python").click()
                other = await page.context.new_page()
                await other.goto(page.url)
                await expect(other.locator("[data-snippet]")).to_contain_text("import requests")
                await expect(other.locator("[data-action=reset]")).to_be_hidden()
                assert replacement not in await other.evaluate("JSON.stringify(localStorage)")
                await other.close()
                prefix = "" if embedded else "/project"
                guide = await page.goto(origin + prefix + "/docs/get-started/")
                assert guide and guide.ok
                if embedded:
                    assert guide.headers["x-frame-options"] == "DENY"
                tabs = page.locator("fura-doc-tabs").last
                await expect(tabs.get_by_role("tab", name="Python")).to_have_attribute(
                    "aria-selected", "true"
                )
                await expect(tabs.locator(".code-language:visible")).to_have_count(0)
                await expect(tabs.get_by_role("button", name="Run")).to_be_visible()
                geometry = await tabs.evaluate("""group => {
                    const list = group.querySelector('[role=tablist]');
                    const run = group.querySelector('[role=tabpanel]:not([hidden]) [data-try-code]');
                    const a = list.getBoundingClientRect(), b = run.getBoundingClientRect();
                    return {required: list.scrollWidth, available: list.clientWidth,
                        gap: b.left - a.right, above: b.top - a.top, below: a.bottom - b.bottom};
                }""")
                assert geometry["required"] <= geometry["available"], geometry
                assert min(geometry[key] for key in ("gap", "above", "below")) >= 0, geometry
                await tabs.locator("[data-inline-edit]:visible").tap()
                inline = tabs.get_by_label("Edit inline example")
                await inline.fill("x" * 65537)
                await inline.press("Control+Enter")
                await expect(tabs.get_by_label("Example output")).to_contain_text("64 KiB")
                await expect(tabs.get_by_role("button", name="Run")).to_be_visible()
                await inline.fill("print(6 * 7)")
                await expect(page.locator("iframe[title='Example runtime']")).to_have_count(0)
                async with page.expect_response("**/examples/runner.html") as frame:
                    await tabs.get_by_role("button", name="Run").tap()
                if embedded:
                    assert (await frame.value).headers["x-frame-options"] == "SAMEORIGIN"
                await expect(tabs.get_by_label("Example output")).to_have_text("42")
                await expect(page.locator("[data-reader-tooltip]")).to_have_count(0)
                await tabs.get_by_role("tab", name="JavaScript").click()
                await page.goto(origin + prefix + OPERATION)
                await expect(panel.locator("[data-snippet]")).to_contain_text("await fetch")
                assert "print(6 * 7)" not in await page.evaluate("JSON.stringify(localStorage)")
        finally:
            await browser.close()


@pytest.mark.asyncio
async def test_edited_request_drops_previous_results_and_late_replies(tmp_path: Path) -> None:
    import asyncio

    from playwright.async_api import Route

    async with async_playwright() as playwright:
        try:
            browser = await playwright.chromium.launch()
        except PlaywrightError as exc:
            if os.environ.get("CI"):
                raise
            pytest.skip(f"Chromium unavailable: {exc}")
        try:
            with _reader(tmp_path, embedded=True) as (origin, endpoint):
                page = await browser.new_page(viewport={"width": 1440, "height": 900})
                page.set_default_timeout(10000)
                waiting, release = asyncio.Event(), asyncio.Event()
                body = {
                    "query": "installation",
                    "count": 1,
                    "results": [{"title": "Start", "node_id": "docs:start", "rank": 1}],
                }

                async def gateway(route: Route) -> None:
                    request = route.request.post_data_json
                    assert isinstance(request, dict)
                    if request["action"] == "describe":
                        await route.fulfill(
                            json={
                                "demo": True,
                                "live_auth": "basic",
                                "headers": ["Prefer"],
                                "live": True,
                                "live_base_url": "https://live.example.org",
                                "demo_base_url": "https://demo.example.org",
                                "query": ["q"],
                                "required_query": ["q"],
                                "query_defaults": {"q": "installation"},
                            }
                        )
                        return
                    if request["mode"] == "live":
                        assert (
                            route.request.headers.get("authorization")
                            == "Bearer sample-reader-token"
                        )
                        assert "sample-reader-token" not in str(request)
                        assert request["headers"] == {"Prefer": "return=minimal"}
                        await route.fulfill(json={"status": 200, "body": {"access": "granted"}})
                        return
                    assert request["mode"] == "demo"
                    query = request["query"]["q"]
                    if query.startswith("delayed"):
                        waiting.set()
                        await release.wait()
                    if query == "missing":
                        await route.fulfill(json={"status": 404, "body": {"reason": "missing"}})
                    elif query.endswith("error"):
                        await route.fulfill(status=400, json={"error": "Invalid search"})
                    else:
                        await route.fulfill(json={"status": 200, "body": body})

                await page.context.grant_permissions(["clipboard-read", "clipboard-write"])
                await page.route(endpoint, gateway)
                await page.goto(origin + OPERATION)
                panel = page.locator("#api-runtime")
                await panel.get_by_role("radio", name="Try API").check()
                query = panel.locator("[data-query-field=q] input")
                snippet = panel.locator("[data-snippet]")
                await expect(snippet).to_contain_text("curl")
                await expect(snippet).to_contain_text("/widgets?q=installation")
                run = panel.get_by_role("button", name="Send request")
                await run.click()
                response = panel.locator("[data-response]")
                await expect(response).to_contain_text("docs:start")
                assert "rank" not in await response.inner_text()
                await panel.get_by_role("button", name="Copy ID").click()
                await expect(panel.locator("[data-api-copy=id]")).to_have_text("Copied")
                assert await page.evaluate("navigator.clipboard.readText()") == "docs:start"
                await panel.get_by_role("button", name="Full JSON").click()
                assert json.loads(await response.inner_text()) == body
                await panel.get_by_role("button", name="Python").click()
                await expect(snippet).to_contain_text("import requests")
                await expect(response).to_be_visible()
                await query.fill("a & b")
                await expect(snippet).to_contain_text("q=a+%26+b")
                await expect(response).to_be_empty()
                await expect(panel.locator("[data-response-status]")).to_be_empty()
                await expect(panel.locator("[data-api-copy=id]")).to_be_hidden()

                status = panel.locator("[data-status]")
                await query.fill("missing")
                await run.click()
                recovery = panel.locator("[data-recovery]")
                await expect(recovery).to_contain_text("Check the resource ID")
                await expect(response).to_contain_text("missing")
                await query.fill("error")
                await expect(recovery).to_be_hidden()
                await run.click()
                await expect(status).to_have_text("Invalid search")
                for value in ("delayed success", "delayed error"):
                    waiting.clear()
                    release.clear()
                    await query.fill(value)
                    await expect(status).to_be_empty()
                    await run.click()
                    await asyncio.wait_for(waiting.wait(), timeout=5)
                    await query.fill("new request")
                    release.set()
                    await expect(run).to_be_enabled()
                    await expect(status).to_be_empty()
                    await expect(response).to_be_empty()
                await panel.get_by_role("button", name="JavaScript").click()
                await expect(snippet).to_contain_text("await fetch")
                await run.click()
                await expect(response).to_be_visible()
                await panel.get_by_role("radio", name="Live").check()
                await expect(query).to_be_empty()
                await expect(response).to_be_empty()
                live = panel.get_by_role("button", name="Send live request")
                await expect(live).to_be_disabled()
                await panel.locator(".fura-http summary").click()
                await panel.get_by_label("Prefer", exact=True).fill("return=minimal")
                await expect(snippet).to_contain_text("process.env.API_PASSWORD")
                await query.fill("testing")
                await panel.locator("[data-token] input").fill("sample-reader-token")
                await live.click()
                await expect(response).to_contain_text("granted")
                await panel.get_by_role("button", name="Clear token").click()
                await expect(live).to_be_disabled()
                await expect(panel.locator("[data-token] input")).to_have_value("")
                await expect(snippet).not_to_contain_text("sample-reader-token")
                await panel.get_by_role("radio", name="Local preview").check()
                await expect(response).to_be_empty()
                await expect(snippet).not_to_contain_text("q=")
        finally:
            await browser.close()


@pytest.mark.asyncio
async def test_guide_opens_matching_public_query_in_explorer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from playwright.async_api import Route

    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.runtime import ServeConfig, ServeMode
    from tests.test_kida_shell_browser import ORIGIN, REPO, _launch_chromium, _serve_docs

    endpoint = ORIGIN + ROUTE
    monkeypatch.setenv("FURA_PLAYGROUND_URL", endpoint)
    docs = DocsApp.from_paths(
        REPO / "app/docs.yaml",
        repo_root=REPO,
        workers=2,
        autodoc_config=REPO / "config/autodoc.yaml",
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )
    actions = []

    async def gateway(route: Route) -> None:
        request = route.request.post_data_json
        assert isinstance(request, dict)
        actions.append(request["action"])
        if actions[-1] == "execute":
            await route.fulfill(
                json={
                    "status": 200,
                    "body": {"results": [{"title": "Install", "node_id": "guide/install"}]},
                }
            )
            return
        await route.fulfill(
            json={
                "demo": True,
                "demo_base_url": "https://demo.example.org",
                "query": ["q"],
                "query_defaults": {"q": "installation"},
                "live": True,
                "live_base_url": "https://live.example.org",
            }
        )

    async with async_playwright() as playwright:
        browser = await _launch_chromium(playwright)
        try:
            page = await browser.new_page(viewport={"width": 390, "height": 844})
            await page.route("**/*", _serve_docs(docs))
            await page.route(endpoint, gateway)
            await page.goto(ORIGIN + "/docs/authoring/directives/#try-a-ranked-search")
            guide = page.locator(".fura-api-embed")
            await expect(guide.locator(".fura-request")).to_be_visible()
            await guide.get_by_role("radio", name="Try API").check()
            await guide.locator("[data-action=execute]").click()
            match = guide.locator("[data-first-match]")
            await expect(match).to_be_visible()
            await expect(match).to_contain_text("guide/install")
            await guide.locator("[data-full]").click()
            await expect(match).not_to_be_visible()
            await expect(guide.locator("[data-response]")).to_contain_text('"node_id"')
            await guide.get_by_role("button", name="navigation", exact=True).click()
            await expect(guide.locator("[data-query-field=q] input")).to_have_value("navigation")
            await guide.locator("[data-query-field=q] input").fill("navigation & links")
            await expect(match).to_have_text("")
            await expect(guide.locator("[data-response]")).not_to_be_visible()
            await guide.get_by_role("link", name="Open in the API explorer").click()
            await expect(page).to_have_url(ORIGIN + "/http/furatena/searchdocuments/#api-runtime")
            summary = page.locator(".fura-hero__subtitle")
            await expect(summary).to_be_visible()
            source = page.locator(".fura-api-reference__source")
            assert (await summary.inner_text()).strip() not in await source.inner_text()
            await expect(source.locator(":scope > ul").first).to_be_hidden()
            await expect(source.locator("#description + p")).to_be_visible()
            await expect(page.locator("#api-contract")).to_contain_text("Operation ID")
            panel = page.locator("#api-runtime")
            query = panel.locator("[data-query-field=q] input")
            await expect(query).to_have_value("navigation & links")
            await expect(query).to_be_focused()
            await expect(query).to_be_in_viewport()
            await expect(panel.locator("[data-snippet]")).to_contain_text("q=navigation+%26+links")
            await panel.locator('[value="live"]').check()
            await expect(query).to_have_value("")
            await page.reload()
            await panel.get_by_role("radio", name="Try API").check()
            await expect(query).to_have_value("installation")
            await page.goto(ORIGIN + "/docs/authoring/directives/#try-a-ranked-search")
            await expect(guide.locator(".fura-request")).to_be_visible()
            await guide.locator("[data-local-field=q] input").fill("offline")
            await guide.get_by_role("link", name="Open in the API explorer").click()
            local = panel.locator("[data-local-field=q] input")
            await expect(local).to_have_value("offline")
            await expect(local).to_be_focused()
            await panel.get_by_role("radio", name="Try API").check()
            await expect(query).to_have_value("installation")
            example = panel.locator("[data-response-example]")
            await expect(example).to_contain_text(
                '"node_id": "furatena:latest:docs/get-started/installation"'
            )
            await panel.get_by_role("button", name="Search Index").click()
            await expect(example).not_to_contain_text('"results"')
            await panel.get_by_role("button", name="Ranked Results").click()
            await expect(example).to_contain_text('"results"')
            await panel.locator(".fura-response-fields summary").first.click()
            await expect(panel.locator(".fura-response-fields details[open]")).to_contain_text(
                "node_id"
            )
            index_field = panel.locator('[data-variant="SearchIndex"]').first
            await expect(index_field).not_to_be_visible()
            await page.emulate_media(media="print")
            await expect(index_field).to_be_visible()
            await expect(panel.locator(".fura-request__rail")).not_to_be_visible()
            assert set(actions) == {"describe", "execute"}
            assert actions.count("execute") == 1
        finally:
            await browser.close()


async def test_consent_popup_callback_refresh_and_disconnect(tmp_path: Path) -> None:
    """Exercise the real callback in a mounted static export with a fixture provider."""
    from urllib.parse import parse_qs, urlencode, urlsplit

    from playwright.async_api import Route

    async with async_playwright() as playwright:
        try:
            browser = await playwright.chromium.launch()
        except PlaywrightError as exc:
            if os.environ.get("CI"):
                raise
            pytest.skip(f"Chromium unavailable: {exc}")
        try:
            with _reader(tmp_path, False) as (origin, endpoint):
                page = await browser.new_page()
                page.set_default_timeout(10000)
                state = "s" * 43
                path = "/project/docs-theme/local/examples/oauth.html"
                calls = []

                async def gateway(route: Route):
                    data = route.request.post_data_json
                    assert isinstance(data, dict)
                    action = data["action"]
                    calls.append(data)
                    result = {}
                    if action == "describe":
                        result = {
                            "live": True,
                            "live_auth": "oauth2",
                            "live_base_url": "https://api.example.org",
                            "oauth": {
                                "grants": ["authorization_code", "client_credentials"],
                                "scopes": ["read", "write"],
                                "provider": "id.example.org",
                                "redirect_path": path,
                            },
                        }
                    else:
                        assert route.request.headers["authorization"] == "Bearer test-only"
                        if action == "oauth_start" and data["grant"] == "authorization_code":
                            params = urlencode({"state": state, "redirect_uri": origin + path})
                            result = {
                                "url": "https://id.example.org/authorize?" + params,
                                "connection": "pending",
                                "state": state,
                            }
                        elif action == "execute":
                            result = {"status": 200, "body": {"id": "done"}}
                        elif action != "oauth_disconnect":
                            result = {
                                "connection": action,
                                "expires_in": 60,
                                "refreshable": True,
                                "scopes": ["read"],
                            }
                    await route.fulfill(
                        json=result, headers={"Access-Control-Allow-Origin": origin}
                    )

                async def provider(route: Route):
                    query = parse_qs(urlsplit(route.request.url).query)
                    callback = (
                        query["redirect_uri"][0]
                        + "?"
                        + urlencode({"state": state, "code": "approved"})
                    )
                    await route.fulfill(
                        content_type="text/html",
                        body=f"<script>location.replace({json.dumps(callback)})</script>",
                    )

                await page.context.route("https://id.example.org/**", provider)
                await page.route(endpoint, gateway)
                await page.goto(origin + "/project" + OPERATION)
                await page.get_by_role("button", name="Open client").click()
                panel = page.get_by_role("dialog", name="API client")
                await panel.get_by_role("radio", name="Live").check()
                await panel.locator("[data-token] input").fill("test-only")
                button = panel.get_by_role("button", name="Authorize", exact=True)
                send = panel.get_by_role("button", name="Send live request")
                await expect(button).to_be_disabled()
                await panel.get_by_label("read", exact=True).check()
                await button.click()
                await expect(send).to_be_enabled()
                assert calls[-1]["action"] == "oauth_finish" and calls[-1]["code"] == "approved"
                await panel.get_by_role("button", name="Refresh", exact=True).click()
                await expect(send).to_be_enabled()
                await send.click()
                await expect(panel.locator("[data-response]")).to_contain_text("done")
                assert calls[-1]["connection"] == "oauth_refresh"
                await panel.get_by_role("button", name="Disconnect").click()
                await expect(send).to_be_disabled()
                await expect(panel.locator("[data-response]")).to_be_empty()
                await panel.get_by_label("OAuth grant").select_option("client_credentials")
                await button.click()
                await expect(send).to_be_enabled()
                assert calls[-1]["grant"] == "client_credentials"
                await panel.get_by_role("button", name="Clear token").click()
                await expect(send).to_be_disabled()
                assert "test-only" not in str(calls)
        finally:
            await browser.close()
