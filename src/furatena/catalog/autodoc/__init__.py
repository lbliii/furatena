"""Autodoc slice — ingest API docs from ``config/autodoc.yaml``."""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from textwrap import dedent
from typing import Any
from urllib.parse import quote

import yaml

from furatena.catalog.autodoc.elements import DocElement
from furatena.catalog.autodoc.extractors.python import PythonExtractor
from furatena.catalog.content_ir import (
    content_ir_to_toc,
    extract_content_ir,
    with_rendered_headings,
)
from furatena.catalog.models import ContentIR, DocNode
from furatena.catalog.text import search_text


def load_autodoc_config(config_path: Path) -> dict[str, Any]:
    """Load autodoc.yaml and return the ``autodoc`` section."""
    if not config_path.is_file():
        return {}
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    section = raw.get("autodoc")
    return section if isinstance(section, dict) else {}


def _slugify(text: str) -> str:
    slug = re.sub(r"[^\w\s-]", "", text.lower())
    slug = re.sub(r"[\s_]+", "-", slug).strip("-")
    return slug


def _markdown_safe_text(text: str) -> str:
    """Escape angle brackets in docstring prose so Patitas does not treat them as HTML."""
    return text.strip().replace("<", "&lt;").replace(">", "&gt;")


_FENCE = re.compile(r" {0,3}(~{3,}|`{3,})(.*)")
_PROMPT = re.compile(r"^([ \t]*)>>>(?:[ \t]|$)")


def _python_block(source: str) -> str:
    """Even a transcript printing a fence must stay inside the code block."""
    longest = max((len(run) for run in re.findall(r"`+", source)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}python\n{source}\n{fence}"


def _escape_docstring_prose(markdown: str) -> str:
    """Let Patitas decide which angle brackets are inside literal code.

    Inline source locations cover the whole paragraph. Mark each angle before
    parsing so repeated examples, escaped ticks and literal entities stay distinct.
    The markers also keep prose HTML inert during this pass.
    """
    if "<" not in markdown and ">" not in markdown:
        return markdown
    if (
        "`" not in markdown
        and "\n    " not in markdown
        and "\t" not in markdown
        and "~~~" not in markdown
    ):
        return markdown.replace("<", "&lt;").replace(">", "&gt;")

    from patitas import CodeSpan, FencedCode, IndentedCode, parse
    from patitas.visitor import BaseVisitor

    prefix = "\ue000"
    while prefix in markdown:
        prefix += "\ue001"
    marker = re.compile(prefix + r"([0-9]+);")
    literal: set[int] = set()

    class LiteralAngles(BaseVisitor[None]):
        def visit_default(self, node: object) -> None:
            if isinstance(node, (CodeSpan, IndentedCode, FencedCode)):
                code = node.get_code(marked) if isinstance(node, FencedCode) else node.code
                literal.update(int(m[1]) for m in marker.finditer(code))

    marked = re.sub(r"[<>]", lambda m: f"{prefix}{m.start()};", markdown)
    LiteralAngles().visit(parse(marked))

    def escape(match: re.Match[str]) -> str:
        char = match[0]
        return char if match.start() in literal else html.escape(char)

    return re.sub(r"[<>]", escape, markdown)


_DOC_FIELD = re.compile(r"    (\*{0,2}\w+(?:\.\w+)*)( \([^)]*\))?:(?: (.*))?")


def _doc_fields(lines: list[str], start: int, result: list[str]) -> int:
    """Keep Google-style fields distinct without treating prose as a definition."""
    if lines[start] not in {"Attributes:", "Args:", "Keyword Args:", "Arguments:", "Raises:"}:
        return start
    pos = start + 1
    fields: list[str] = []
    while pos < len(lines) and lines[pos].startswith("    "):
        line = lines[pos]
        if match := _DOC_FIELD.fullmatch(line):
            name, annotation, description = match.groups("")
            fields.append(f"- `{name}`{annotation}: {description}".rstrip())
        elif fields and line.startswith("      "):
            fields.append("  " + line[8:] if line.startswith("        ") else line[4:])
        else:
            return start
        pos += 1
    if not fields:
        return start
    result.extend(("", f"**{lines[start][:-1]}**", "", *fields, ""))
    return pos


def _python_docstring(text: str) -> str:
    """Protect doctests before escaping prose or looking for Markdown links."""
    lines = text.split("\n")
    result: list[str] = []
    pos = 0
    while pos < len(lines):
        line = lines[pos]
        pos += 1
        # A matching reStructuredText title underline (e.g. chirp.plugin)
        # is prose, not an open Markdown fence that spans later members.
        previous = lines[pos - 2] if pos >= 2 else ""
        if line.startswith("~~~") and line == "~" * len(previous) and previous.strip():
            result.append("\\" + line)
            continue
        fence = _FENCE.fullmatch(line)
        if fence and not (fence[1].startswith("`") and "`" in fence[2]):
            # A prompt inside an authored fence is already literal. A shorter
            # marker or a marker of the other kind cannot close it.
            marker = fence[1]
            result.append(line)
            while pos < len(lines):
                body = lines[pos]
                pos += 1
                result.append(body)
                stripped = body.rstrip().lstrip(" ")
                if (
                    len(body) - len(body.lstrip(" ")) <= 3
                    and stripped.startswith(marker)
                    and not stripped.strip(marker[0])
                ):
                    break
            else:
                # One unclosed docstring must not absorb the next API member.
                result.append(marker)
            continue

        end = _doc_fields(lines, pos - 1, result)
        if end >= pos:
            pos = end
            continue

        # Protect unfenced snippets such as Example: followed by a typed call.
        if (
            line.startswith("    ")
            and previous.strip().casefold() in {"example:", "examples:"}
            and not _PROMPT.match(line)
        ):
            start = pos - 1
            while pos < len(lines) and (lines[pos].startswith("    ") or not lines[pos].strip()):
                pos += 1
            snippet = dedent("\n".join(lines[start:pos]))
            if _FENCE.fullmatch(snippet.split("\n", 1)[0]):
                # Process indented authored fences through the same closing rules.
                lines[start:pos] = snippet.split("\n")
                pos = start
                continue
            result.extend((_python_block(snippet.rstrip("\n")), ""))
            continue

        prompt = _PROMPT.match(line)
        if prompt:
            start = pos - 1
            # Expected output can be flush left even after indented prompts.
            # A blank line ends the transcript in a Python docstring.
            while pos < len(lines) and lines[pos].strip():
                if _FENCE.fullmatch(lines[pos]):
                    break
                pos += 1
            transcript = "\n".join(part.removeprefix(prompt[1]) for part in lines[start:pos])
            result.append(_python_block(transcript))
            continue

        result.append(line)
    return _escape_docstring_prose("\n".join(result))


def _render_markdown(md: str) -> tuple[str, ContentIR, str]:
    """Render API Markdown and derive navigation from the very same document."""
    from patitas import (
        HtmlRenderer,
        Markdown,
        create_default_registry,
        create_default_role_registry,
    )

    directives = create_default_registry()
    roles = create_default_role_registry()
    parser = Markdown(plugins=["all"], directive_registry=directives, role_registry=roles)
    document = parser.parse(md)
    content_ir = extract_content_ir(document)
    text = search_text(document, md).strip()
    renderer = HtmlRenderer(
        source=md, highlight=True, directive_registry=directives, role_registry=roles
    )
    try:
        body = renderer.render(document)
    except Exception:
        # The escaped fallback contains no headings to navigate to.
        return f"<pre>{html.escape(md)}</pre>", with_rendered_headings(content_ir, []), text
    return body, with_rendered_headings(content_ir, renderer.get_headings()), text


def _python_fields(element: DocElement) -> Iterator[str]:
    """Project declared fields and arguments without evaluating expressions."""
    is_class = element.element_type == "class"
    annotations = element.metadata.get("annotations", {})
    rows = []

    def cell(text: str) -> str:
        # Defaults can contain Markdown, raw HTML, pipes, and arbitrary literal strings.
        return re.sub(r"[&<>|\\`*\[\]~_]", lambda m: f"&#{ord(m[0])};", text)

    for name, value in element.metadata.get("defaults", {}).items():
        if element.element_type == "method" and name in {"cls", "self"}:
            continue
        annotation = annotations.get(name.lstrip("*")) or "—"
        if value is not None:
            default = cell(value)
        elif name.startswith("*"):
            default = "variadic"
        elif is_class and (
            not element.metadata.get("dataclass")
            or annotation.startswith(("ClassVar[", "typing.ClassVar["))
        ):
            default = "—"
        else:
            default = "required"
        rows.append(f"| `{name}` | {cell(annotation)} | {default} |")
    if rows:
        label = "Field" if is_class else "Parameter"
        yield f"| {label} | Type | Default |"
        yield "| --- | --- | --- |"
        yield from rows
        yield ""
    if not is_class and (returns := annotations.get("return")):
        yield f"**Returns** {cell(returns)}"
        yield ""


def _python_data(payload: object) -> str:
    """Inert reader data travels with frozen HTML, outside article text and search."""
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return f'<div hidden data-python="{html.escape(encoded)}"></div>\n'


def _members(module: DocElement) -> Iterator[DocElement]:
    for child in module.children:
        yield child
        yield from _members(child)


def _source_link(module: DocElement, config: dict[str, Any]) -> str:
    repo = str(config.get("github_repo") or "")
    if not module.source_file or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        return ""
    ref = quote(str(config.get("github_branch") or "HEAD"))
    return f"https://github.com/{repo}/blob/{ref}/{quote(module.source_file.as_posix())}"


def _element_to_markdown(element: Any, *, depth: int = 0) -> str:
    """Render a ``DocElement`` subtree as markdown."""
    lines: list[str] = []
    heading = "#" * min(depth + 1, 4)
    title = element.qualified_name or element.name
    lines.append(f"{heading} `{title}`")
    lines.append("")
    if element.description:
        lines.append(_python_docstring(element.description))
        lines.append("")

    if element.element_type in {"class", "function", "method"}:
        signature = (element.metadata or {}).get("signature")
        if signature:
            lines.append(_python_block(signature))
            lines.append("")

    if element.element_type in {"class", "function", "method"}:
        lines.extend(_python_fields(element))

    for child in element.children or ():
        if child.element_type in {"class", "function", "method", "attribute"}:
            lines.append(_element_to_markdown(child, depth=depth + 1))
    return "\n".join(lines)


def _plain_text_from_markdown(body_md: str) -> str:
    return re.sub(r"[#`*_>\[\]()]|https?://\S+", " ", body_md).strip()


def _legacy_fragments(module: DocElement, body: str) -> str:
    """Route 0.6.1 special-member links to the public owner without exposing hidden prose."""
    owners = {
        item.qualified_name: fragments
        for item in (module, *module.children)
        if (fragments := getattr(item, "metadata", {}).get("legacy_fragments"))
    }
    if not owners:
        return body
    existing = set(re.findall(r' id="([^"]+)"', body))

    def aliases(heading: re.Match[str]) -> str:
        result = heading[0]
        for suffix in owners.get(html.unescape(heading[2]), ()):
            fragment = heading[1] + suffix
            if fragment not in existing:
                result += f'<span id="{fragment}" aria-hidden="true"></span>'
                existing.add(fragment)
        return result

    return re.sub(r'<h[12] id="([^"]+)"><code>([^<]+)</code></h[12]>', aliases, body)


def python_module_url(output_prefix: str, qualified_name: str) -> str:
    """Return the canonical reference URL for a Python module or package."""
    slug = f"{output_prefix.strip('/')}/{qualified_name.replace('.', '/')}".strip("/")
    return f"/{slug}/"


def _direct_submodules(qualified_name: str, modules: list[DocElement]) -> list[DocElement]:
    """Return modules whose parent package is ``qualified_name``."""
    prefix = f"{qualified_name}."
    return [
        module
        for module in modules
        if module.qualified_name.startswith(prefix)
        and "." not in module.qualified_name[len(prefix) :]
    ]


def _submodule_markdown(output_prefix: str, modules: list[DocElement]) -> str:
    if not modules:
        return ""
    lines = ["## Modules", ""]
    lines.extend(
        f"- [{module.qualified_name}]({python_module_url(output_prefix, module.qualified_name)})"
        for module in modules
    )
    return "\n".join(lines)


def _module_doc_node(
    element: Any,
    *,
    output_prefix: str,
    display_name: str,
    weight: int,
    config: dict[str, Any],
    submodules: list[DocElement] | None = None,
) -> DocNode:
    url = python_module_url(output_prefix, element.qualified_name)
    slug = url.strip("/")
    body_md = _element_to_markdown(element)
    submodule_md = _submodule_markdown(output_prefix, submodules or [])
    if submodule_md:
        body_md = f"{body_md.rstrip()}\n\n{submodule_md}\n"
    body_html, content_ir, body_text = _render_markdown(body_md)
    body_html = _legacy_fragments(element, body_html)
    body_html += _python_data(
        {
            "source": _source_link(element, config),
            "members": [
                (member.qualified_name, member.element_type, member.line_number)
                for member in _members(element)
            ],
        }
    )
    description = (element.description or "").split("\n", 1)[0].strip()
    if _PROMPT.match(description) or _FENCE.fullmatch(description):
        description = ""
    return DocNode(
        url=url,
        slug=slug,
        title=element.qualified_name or element.name,
        description=description[:240],
        layout="doc",
        weight=weight,
        section=output_prefix,
        tags=frozenset({"autodoc", "api", display_name.lower().replace(" ", "-")}),
        body_md=body_md,
        body_html=body_html,
        body_text=body_text,
        toc=content_ir_to_toc(content_ir),
        source_path=element.source_file.as_posix() if element.source_file else "",
        meta={
            "source": "autodoc",
            "element_type": element.element_type,
            "qualified_name": element.qualified_name,
            "source_repo": config.get("github_repo"),
            "source_ref": config.get("github_branch"),
        },
        content_ir=content_ir,
    )


def autodoc_input_paths(config_path: Path, *, repo_root: Path) -> list[Path]:
    """Resolve the same local input roots as the Python and OpenAPI extractors."""
    config = load_autodoc_config(config_path)
    python = config.get("python") or {}
    api = config.get("openapi") or {}
    paths: list[Path] = []
    if python.get("enabled", True):
        for name in python.get("source_dirs") or ():
            if path := _resolve_source_dir(str(name), repo_root=repo_root):
                paths.append(path)
    if api.get("enabled"):
        for spec in api.get("specs") or api.get("sources") or ():
            if path := _resolve_openapi_spec_path(spec, repo_root=repo_root):
                paths.append(path)
    return paths


def generate_autodoc_nodes(
    config_path: Path,
    *,
    repo_root: Path | None = None,
    workers: int = 1,
) -> list[DocNode]:
    """Generate catalog nodes from autodoc.yaml (Python slice today)."""
    config = load_autodoc_config(config_path)
    if not config:
        return []

    repo = repo_root or config_path.parent.parent
    nodes: list[DocNode] = []

    python_cfg = config.get("python") or {}
    if python_cfg.get("enabled", True):
        nodes.extend(_python_nodes(python_cfg, repo_root=repo, config=config, workers=workers))

    openapi_cfg = config.get("openapi") or {}
    if openapi_cfg.get("enabled"):
        nodes.extend(_openapi_nodes(openapi_cfg, repo_root=repo, config=config))

    return nodes


_VENV_EXCLUDE_PATTERNS = frozenset({"*/.venv/*", "*/venv/*"})


def _exclude_patterns_for_source(source_dir: str, exclude: list[str]) -> list[str]:
    """Drop venv excludes when scanning an installed ``@package`` tree."""
    raw = str(source_dir).strip()
    if not raw.startswith("@"):
        return exclude
    return [pattern for pattern in exclude if pattern not in _VENV_EXCLUDE_PATTERNS]


def _resolve_source_dir(source_dir: str, *, repo_root: Path) -> Path | None:
    raw = str(source_dir).strip()
    if raw.startswith("@"):
        import importlib.util

        module_name = raw[1:].strip()
        spec = importlib.util.find_spec(module_name)
        if spec is None or not spec.origin:
            return None
        return Path(spec.origin).resolve().parent
    source_path = Path(raw)
    if not source_path.is_absolute():
        source_path = (repo_root / source_path).resolve()
    return source_path if source_path.exists() else None


def _python_source_root(source: Path, *, root: Path, installed: bool) -> Path:
    """Choose a stable base without exposing the checkout or installation prefix."""
    if not installed:
        if source.is_relative_to(root):
            return root
        # A standalone site's application root often sits next to src/.
        if source.is_relative_to(root.parent / "src"):
            return root.parent
    return source.parent


@dataclass(frozen=True, slots=True)
class _PythonSource:
    extractor: PythonExtractor
    path: Path
    exclude_root: Path | None
    base: Path
    label: str


def _python_sources(python_cfg: dict[str, Any], *, repo_root: Path) -> Iterator[_PythonSource]:
    exclude = list(python_cfg.get("exclude") or [])
    root = repo_root.resolve()
    for source_dir in python_cfg.get("source_dirs") or []:
        source_path = _resolve_source_dir(str(source_dir), repo_root=repo_root)
        if source_path is None:
            continue
        extractor = PythonExtractor(
            exclude_patterns=_exclude_patterns_for_source(str(source_dir), exclude),
            config=python_cfg,
        )
        # Authored exclusions are relative to the checkout. Installed packages
        # and external source trees get a root independent of their installation path.
        source_path = source_path.resolve()
        installed = str(source_dir).strip().startswith("@")
        local_source = not installed and source_path.is_relative_to(root)
        base = _python_source_root(source_path, root=root, installed=installed)
        label = str(source_dir).strip() if installed else source_path.relative_to(base).as_posix()
        yield _PythonSource(extractor, source_path, root if local_source else None, base, label)


def autodoc_source_files(config: dict[str, Any], *, repo_root: Path) -> Iterator[tuple[str, Path]]:
    """Pair stable input names with the files read by the enabled providers."""
    python_cfg = config.get("python") or {}
    if python_cfg.get("enabled", True):
        for source in _python_sources(python_cfg, repo_root=repo_root):
            for path in source.extractor.source_files(
                source.path, exclude_root=source.exclude_root
            ):
                yield f"python/{path.relative_to(source.base).as_posix()}", path
    openapi_cfg = config.get("openapi") or {}
    if openapi_cfg.get("enabled"):
        specs = openapi_cfg.get("specs") or openapi_cfg.get("sources") or ()
        for index, raw in enumerate(specs):
            path = _resolve_openapi_spec_path(raw, repo_root=repo_root)
            if path is not None:
                yield f"openapi/{index}", path


def python_modules(python_cfg: dict[str, Any], *, repo_root: Path) -> tuple[str, list[DocElement]]:
    """Return the source label and ordered public or configured Python module trees."""
    elements: list[DocElement] = []
    source_label = ""
    for source in _python_sources(python_cfg, repo_root=repo_root):
        if not source_label:
            source_label = source.label
        for element in source.extractor.extract(source.path, exclude_root=source.exclude_root):
            if element.source_file is not None:
                element.source_file = element.source_file.relative_to(source.base)
            elements.append(element)

    return source_label, sorted(elements, key=lambda module: module.qualified_name)


def _python_nodes(
    python_cfg: dict[str, Any],
    *,
    repo_root: Path,
    config: dict[str, Any],
    workers: int = 1,
) -> list[DocNode]:
    output_prefix = str(python_cfg.get("output_prefix") or "api").strip("/")
    display_name = str(config.get("python", {}).get("display_name") or "API Reference")
    source_label, modules = python_modules(python_cfg, repo_root=repo_root)

    def module_node(args: tuple[int, DocElement]) -> DocNode:
        index, element = args
        return _module_doc_node(
            element,
            output_prefix=output_prefix,
            display_name=display_name,
            weight=100 + index,
            config=config,
            submodules=_direct_submodules(element.qualified_name, modules),
        )

    if workers > 1 and len(modules) > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            nodes = list(pool.map(module_node, enumerate(modules)))
    else:
        nodes = list(map(module_node, enumerate(modules)))

    # Use the renderer's anchors, including duplicate suffixes, and the directory's
    # own links so mounted and base-path exports need no separate symbol feed.
    directory = {}
    for module, node in zip(modules, nodes, strict=True):
        members = {member.qualified_name: member.element_type for member in _members(module)}
        directory[module.qualified_name] = [
            (item.text.removeprefix(module.qualified_name + "."), members[item.text], item.anchor)
            for item in node.toc
            if item.text in members
        ]

    index_slug = output_prefix
    index_url = f"/{index_slug}/"
    index_md = "\n".join(
        [
            f"# {display_name}",
            "",
            f"Auto-generated from `{source_label}`.",
            "",
            "## Modules",
            "",
            *[
                f"- [{m.qualified_name}]({python_module_url(output_prefix, m.qualified_name)})"
                for m in modules
            ],
        ]
    )
    index_html, index_ir, index_text = _render_markdown(index_md)
    nodes.insert(
        0,
        DocNode(
            url=index_url,
            slug=index_slug,
            title=display_name,
            description=f"Python API reference ({len(modules)} modules)",
            layout="doc",
            weight=50,
            section=output_prefix,
            tags=frozenset({"autodoc", "api"}),
            body_md=index_md,
            body_html=index_html + _python_data(directory),
            body_text=index_text,
            toc=content_ir_to_toc(index_ir),
            source_path="autodoc:python:index",
            meta={
                "source": "autodoc",
                "element_type": "index",
                "source_repo": config.get("github_repo"),
                "source_ref": config.get("github_branch"),
            },
            content_ir=index_ir,
        ),
    )

    return nodes


def _openapi_nodes(
    openapi_cfg: dict[str, Any],
    *,
    repo_root: Path,
    config: dict[str, Any],
) -> list[DocNode]:
    """Generate catalog-native API operation nodes from OpenAPI specs."""
    output_prefix = str(openapi_cfg.get("output_prefix") or "api/openapi").strip("/")
    display_name = str(openapi_cfg.get("display_name") or "OpenAPI Reference")
    specs = openapi_cfg.get("specs") or openapi_cfg.get("sources") or ()
    nodes: list[DocNode] = []
    operation_nodes: list[DocNode] = []

    for raw in specs:
        spec_path = _resolve_openapi_spec_path(raw, repo_root=repo_root)
        if spec_path is None:
            continue
        spec = _load_openapi_spec(spec_path)
        if not spec:
            continue
        info = _openapi_mapping(spec.get("info"))
        spec_title = str(
            info.get("title")
            or (raw.get("title") if isinstance(raw, dict) else "")
            or spec_path.stem.replace("-", " ").title()
        )
        spec_slug = _slugify(spec_title) or spec_path.stem
        # Only the loader needs the machine-local path. Keep exported provenance
        # portable even for absolute paths with parent segments or symlinks.
        root, resolved = repo_root.resolve(), spec_path.resolve()
        source = (
            resolved.relative_to(root) if resolved.is_relative_to(root) else Path(spec_path.name)
        )
        spec_prefix = f"{output_prefix}/{spec_slug}".strip("/")
        operation_nodes.extend(
            _openapi_operation_nodes(
                spec,
                spec_path=source,
                spec_prefix=spec_prefix,
                display_name=display_name,
                config=config,
                try_it_config=_openapi_mapping(openapi_cfg.get("try_it")),
            )
        )

    if not operation_nodes:
        return []

    count = len(operation_nodes)
    total = f"{count} operation{'s' if count != 1 else ''}"
    index_md = "\n".join(
        [
            f"# {display_name}",
            "",
            f"Catalog-native API operation reference ({total}).",
            "",
            "## Operations",
            "",
            *[
                f"- [{node.title}]({node.url})"
                for node in sorted(operation_nodes, key=lambda item: (item.source_path, item.title))
            ],
        ]
    )
    index_html, index_ir, _ = _render_markdown(index_md)
    nodes.append(
        DocNode(
            url=f"/{output_prefix}/",
            slug=output_prefix,
            title=display_name,
            description=f"OpenAPI operation reference ({total})",
            layout="api_reference",
            weight=60,
            section=output_prefix.split("/", 1)[0],
            tags=frozenset({"autodoc", "api", "openapi"}),
            body_md=index_md,
            body_html=index_html,
            toc=content_ir_to_toc(index_ir),
            source_path="autodoc:openapi:index",
            meta={"source": "autodoc", "element_type": "api_index", "source_provider": "openapi"},
            content_ir=index_ir,
            body_text=_plain_text_from_markdown(index_md),
        )
    )
    nodes.extend(operation_nodes)
    return nodes


def _resolve_openapi_spec_path(raw: Any, *, repo_root: Path) -> Path | None:
    value = raw.get("path") if isinstance(raw, dict) else raw
    if not value:
        return None
    path = Path(str(value))
    if not path.is_absolute():
        path = (repo_root / path).resolve()
    return path if path.is_file() else None


def _load_openapi_spec(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        import json

        data = json.loads(raw)
    else:
        data = yaml.safe_load(raw)
    return data if isinstance(data, dict) else {}


def _openapi_mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _query_examples(param: dict[str, Any]) -> list[str]:
    """Short public scalar presets from OpenAPI parameters and JSON Schema."""
    schema = _openapi_mapping(param.get("schema"))
    examples = schema.get("examples")
    values = [param.get("example"), schema.get("example")]
    if isinstance(examples, list):
        values.extend(examples[:6])
    for record in _openapi_mapping(param.get("examples")).values():
        values.append(_openapi_mapping(record).get("value"))
        if len(values) >= 10:
            break
    presets = []
    for value in values:
        if not isinstance(value, str | bool | int | float):
            continue
        text = str(value).lower() if isinstance(value, bool) else str(value)
        if 0 < len(text) <= 120 and text not in presets:
            presets.append(text)
    return presets[:6]


def _local_component(spec: dict[str, Any], value: Any, kind: str = "schemas") -> dict[str, Any]:
    """Resolve a single local OpenAPI reference without fetching external documents."""
    record = _openapi_mapping(value)
    ref = str(record.get("$ref", ""))
    prefix = f"#/components/{kind}/"
    if not ref.startswith(prefix):
        return record
    components = _openapi_mapping(spec.get("components"))
    return _openapi_mapping(_openapi_mapping(components.get(kind)).get(ref.removeprefix(prefix)))


def _response_note(spec: dict[str, Any], code: str, value: Any) -> str:
    note = _schema_summary(_openapi_mapping(value)) or _schema_summary(
        _local_component(spec, value, "responses")
    )
    if note.lower() in {"", "response"} and re.fullmatch(r"[0-9]{3}", code):
        try:
            return HTTPStatus(int(code)).phrase
        except ValueError:
            return note
    return note


def _schema_summary(prop: dict[str, Any]) -> str:
    """Short plain text for inline controls, independent of example payloads."""
    text = str(prop.get("description") or "").strip().partition("\n")[0]
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text).replace("`", "")
    return text if len(text) <= 160 else text[:159].rsplit(" ", 1)[0] + "…"


def _request_shape(
    spec: dict[str, Any], operation: dict[str, Any]
) -> tuple[str, list[dict[str, Any]]]:
    """Offer an editable JSON outline from public field types, never authored values."""
    body = _local_component(spec, operation.get("requestBody"), "requestBodies")
    media = _openapi_mapping(_openapi_mapping(body.get("content")).get("application/json"))
    # Only project names and types. Bound the whole tree, including recursive
    # references, and never serialize a component, default or example verbatim.
    remaining = 160
    scalar = {"string": "string", "integer": 0, "number": 0, "boolean": False}

    def project(raw: Any, depth: int) -> dict[str, Any] | None:
        nonlocal remaining
        if remaining <= 0 or depth > 5:
            return None
        remaining -= 1
        prop = _local_component(spec, raw)
        if any(
            item.get("readOnly") or item.get("writeOnly") or item.get("format") == "password"
            for item in (prop, _openapi_mapping(raw))
        ):
            return None
        choices = prop.get("oneOf") or prop.get("anyOf")
        if isinstance(choices, list):
            variants = [v for item in choices[:12] if (v := project(item, depth + 1))]
            if not variants:
                return None
            return {
                "type": "choice",
                "description": _schema_summary(prop),
                "choices": variants,
                "value": variants[0]["value"],
            }
        kind = str(prop.get("type", "object" if "properties" in prop else ""))
        result: dict[str, Any] = {"type": kind, "description": _schema_summary(prop)}
        if kind in scalar:
            return {**result, "value": scalar[kind]}
        if kind == "array":
            item = project(prop.get("items"), depth + 1)
            return {**result, "items": item, "value": [item["value"]]} if item else None
        if kind != "object":
            return None
        required = prop.get("required")
        required = (
            {name for name in required if isinstance(name, str)}
            if isinstance(required, list)
            else set()
        )
        properties = _openapi_mapping(prop.get("properties"))
        children = []
        for name in sorted(properties, key=lambda name: name not in required):
            if remaining <= 0:
                break
            if field := project(properties[name], depth + 1):
                children.append({**field, "name": name, "required": name in required})
        if not children:
            return None
        value = {child["name"]: child["value"] for child in children if child["required"]}
        return {**result, "children": children, "value": value}

    root = project(media.get("schema"), 0)
    if not root or root["type"] != "object":
        return "", []
    fields = root["children"]
    skeleton = {field["name"]: field["value"] for field in fields[:24]}
    for field in fields:
        field["schema_json"] = json.dumps(field, ensure_ascii=False, separators=(",", ":"))
        # The reader receives the tree only once, as inert, escaped data.
        for detail in ("children", "items", "choices", "value"):
            field.pop(detail, None)
    return json.dumps(skeleton, indent=2, ensure_ascii=False), fields


def _response_fields(spec: dict[str, Any], operation: dict[str, Any]) -> list[dict[str, Any]]:
    """Summarize the first documented success payload, following local schema refs only."""

    def properties(shape: dict[str, Any], *, nested: bool) -> list[dict[str, Any]]:
        # Limit expansion to one level, including self-referential array items.
        # Never copy raw schema objects, defaults or payloads into the reader.
        fields: list[dict[str, Any]] = []
        required = shape.get("required")
        for name, raw in _openapi_mapping(shape.get("properties")).items():
            prop = _local_component(spec, raw)
            if prop.get("writeOnly") is True or _openapi_mapping(raw).get("writeOnly") is True:
                continue
            field: dict[str, Any] = {
                "name": str(name),
                "description": str(prop.get("description") or ""),
                "type": str(prop.get("type") or "any"),
                "required": isinstance(required, list) and name in required,
            }
            example = prop.get("example")
            if isinstance(example, str | bool | int) and len(str(example)) <= 160:
                field["example_json"] = json.dumps(example)
            if not nested:
                child = (
                    _local_component(spec, prop.get("items")) if field["type"] == "array" else prop
                )
                field["children"] = properties(child, nested=True)
            fields.append(field)
        return fields

    responses = _openapi_mapping(operation.get("responses"))
    for code in sorted(responses, key=str):
        if not str(code).startswith("2"):
            continue
        content = _openapi_mapping(
            _local_component(spec, responses[code], "responses").get("content")
        )
        schema = _local_component(
            spec, _openapi_mapping(content.get("application/json")).get("schema")
        )
        choices = schema.get("oneOf") or schema.get("anyOf")
        variants = choices if isinstance(choices, list) else [schema]
        fields = []
        for index, variant in enumerate(variants, start=1):
            shape = _local_component(spec, variant)
            label = ""
            if len(variants) > 1:
                ref = str(_openapi_mapping(variant).get("$ref", "")).rsplit("/", 1)[-1]
                label = str(shape.get("title") or ref or f"Option {index}")
            collection = shape.get("type") == "array"
            if collection:
                shape = _local_component(spec, shape.get("items"))
                if shape.get("writeOnly") is True:
                    continue
            for field in properties(shape, nested=False):
                if collection:
                    field["array_item"] = True
                fields.append({**field, "variant": label, "status": str(code)})
        if fields:
            return fields
    return []


def _openapi_operation_nodes(
    spec: dict[str, Any],
    *,
    spec_path: Path,
    spec_prefix: str,
    display_name: str,
    config: dict[str, Any],
    try_it_config: dict[str, Any],
) -> list[DocNode]:
    nodes: list[DocNode] = []
    paths = _openapi_mapping(spec.get("paths"))
    server_records = _openapi_server_records(spec)
    servers = [record["label"] for record in server_records]
    global_security = _openapi_auth(spec.get("security"))
    for path, raw_item in sorted(paths.items()):
        item = _openapi_mapping(raw_item)
        for method, raw_operation in sorted(item.items()):
            method_l = str(method).lower()
            if method_l not in {
                "get",
                "put",
                "post",
                "delete",
                "patch",
                "options",
                "head",
                "trace",
            }:
                continue
            if not isinstance(raw_operation, dict):
                continue
            operation = _openapi_mapping(raw_operation)
            operation_id = str(
                operation.get("operationId") or _operation_id_from_path(method_l, str(path))
            )
            tags = [str(tag) for tag in operation.get("tags") or [] if str(tag).strip()]
            schemas = sorted(_collect_schema_refs(operation))
            examples = sorted(_collect_example_names(operation))
            request_bodies = sorted(_collect_request_body_names(operation))
            responses = sorted(str(key) for key in operation.get("responses") or {})
            auth = _openapi_auth(operation.get("security")) or global_security
            external_docs = _openapi_external_docs(operation.get("externalDocs"))
            summary = str(
                operation.get("summary") or operation.get("description") or operation_id
            ).strip()
            description = summary.split("\n", 1)[0][:240]
            parameters = _query_parameters(item, operation, spec)
            skeleton, request_fields = _request_shape(spec, operation)
            api_operation = {
                "operation_id": operation_id,
                "method": method_l.upper(),
                "path": str(path),
                "summary": summary,
                "tags": tags,
                "schemas": schemas,
                "request_bodies": request_bodies,
                "request_skeleton": skeleton,
                "request_fields": request_fields,
                "responses": responses,
                "response_notes": {
                    str(code): _response_note(spec, str(code), value)
                    for code, value in _openapi_mapping(operation.get("responses")).items()
                },
                "response_fields": _response_fields(spec, operation),
                "query_names": list(parameters),
                "query_examples": {
                    key: examples_for_key
                    for key, param in parameters.items()
                    if (examples_for_key := _query_examples(param))
                },
                "examples": examples,
                "auth": auth,
                "environments": servers,
                "external_docs": external_docs,
                "source_spec": spec_path.as_posix(),
            }
            api_try_it = _openapi_try_it_contract(
                api_operation,
                try_it_config=try_it_config,
                auth=auth,
                examples=examples,
                servers=server_records,
                spec_path=spec_path,
                config=config,
            )
            body_md = _openapi_operation_markdown(api_operation, operation, parameters)
            slug = f"{spec_prefix}/{_slugify(operation_id) or operation_id.lower()}".strip("/")
            meta = {
                "source": "autodoc",
                "source_provider": "openapi",
                "source_repo": config.get("github_repo"),
                "source_ref": config.get("github_branch"),
                "generated_from": spec_path.as_posix(),
                "element_type": "api_operation",
                "operation_id": operation_id,
                "api_operation": api_operation,
                "api_try_it": api_try_it,
                "api_tags": tags,
                "api_schemas": schemas,
                "api_request_bodies": request_bodies,
                "api_responses": responses,
                "api_examples": examples,
                "api_auth": auth,
                "api_environments": servers,
                "implements": f"api:{operation_id}",
            }
            body_html, content_ir, _ = _render_markdown(body_md)
            nodes.append(
                DocNode(
                    url=f"/{slug}/",
                    slug=slug,
                    title=f"{method_l.upper()} {path}",
                    description=description,
                    layout="api_reference",
                    weight=120 + len(nodes),
                    section=spec_prefix.split("/", 1)[0],
                    tags=frozenset({"autodoc", "api", "openapi", *[tag.lower() for tag in tags]}),
                    body_md=body_md,
                    body_html=body_html,
                    toc=content_ir_to_toc(content_ir),
                    source_path=spec_path.as_posix(),
                    meta=meta,
                    content_ir=content_ir,
                    content_format="openapi-operation",
                    body_text=_plain_text_from_markdown(body_md),
                )
            )
    return nodes


def _operation_id_from_path(method: str, path: str) -> str:
    parts = [method, *re.findall(r"[A-Za-z0-9]+", path)]
    return "-".join(parts)


def _collect_schema_refs(value: Any) -> set[str]:
    refs: set[str] = set()
    if isinstance(value, dict):
        ref = value.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
            refs.add(ref.rsplit("/", 1)[-1])
        for item in value.values():
            refs.update(_collect_schema_refs(item))
    elif isinstance(value, list):
        for item in value:
            refs.update(_collect_schema_refs(item))
    return refs


def _collect_example_names(operation: dict[str, Any]) -> set[str]:
    names: set[str] = set()

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            examples = value.get("examples")
            if isinstance(examples, dict):
                names.update(str(key) for key in examples)
            if "example" in value:
                names.add("inline")
            for item in value.values():
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    visit(operation)
    return names


def _collect_request_body_names(operation: dict[str, Any]) -> set[str]:
    request_body = operation.get("requestBody")
    if not isinstance(request_body, dict):
        return set()
    refs = _collect_schema_refs(request_body)
    if refs:
        return refs
    return {"requestBody"}


def _openapi_auth(security: Any) -> list[str]:
    schemes: list[str] = []
    if isinstance(security, list):
        for item in security:
            if isinstance(item, dict):
                schemes.extend(str(key) for key in item)
    return sorted(dict.fromkeys(schemes))


def _openapi_environments(spec: dict[str, Any]) -> list[str]:
    return [record["label"] for record in _openapi_server_records(spec)]


def _openapi_server_records(spec: dict[str, Any]) -> list[dict[str, str]]:
    servers = spec.get("servers")
    records: list[dict[str, str]] = []
    if isinstance(servers, list):
        for index, server in enumerate(servers, start=1):
            if not isinstance(server, dict):
                continue
            url = str(server.get("url") or "").strip()
            label = str(server.get("description") or url or f"server-{index}").strip()
            if not label:
                continue
            record = {
                "id": _slugify(label) or f"server-{index}",
                "label": label,
                "url": url,
            }
            if record not in records:
                records.append(record)
    return sorted(records, key=lambda item: item["label"])


def _try_it_boundary_value(
    config: dict[str, Any], try_it_config: dict[str, Any], key: str, default: str
) -> str:
    value = try_it_config.get(key) or config.get(key)
    return str(value).strip() if value not in (None, "") else default


def _try_it_token_refs(try_it_config: dict[str, Any]) -> dict[str, str]:
    raw = try_it_config.get("tokens") or try_it_config.get("auth_tokens") or {}
    if isinstance(raw, dict):
        return {str(key): str(value) for key, value in raw.items() if value}
    refs: dict[str, str] = {}
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            scheme = item.get("scheme") or item.get("name")
            token_ref = item.get("env") or item.get("token_env") or item.get("token_ref")
            if scheme and token_ref:
                refs[str(scheme)] = str(token_ref)
    return refs


def _openapi_try_it_contract(
    api_operation: dict[str, Any],
    *,
    try_it_config: dict[str, Any],
    auth: list[str],
    examples: list[str],
    servers: list[dict[str, str]],
    spec_path: Path,
    config: dict[str, Any],
) -> dict[str, Any]:
    """Secure, renderer-agnostic API playground contract.

    The contract intentionally describes live request requirements without
    exposing token values or enabling direct browser calls by default.
    """
    token_refs = _try_it_token_refs(try_it_config)
    live_cfg = _openapi_mapping(try_it_config.get("live"))
    proxy_path = str(live_cfg.get("proxy_path") or try_it_config.get("proxy_path") or "").strip()
    live_enabled = bool(live_cfg.get("enabled") or try_it_config.get("live_enabled")) and bool(
        proxy_path
    )
    fallback_mode = "mock" if examples else "static"
    auth_records = [
        {
            "scheme": scheme,
            "token_ref": token_refs.get(scheme),
            "storage": "server_only",
            "exposed_to_static": False,
            "configured": scheme in token_refs,
        }
        for scheme in auth
    ]
    return {
        "schema_version": 1,
        "operation_id": api_operation["operation_id"],
        "modes": [
            {
                "id": "static",
                "available": True,
                "request_behavior": "render_only",
                "requires": [],
            },
            {
                "id": "mock",
                "available": bool(examples),
                "request_behavior": "local_sample",
                "requires": ["openapi_examples"] if examples else [],
                "disabled_reason": ""
                if examples
                else "OpenAPI examples are not defined for this operation.",
            },
            {
                "id": "live",
                "available": live_enabled,
                "request_behavior": "authenticated_proxy",
                "requires": ["server_proxy", *[f"auth:{scheme}" for scheme in auth]],
                "proxy_path": proxy_path or None,
                "disabled_reason": ""
                if live_enabled
                else "Authenticated live requests require a configured server-side try-it proxy.",
            },
        ],
        "boundaries": {
            "tenant": _try_it_boundary_value(config, try_it_config, "tenant", "default"),
            "site": _try_it_boundary_value(config, try_it_config, "site", "docs"),
            "mount": _try_it_boundary_value(config, try_it_config, "mount", "catalog-mount"),
            "source_spec": spec_path.as_posix(),
        },
        "base_urls": [
            {
                **record,
                "scope": "tenant/site/mount",
                "base_url_env": str(try_it_config.get("base_url_env") or "").strip() or None,
            }
            for record in servers
        ],
        "auth": auth_records,
        "static_export": {
            "live_requests": "disabled",
            "fallback_mode": fallback_mode,
            "reason": "Static exports never expose tokens or direct authenticated live requests.",
        },
    }


def _openapi_external_docs(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, dict):
        return []
    url = str(value.get("url") or "").strip()
    if not url:
        return []
    description = str(value.get("description") or "External docs").strip() or "External docs"
    return [{"url": url, "description": description}]


def _query_parameters(
    path_item: dict[str, Any], operation: dict[str, Any], spec: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    """An operation may override a path-level parameter of the same name."""
    params: dict[str, dict[str, Any]] = {}
    shared = _openapi_mapping(_openapi_mapping(spec.get("components")).get("parameters"))
    prefix = "#/components/parameters/"
    for scope in (path_item, operation):
        entries = scope.get("parameters")
        if not isinstance(entries, list):
            continue
        for entry in entries:
            ref = str(_openapi_mapping(entry).get("$ref", ""))
            if ref.startswith(prefix):
                key = ref.removeprefix(prefix).replace("~1", "/").replace("~0", "~")
                entry = shared.get(key)
            if not isinstance(entry, dict) or entry.get("in") != "query":
                continue
            name = entry.get("name")
            if isinstance(name, str) and name.strip():
                params[name] = entry
    return params


def _query_parameter_rows(params: dict[str, dict[str, Any]]) -> list[str]:
    def cell(value: object) -> str:
        # Keep table cells on one line and render user-supplied prose as text.
        text = " ".join(str(value).split())
        return re.sub(r"[&<>|\\`*\[\]~]", lambda m: f"&#{ord(m[0])};", text)

    rows = []
    for name, param in params.items():
        schema = param.get("schema")
        kind = schema.get("type") if isinstance(schema, dict) else None
        required = " · required" if param.get("required") is True else ""
        description = cell(param.get("description") or "")
        example = param.get("example")
        if isinstance(example, (str, bool, int, float)):
            description += f" Example: {cell(example)}"
        rows.append(f"| {cell(name)}{required} | {cell(kind or '—')} | {description.strip()} |")
    return rows


def _openapi_operation_markdown(
    api_operation: dict[str, Any], operation: dict[str, Any], parameters: dict[str, dict[str, Any]]
) -> str:
    lines = [
        f"# {api_operation['method']} {api_operation['path']}",
        "",
        _markdown_safe_text(str(api_operation["summary"])),
        "",
        f"- Operation ID: `{api_operation['operation_id']}`",
    ]
    for label, key in (
        ("Tags", "tags"),
        ("Schemas", "schemas"),
        ("Request bodies", "request_bodies"),
        ("Responses", "responses"),
        ("Examples", "examples"),
        ("Auth", "auth"),
        ("Environments", "environments"),
    ):
        values = api_operation.get(key) or []
        if values:
            lines.append(f"- {label}: " + ", ".join(f"`{value}`" for value in values))
    description = str(operation.get("description") or "").strip()
    if description and description != api_operation["summary"]:
        prose = _markdown_safe_text(description)
        # Keep blockquote markers while continuing to escape raw HTML in the spec.
        prose = re.sub(r"(?m)^&gt;(?= |$)", ">", prose)
        prose = re.sub(
            r"(?m)^> \[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*$",
            lambda match: "> **" + match[1].title() + "**",
            prose,
        )
        lines.extend(("", "## Description", "", prose))
    if rows := _query_parameter_rows(parameters):
        lines.extend(
            (
                "",
                "## Query parameters",
                "",
                "| Name | Type | Description |",
                "| --- | --- | --- |",
                *rows,
            )
        )
    external_docs = api_operation.get("external_docs") or []
    if external_docs:
        lines.extend(("", "## External docs", ""))
        for item in external_docs:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            label = str(item.get("description") or "External docs").strip() or "External docs"
            if url:
                lines.append(f"- [{_markdown_safe_text(label)}]({url})")
    return "\n".join(lines) + "\n"
