"""Run site-owned release questions without loading an application or author credentials."""

from __future__ import annotations

import json
import re
from contextlib import ExitStack
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, cast
from urllib.parse import quote, unquote, urlsplit

CHECKS = ("link", "search", "agent", "example")
Json = dict[str, Any]


@dataclass(frozen=True)
class SiteOptions:
    public_dir: Path | None = None
    preview: str = ""
    reader: str = ""
    search_path: str = "/search/?q={question}"
    result_selector: str = "#search-results-panel .search-page__result-link"
    empty_selector: str = ".search-results-empty__title"
    reviewed: tuple[Path, ...] = ()
    baseline: Path | None = None
    filters: tuple[str, ...] = ()


def _strings(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(s, str) and s.strip() for s in value)


def _target(url: str) -> bool:
    parsed = urlsplit(url)
    return (
        url.startswith("/")
        and not url.startswith("//")
        and not parsed.netloc
        and (
            not parsed.query
            or bool(re.fullmatch(r"(?:channel|edition)=[\w.-]{1,64}", parsed.query))
        )
        and "\\" not in unquote(url)
        and ".." not in unquote(parsed.path).split("/")
        and url.isprintable()
    )


def load_questions(path: Path) -> list[Json]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(raw, dict)
        or set(raw) != {"version", "cases"}
        or type(raw["version"]) is not int
        or raw["version"] != 1
        or not isinstance(raw["cases"], list)
        or not raw["cases"]
    ):
        raise ValueError(f"{path}: expected version 1 and a nonempty cases array.")
    seen = set()
    for index, entry in enumerate(raw["cases"], 1):
        where = f"{path}: case {index}"
        if not isinstance(entry, dict):
            raise ValueError(f"{where}: each case must be a JSON object.")
        case = cast(Json, entry)
        if not isinstance(case.get("id"), str) or not re.fullmatch(r"[\w.-]{1,80}", case["id"]):
            raise ValueError(
                f"{where}: supply a stable id using letters, digits, dots, underscores or hyphens."
            )
        where += f" ({case['id']})"
        if case["id"] in seen:
            raise ValueError(f"{where}: replace this duplicate id with a unique name.")
        seen.add(case["id"])
        if case.keys() - {
            "id",
            "question",
            "edition",
            "targets",
            "abstain",
            "required",
            "optional",
            "example",
            "source",
        }:
            raise ValueError(f"{where}: remove the unknown field or correct its spelling.")
        q = case.get("question")
        edition = case.get("edition")
        if (
            not isinstance(q, str)
            or not q.isprintable()
            or not 3 <= len(q.strip()) <= 180
            or not isinstance(edition, str)
            or not re.fullmatch(r"[\w.-]{1,64}", edition)
        ):
            raise ValueError(f"{where}: supply a printable question and a concrete edition.")
        targets = case.get("targets", [])
        if (
            ("abstain" in case and case["abstain"] is not True)
            or ("targets" in case) == ("abstain" in case)
            or not _strings(targets)
            or (not targets and not case.get("abstain"))
            or not all(_target(t) for t in targets)
        ):
            raise ValueError(f"{where}: supply site-relative targets or set abstain to true.")
        required = case.get("required")
        optional = case.get("optional", [])
        if not required or not _strings(required) or not _strings(optional):
            raise ValueError(f"{where}: supply required checks and optional checks as arrays.")
        checks = required + optional
        if len(set(checks)) != len(checks) or set(checks) - set(CHECKS):
            raise ValueError(f"{where}: checks must be unique and chosen from {CHECKS}.")
        if not targets and ("link" in checks or "example" in checks):
            raise ValueError(f"{where}: abstention only applies to search or agent.")
        if ("example" in checks) != ("example" in case):
            raise ValueError(f"{where}: pair the example check with a Markdown file.")
        for field in ("source", "example"):
            if field in case:
                name = case[field]
                if (
                    not isinstance(name, str)
                    or not name.isprintable()
                    or not name
                    or Path(name).is_absolute()
                    or ".." in Path(name).parts
                ):
                    raise ValueError(f"{where}: {field} must be relative to the question file.")
        if any(
            urlsplit(t).query and urlsplit(t).query.partition("=")[2] != edition for t in targets
        ):
            raise ValueError(f"{where}: the target and selected edition disagree.")
    return raw["cases"]


class _HeadingTarget(HTMLParser):
    """Check a single fragment in static HTML without claiming to evaluate CSS."""

    _VOID = frozenset(
        [
            "area",
            "base",
            "br",
            "col",
            "embed",
            "hr",
            "img",
            "input",
            "link",
            "meta",
            "param",
            "source",
            "track",
            "wbr",
        ]
    )

    def __init__(self, anchor: str) -> None:
        super().__init__()
        self.anchor = anchor
        self.matches = 0
        self.heading = False
        self._inert: list[str] = []
        self._hidden: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"template", "noscript"}:
            self._inert.append(tag)
        if self._inert:
            return
        attributes = dict(attrs)
        if tag not in self._VOID and ("hidden" in attributes or tag in self._hidden):
            self._hidden.append(tag)
        if attributes.get("id") == self.anchor:
            self.matches += 1
            self.heading = tag in {"h1", "h2", "h3", "h4", "h5", "h6"} and not self._hidden

    def handle_endtag(self, tag: str) -> None:
        if self._inert:
            if self._inert[-1] == tag:
                self._inert.pop()
        elif self._hidden and self._hidden[-1] == tag:
            self._hidden.pop()


def _static(root: Path, target: str) -> Json:
    url = urlsplit(target)
    if url.query:
        return {"status": "skipped", "reason": "Use a live preview for edition query parameters."}
    page = root / unquote(url.path).lstrip("/")
    if page.is_dir():
        page = page / "index.html"
    if not root.is_dir():
        return {
            "status": "failed",
            "reason": f"Build the site first or correct --public-dir {root}.",
        }
    if not page.resolve().is_relative_to(root.resolve()) or not page.is_file():
        return {"status": "failed", "reason": "Rebuild the missing destination."}
    if url.fragment:
        parser = _HeadingTarget(unquote(url.fragment))
        parser.feed(page.read_text(encoding="utf-8"))
        parser.close()
        if parser.matches > 1:
            return {"status": "failed", "reason": "Give the destination heading a unique ID."}
        if not parser.heading:
            return {
                "status": "failed",
                "reason": "Restore the visible heading or review the target.",
            }
    return {"status": "passed", "url": target}


def _matches(url: str, case: Json) -> bool:
    return any(
        url == t or ("#" not in t and url.partition("#")[0] == t) for t in case.get("targets", [])
    )


def _example(case: Json, root: Path, reviewed: tuple[Path, ...]) -> Json:
    from furatena.catalog.docs_contracts import check_documentation_contracts

    path = root / case["example"]
    if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink() or not path.is_file():
        return {"status": "failed", "reason": "Select a local Markdown file."}
    allowed = path.resolve() in {p.resolve() for p in reviewed}
    result = check_documentation_contracts([path], run=allowed)
    if not result["ok"]:
        item = next(c for c in result["contracts"] if c["status"] in {"failed", "blocked"})
        return {"status": "failed", "line": item["line"], "reason": item["reason"]}
    if not result["summary"]["examples"]:
        return {"status": "skipped", "reason": "Add a Python assertion or expected output."}
    if not allowed:
        return {
            "status": "skipped",
            "reason": "Review the entire file before using --run-reviewed.",
        }
    return {"status": "passed", "examples": result["summary"]["examples"]}


def _agent(case: Json, origin: str) -> Json:
    from furatena.catalog.reader_client import reader_tool

    answer = reader_tool(
        origin, "ask_docs", {"question": case["question"], "edition": case["edition"]}
    )
    if answer.get("status") == "unanswered":
        return _empty(case)
    if answer.get("status") != "answered" or answer.get("edition") != case["edition"]:
        return {"status": "failed", "reason": "Check reader response and edition."}
    citation = reader_tool(
        origin, "read_citation", {"node_id": answer["node_id"], "revision": answer["revision"]}
    )
    url = answer["url"]
    if (
        citation.get("status") != "current"
        or citation.get("edition") != case["edition"]
        or citation.get("revision") != answer["revision"]
        or not answer["revision"]
        or citation.get("url") != url.partition("#")[0]
        or not answer["passage"].strip()
        or not citation.get("markdown", "").strip()
        or not _target(url)
    ):
        return {"status": "failed", "reason": "Refresh the missing or stale citation."}
    evidence = {key: answer[key] for key in ("url", "edition", "revision", "passage")}
    if not _matches(url, case):
        return {"status": "failed", "reason": "Review the cited section.", "rank": 1, **evidence}
    return {"status": "passed", "rank": 1, **evidence}


def _empty(case: Json) -> Json:
    if case.get("abstain"):
        return {"status": "passed", "abstained": True}
    return {"status": "failed", "abstained": True, "reason": "Check coverage for this edition."}


def _browser(page: Any, case: Json, opts: SiteOptions, search: bool) -> Json:
    base = opts.preview.rstrip("/")
    first = ""
    if search:
        query = opts.search_path.replace("{question}", quote(case["question"], safe="")).replace(
            "{edition}", quote(case["edition"], safe="")
        )
        response = page.goto(base + query)
        if not response or not response.ok:
            return {"status": "failed", "reason": "Check the search preview."}
        result = page.locator(opts.result_selector).first
        empty = page.locator(opts.empty_selector).first
        result.or_(empty).first.wait_for(state="visible")
        if not result.is_visible() and empty.is_visible():
            return _empty(case)
        if not result.is_visible():
            return {"status": "failed", "reason": "Check the visible search result selector."}
        first = result.get_attribute("href") or ""
        if not first:
            return {"status": "failed", "reason": "Select a result link."}
        destination = page.evaluate("(link) => new URL(link, document.baseURI).href", first)
        if not destination.startswith(base + "/"):
            return {"status": "failed", "reason": "First result left the trusted preview."}
        response = page.goto(destination)
    else:
        response = page.goto(base + case["targets"][0])
    if not response or not response.ok or not page.url.startswith(base + "/"):
        return {"status": "failed", "reason": "Check redirects and the preview base URL."}
    url = page.url[len(base) :]
    observed = {"url": url}
    if first:
        link = urlsplit(first)
        observed["first"] = link.path + ("#" + link.fragment if link.fragment else "")
    if not _matches(url, case):
        return {"status": "failed", "reason": "Review the first destination.", **observed}
    anchor = unquote(urlsplit(url).fragment)
    if anchor and not page.evaluate(
        """id => {
            const matches = document.querySelectorAll("#" + CSS.escape(id));
            const heading = matches[0];
            return matches.length === 1 && /^H[1-6]$/.test(heading.tagName)
                && !heading.closest("[hidden]") && heading.getClientRects().length > 0
                && getComputedStyle(heading).visibility === "visible";
        }""",
        anchor,
    ):
        return {
            "status": "failed",
            "reason": "Restore a visible heading with a unique ID.",
            **observed,
        }
    return {"status": "passed", **observed}


def run_site_evals(path: Path, options: SiteOptions) -> Json:
    """Report each requested check, including missing evidence, without implicit network access."""
    from http.client import HTTPException

    cases = load_questions(path)
    if options.filters:
        missing = set(options.filters) - {c["id"] for c in cases}
        if missing:
            raise ValueError(
                f"{path}: no cases matched {sorted(missing)}. Check the selected case IDs."
            )
        cases = [c for c in cases if c["id"] in options.filters]
    references = {(path.parent / case["example"]).resolve() for case in cases if "example" in case}
    if any(item.resolve() not in references for item in options.reviewed):
        raise ValueError("A --run-reviewed file is not referenced by the selected cases.")
    if options.preview:
        preview = urlsplit(options.preview)
        if (
            preview.scheme not in ("http", "https")
            or not preview.hostname
            or preview.username is not None
            or preview.query
            or preview.fragment
            or not options.search_path.startswith("/")
            or "{question}" not in options.search_path
        ):
            raise ValueError("Use a preview base URL and a search path containing {question}.")
    previous = {}
    if options.baseline:
        prior = json.loads(options.baseline.read_text(encoding="utf-8"))
        if (
            not isinstance(prior, dict)
            or not isinstance(prior.get("data"), dict)
            or not isinstance(prior["data"].get("site_cases"), list)
        ):
            raise ValueError("Supply the full JSON report from an earlier site evaluation.")
        for row in prior["data"]["site_cases"]:
            if (
                not isinstance(row, dict)
                or not isinstance(row.get("id"), str)
                or not isinstance(row.get("checks"), dict)
            ):
                raise ValueError("Every baseline case needs an ID and a record of checks.")
            previous[row["id"]] = row["checks"]

    counts = {key: dict(selected=0, exercised=0, skipped=0, failed=0) for key in CHECKS}
    rows = []
    ok = True
    with ExitStack() as stack:
        browser = None
        for case in cases:
            checks: Json = {}
            for name in case["required"] + case.get("optional", []):
                result: Json
                try:
                    if name == "example":
                        result = _example(case, path.parent, options.reviewed)
                    elif name == "agent":
                        result = (
                            _agent(case, options.reader)
                            if options.reader
                            else {"status": "skipped", "reason": "Supply --reader for public MCP."}
                        )
                    elif name == "link" and options.public_dir:
                        result = _static(options.public_dir, case["targets"][0])
                    elif options.preview:
                        try:
                            from playwright.sync_api import Error, sync_playwright
                        except ImportError:
                            result = {
                                "status": "skipped",
                                "reason": "Install Playwright and Chromium.",
                            }
                        else:
                            try:
                                if browser is None:
                                    driver = stack.enter_context(sync_playwright())
                                    browser = driver.chromium.launch()
                                    stack.callback(browser.close)
                                page = browser.new_page()
                                try:
                                    page.set_default_timeout(7000)
                                    result = _browser(page, case, options, name == "search")
                                finally:
                                    page.close()
                            except Error:
                                result = {
                                    "status": "failed",
                                    "reason": "Check Chromium, URL, selectors and preview availability.",
                                }
                    else:
                        result = {
                            "status": "skipped",
                            "reason": "Supply --preview for browser checks or --public-dir for direct links.",
                        }
                except HTTPException, OSError, ValueError, KeyError, TypeError, AttributeError:
                    result = {
                        "status": "failed",
                        "reason": f"Check {name} input and availability. No usable evidence.",
                    }
                required = name in case["required"]
                checks[name] = {**result, "required": required}
                status = result["status"]
                counts[name]["selected"] += 1
                counts[name]["skipped" if status == "skipped" else "exercised"] += 1
                if status == "failed":
                    counts[name]["failed"] += 1
                if status == "failed" or (required and status == "skipped"):
                    ok = False
            row = {**case, "checks": checks}
            if options.baseline:
                row["before"] = previous.get(case["id"])
            rows.append(row)
    return {"schema_version": 1, "ok": ok, "coverage": counts, "site_cases": rows}
