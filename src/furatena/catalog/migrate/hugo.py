"""Hugo documentation site importer and reusable migration dry-run report."""

from __future__ import annotations

import collections
import html
import json
import logging
import re
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from furatena.catalog.migrate.hugo_images import ArticleImages
from furatena.catalog.migrate.hugo_links import (
    ImportLinks,
    audit_rendered_articles,
    load_link_map,
    load_source_sitemaps,
    local_redirects,
    redirect_chain,
)

_LOG = logging.getLogger(__name__)

_RTL_CODES: frozenset[str] = frozenset({"ar", "he", "fa", "ur", "yi", "dv", "ku", "ps", "sd"})

_DEFAULT_HEADINGS: dict[str, str] = {
    "prerequisites": "Prerequisites",
    "objectives": "Objectives",
    "before-you-begin": "Before you begin",
    "whatsnext": "What's next",
    "cleanup": "Cleaning up",
    "lessoncontent": "Lesson content",
    "options": "Options",
    "synopsis": "Synopsis",
    "examples": "Examples",
    "seealso": "See also",
}

_ADMONITION_MAP: dict[str, str] = {
    "note": "note",
    "warning": "warning",
    "caution": "caution",
    "tip": "tip",
    "info": "info",
    "important": "important",
    "danger": "danger",
    "pageinfo": "note",
}

_ALERT_COLOR_MAP: dict[str, str] = {
    "info": "note",
    "primary": "note",
    "secondary": "note",
    "warning": "warning",
    "danger": "caution",
    "success": "tip",
}

_CODE_EXT_LANG: dict[str, str] = {
    ".yaml": "yaml",
    ".yml": "yaml",
    ".json": "json",
    ".sh": "bash",
    ".bash": "bash",
    ".py": "python",
    ".go": "go",
    ".js": "javascript",
    ".ts": "typescript",
    ".toml": "toml",
    ".xml": "xml",
    ".html": "html",
    ".css": "css",
    ".sql": "sql",
    ".tf": "hcl",
    ".rb": "ruby",
    ".java": "java",
    ".rs": "rust",
    ".c": "c",
    ".cpp": "cpp",
    ".dockerfile": "dockerfile",
    ".txt": "text",
    ".conf": "text",
    ".ini": "ini",
}

_SHORTCODE_TOKEN_RE = re.compile(
    r"\{\{([<%])\s*(/?)\s*([A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*)(.*?)\s*(/?)\s*([%>])\}\}",
    re.DOTALL,
)
_ATTR_RE = re.compile("([A-Za-z0-9_-]+)\\s*=\\s*(?:\"([^\"]*)\"|'([^']*)'|([^\\s\"'=<>]+))")
_POS_ARG_RE = re.compile("(?:\"([^\"]*)\"|'([^']*)'|([^\\s\"'=<>]+))")


@dataclass(frozen=True, slots=True)
class HugoLanguage:
    """One language configured in a Hugo site."""

    code: str
    name: str
    content_dir: str = "content"
    weight: int = 0
    rtl: bool = False
    hreflang: str = ""

    @property
    def direction(self) -> str:
        return "rtl" if self.rtl else "ltr"


@dataclass(frozen=True, slots=True)
class HugoSiteConfig:
    """Normalized metadata parsed from a Hugo repository."""

    source_root: Path
    config_file: str
    title: str
    base_url: str
    default_language: str
    content_dir: str
    themes: tuple[str, ...]
    languages: tuple[HugoLanguage, ...]
    params: dict[str, Any]
    i18n_strings: dict[str, dict[str, str]]
    layout_style: str
    redirects: dict[str, str] = field(default_factory=dict)
    ignored_suffixes: tuple[str, ...] = ()
    ignored_prefixes: tuple[str, ...] = ()
    unrendered_pages: tuple[str, ...] = ()
    review_patterns: tuple[str, ...] = ()


@dataclass
class ShortcodeStats:
    """Tracks native conversions vs. unsupported shortcodes."""

    converted: collections.Counter[str] = field(default_factory=collections.Counter)
    unsupported: collections.Counter[str] = field(default_factory=collections.Counter)
    unsupported_samples: dict[str, list[str]] = field(default_factory=dict)

    substitutions: collections.Counter[str] = field(default_factory=collections.Counter)

    def record_substitution(self, name: str) -> None:
        self.substitutions[name] += 1
        self.record_converted(name)

    def record_converted(self, name: str) -> None:
        self.converted[name] += 1

    def record_unsupported(self, name: str, location: str) -> None:
        self.unsupported[name] += 1
        samples = self.unsupported_samples.setdefault(name, [])
        if len(samples) < 5 and location not in samples:
            samples.append(location)


@dataclass(frozen=True, slots=True)
class LocaleImportMetrics:
    """Per-locale counts from importing a Hugo content tree."""

    code: str
    name: str
    direction: str
    source_files: int
    imported_pages: int
    skipped_drafts: int
    skipped_headless: int
    parse_errors: int
    missing_translations: int
    coverage_pct: float


@dataclass(frozen=True, slots=True)
class HugoImportResult:
    """Summary of importing a Hugo site into a Furatena project."""

    site: HugoSiteConfig
    output_dir: Path
    selected_locales: tuple[str, ...]
    section_filter: str | None
    import_seconds: float
    locale_metrics: tuple[LocaleImportMetrics, ...]
    aliases: tuple[tuple[str, str], ...]
    converted_shortcodes: dict[str, int]
    unsupported_shortcodes: dict[str, int]
    unsupported_samples: dict[str, tuple[str, ...]]
    warnings: tuple[str, ...]
    default_canonical_slugs: tuple[str, ...]
    link_audit: dict[str, Any] = field(default_factory=dict)
    image_audit: dict[str, Any] = field(default_factory=dict)
    video_audit: dict[str, Any] = field(default_factory=dict)
    shortcode_substitutions: dict[str, int] = field(default_factory=dict)


def _load_structured_file(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace")
    suffix = path.suffix.lower()
    if suffix == ".toml":
        data = tomllib.loads(text)
    elif suffix in {".yaml", ".yml"}:
        data = yaml.safe_load(text) or {}
    elif suffix == ".json":
        data = json.loads(text)
    else:
        return {}
    return data if isinstance(data, dict) else {}


def _load_i18n_strings(source_root: Path) -> dict[str, dict[str, str]]:
    i18n_dir = source_root / "i18n"
    if not i18n_dir.is_dir():
        return {}
    result: dict[str, dict[str, str]] = {}
    # Hugo permits both i18n/<locale>.toml and a directory of bundles
    # under i18n/<locale>/. Merge bundles in deterministic filename order.
    for path in sorted((*i18n_dir.iterdir(), *i18n_dir.glob("*/*"))):
        if not path.is_file() or path.suffix.lower() not in {".toml", ".yaml", ".yml", ".json"}:
            continue
        lang = (path.stem if path.parent == i18n_dir else path.parent.name).lower()
        try:
            raw = _load_structured_file(path)
        except Exception:
            _LOG.debug("Skipping unreadable Hugo i18n file %s", path)
            continue
        strings: dict[str, str] = {}
        for key, value in raw.items():
            if isinstance(value, dict) and "other" in value:
                strings[str(key)] = str(value["other"])
            elif isinstance(value, str):
                strings[str(key)] = value
        if strings:
            result.setdefault(lang, {}).update(strings)
    return result


def parse_hugo_site_config(source_root: Path) -> HugoSiteConfig:
    """Discover and parse Hugo site configuration (single-file or config/_default)."""
    root = source_root.resolve()
    raw: dict[str, Any] = {}
    config_file = ""

    single_candidates = (
        "hugo.toml",
        "hugo.yaml",
        "hugo.yml",
        "hugo.json",
        "config.toml",
        "config.yaml",
        "config.yml",
        "config.json",
    )
    for name in single_candidates:
        candidate = root / name
        if candidate.is_file():
            raw = _load_structured_file(candidate)
            config_file = name
            break

    config_default = root / "config" / "_default"
    if config_default.is_dir():
        merged: dict[str, Any] = dict(raw)
        found_files: list[str] = []
        for stem in ("hugo", "config", "languages", "params", "menus"):
            for ext in (".toml", ".yaml", ".yml", ".json"):
                candidate = config_default / f"{stem}{ext}"
                if not candidate.is_file():
                    continue
                found_files.append(f"config/_default/{stem}{ext}")
                data = _load_structured_file(candidate)
                if stem == "languages":
                    merged["languages"] = data
                elif stem == "params":
                    existing = merged.get("params")
                    merged["params"] = {
                        **(existing if isinstance(existing, dict) else {}),
                        **data,
                    }
                elif stem == "menus":
                    merged["menu"] = data
                else:
                    merged.update(data)
        raw = merged
        if not config_file and found_files:
            config_file = ", ".join(found_files)

    title = str(raw.get("title") or root.name).strip()
    base_url = str(raw.get("baseURL") or raw.get("baseUrl") or "").strip()
    if not base_url:
        for filename in single_candidates:
            live = root / "config/live" / filename
            if live.is_file() and live.resolve().is_relative_to(root):
                origin = str(_load_structured_file(live).get("baseURL", ""))
                if re.fullmatch(r"https://[\w.-]+/?", origin):
                    base_url = origin
                    break
    default_lang = (
        str(raw.get("defaultContentLanguage") or raw.get("languageCode") or "en").strip().lower()
    )
    content_dir = str(raw.get("contentDir") or "content").strip()

    themes: list[str] = []
    theme_raw = raw.get("theme")
    if isinstance(theme_raw, str) and theme_raw.strip():
        themes.append(theme_raw.strip())
    elif isinstance(theme_raw, list):
        themes.extend(str(item).strip() for item in theme_raw if str(item).strip())
    module_raw = raw.get("module")
    if isinstance(module_raw, dict):
        imports = module_raw.get("imports")
        if isinstance(imports, list):
            for entry in imports:
                if isinstance(entry, dict) and entry.get("path"):
                    themes.append(str(entry["path"]).strip())
    go_mod = root / "go.mod"
    if go_mod.is_file() and not themes:
        for line in go_mod.read_text(encoding="utf-8", errors="ignore").splitlines():
            if "docsy" in line.lower() or "theme" in line.lower():
                parts = line.strip().split()
                if parts:
                    themes.append(parts[0])

    languages_raw = raw.get("languages")
    languages: list[HugoLanguage] = []
    seen_codes: set[str] = set()
    if isinstance(languages_raw, dict):
        for code_raw, entry in languages_raw.items():
            if not isinstance(entry, dict):
                continue
            code = str(code_raw).strip().lower()
            if not code or code in seen_codes:
                continue
            seen_codes.add(code)
            name = str(entry.get("languageName") or entry.get("title") or code).strip()
            lang_content_dir = str(entry.get("contentDir") or "").strip()
            if not lang_content_dir:
                candidate_dir = root / content_dir / code
                if candidate_dir.is_dir():
                    lang_content_dir = f"{content_dir}/{code}"
                else:
                    lang_content_dir = content_dir
            weight_raw = entry.get("weight", 0)
            try:
                weight = int(weight_raw)
            except TypeError, ValueError:
                weight = 0
            dir_raw = (
                str(entry.get("languagedirection") or entry.get("languageDirection") or "")
                .strip()
                .lower()
            )
            rtl = (
                dir_raw == "rtl"
                if dir_raw in {"rtl", "ltr"}
                else code.split("-", 1)[0] in _RTL_CODES
            )
            hreflang = str(entry.get("languageCode") or code).strip()
            languages.append(
                HugoLanguage(
                    code=code,
                    name=name,
                    content_dir=lang_content_dir,
                    weight=weight,
                    rtl=rtl,
                    hreflang=hreflang,
                )
            )

    if not languages:
        content_root = root / content_dir
        if (content_root / default_lang).is_dir():
            for child in sorted(content_root.iterdir()):
                if child.is_dir() and not child.name.startswith(".") and child.name != "OWNERS":
                    code = child.name.lower()
                    languages.append(
                        HugoLanguage(
                            code=code,
                            name=code,
                            content_dir=f"{content_dir}/{child.name}",
                            weight=0 if code == default_lang else 10,
                            rtl=code.split("-", 1)[0] in _RTL_CODES,
                            hreflang=code,
                        )
                    )
        if not languages:
            languages.append(
                HugoLanguage(
                    code=default_lang,
                    name="English" if default_lang == "en" else default_lang,
                    content_dir=content_dir,
                    weight=1,
                    rtl=default_lang.split("-", 1)[0] in _RTL_CODES,
                    hreflang=default_lang,
                )
            )

    for code in (default_lang, *(item.code for item in languages)):
        if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]*", code):
            raise ValueError(
                f"Invalid Hugo language code {code!r}. Use a single safe directory name."
            )

    languages.sort(key=lambda item: (item.code != default_lang, item.weight, item.code))

    distinct_dirs = {lang.content_dir for lang in languages}
    if len(languages) == 1:
        layout_style = "single"
    elif len(distinct_dirs) > 1:
        layout_style = "content_dir"
    else:
        layout_style = "filename_suffix"

    params = raw.get("params") if isinstance(raw.get("params"), dict) else {}
    i18n_strings = _load_i18n_strings(root)

    # Only interpret literal ignore rules and simple page cascades. Do not
    # execute arbitrary regular expressions from an imported repository.
    suffixes, prefixes, excluded, review = [], [], [], []
    ignore_files = raw.get("ignoreFiles")
    for rule in ignore_files if isinstance(ignore_files, list) else ():
        if not isinstance(rule, str):
            continue
        if re.fullmatch(r"(?:\\\.[\w-]+)+\$", rule):
            suffixes.append(rule[:-1].replace("\\.", "."))
        elif re.fullmatch(r"\^[\w/-]+/", rule):
            prefixes.append(rule[1:])
        elif re.fullmatch(r"[\w/-]+", rule):
            prefixes.append(rule)
        else:
            review.append(rule)
    cascade = raw.get("cascade")
    for entry in cascade if isinstance(cascade, list) else ():
        if not isinstance(entry, dict) or not _non_rendering(entry):
            continue
        target = entry.get("target", entry.get("_target", {}))
        if not isinstance(target, dict):
            continue
        path = str(target.get("path", ""))
        if (
            set(target) <= {"kind", "path"}
            and target.get("kind") == "page"
            and re.fullmatch(r"/[\w*/.-]+", path)
            and "**" not in path
        ):
            excluded.append(path.strip("/"))
        else:
            review.append(f"cascade {target}")

    return HugoSiteConfig(
        source_root=root,
        config_file=config_file or "(inferred)",
        title=title,
        base_url=base_url,
        default_language=default_lang,
        content_dir=content_dir,
        themes=tuple(dict.fromkeys(themes)),
        languages=tuple(languages),
        params=params,
        i18n_strings=i18n_strings,
        layout_style=layout_style,
        redirects=local_redirects(root),
        ignored_suffixes=tuple(suffixes),
        ignored_prefixes=tuple(prefixes),
        unrendered_pages=tuple(excluded),
        review_patterns=tuple(review),
    )


def parse_hugo_frontmatter(text: str) -> tuple[dict[str, Any], str, str | None]:
    """Parse YAML (---) or TOML (+++) front matter from a Hugo Markdown file."""
    clean = text.lstrip("\ufeff")
    if clean.startswith("---"):
        match = re.match(r"^---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", clean, re.DOTALL)
        if match:
            try:
                meta = yaml.safe_load(match.group(1)) or {}
                if not isinstance(meta, dict):
                    meta = {}
                return meta, clean[match.end() :], None
            except Exception as exc:
                return {}, clean[match.end() :], f"YAML front matter parse error: {exc}"
    elif clean.startswith("+++"):
        match = re.match(
            r"^\+\+\+[ \t]*\r?\n(.*?)\r?\n\+\+\+[ \t]*(?:\r?\n|\Z)",
            clean,
            re.DOTALL,
        )
        if match:
            try:
                meta = tomllib.loads(match.group(1))
                return meta, clean[match.end() :], None
            except Exception as exc:
                return {}, clean[match.end() :], f"TOML front matter parse error: {exc}"
    return {}, clean, None


def _parse_shortcode_args(raw_args: str) -> tuple[dict[str, str], list[str]]:
    named: dict[str, str] = {}
    consumed: list[tuple[int, int]] = []
    for match in _ATTR_RE.finditer(raw_args):
        key = match.group(1)
        val = next((g for g in match.groups()[1:] if g is not None), "")
        named[key] = val
        consumed.append(match.span())
    if consumed:
        pieces: list[str] = []
        pos = 0
        for start, end in consumed:
            pieces.append(raw_args[pos:start])
            pos = end
        pieces.append(raw_args[pos:])
        remainder = " ".join(pieces)
    else:
        remainder = raw_args
    positional: list[str] = []
    for match in _POS_ARG_RE.finditer(remainder):
        val = next((g for g in match.groups() if g is not None), "")
        if val:
            positional.append(val)
    return named, positional


def _resolve_hugo_ref(
    target: str,
    *,
    rel_dir: Path,
    lang: str,
    default_lang: str,
) -> str:
    target = target.strip()
    if not target:
        return "/"
    if target.startswith(("http://", "https://", "mailto:", "#")):
        return target
    path_part, sep, anchor = target.partition("#")
    path_part = path_part.strip()
    for ext in (".md", ".html", "/_index", "_index"):
        if path_part.endswith(ext):
            path_part = path_part[: -len(ext)]
    if path_part.startswith("/"):
        norm = "/" + "/".join(p for p in path_part.split("/") if p and p != ".") + "/"
    else:
        combined = (rel_dir / path_part).as_posix()
        parts: list[str] = []
        for part in combined.split("/"):
            if not part or part == ".":
                continue
            if part == "..":
                if parts:
                    parts.pop()
            else:
                parts.append(part)
        norm = "/" + "/".join(parts) + "/" if parts else "/"
    if lang != default_lang and not norm.startswith(f"/{lang}/"):
        norm = f"/{lang}{norm}"
    return f"{norm}#{anchor}" if sep and anchor else norm


def _content_dirs(site: HugoSiteConfig, lang: str) -> tuple[Path, ...]:
    """Hugo contentDir can already contain the locale, or be entirely custom."""
    roots = {item.code: site.source_root / item.content_dir for item in site.languages}
    return tuple(
        dict.fromkeys(roots[code] for code in (lang, site.default_language) if code in roots)
    )


def _source_file(
    site: HugoSiteConfig, roots: tuple[Path, ...], name: str, *, infer: bool = False
) -> Path | None:
    relative = Path(name.lstrip("/"))
    if not relative.name or ".." in relative.parts:
        return None
    for root in roots:
        candidate = root / relative
        if not candidate.is_file() and infer and not candidate.suffix:
            for ext in (".md", ".json", ".yaml", ".yml", ".txt"):
                if candidate.with_suffix(ext).is_file():
                    candidate = candidate.with_suffix(ext)
                    break
        if candidate.is_file() and candidate.resolve().is_relative_to(site.source_root):
            return candidate
    return None


def _included_page(site: HugoSiteConfig, lang: str, name: str) -> Path | None:
    slug = name.strip("/")
    if not slug:
        return None
    names = (
        (slug,) if slug.endswith(".md") else (slug + ".md", slug + "/index.md", slug + "/_index.md")
    )
    for root in _content_dirs(site, lang):
        for filename in names:
            path = _source_file(site, (root,), filename)
            if path and path.resolve().is_relative_to(root.resolve()):
                return path
    return None


def _code_block(code: str, language: str) -> str:
    # Samples may themselves document Markdown fences.
    width = max((len(run) for run in re.findall(r"`{3,}", code)), default=2) + 1
    fence = "`" * width
    return f"{fence}{language}\n{code.rstrip()}\n{fence}"


def _resolve_code_sample(
    file_arg: str,
    *,
    site: HugoSiteConfig,
    lang: str,
) -> str | None:
    roots = _content_dirs(site, lang)
    locations = tuple(root / "examples" for root in roots) + roots + (site.source_root / "static",)
    path = _source_file(site, locations, file_arg)
    if path is None:
        return None
    try:
        code = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    ext = path.suffix.lower()
    return "\n" + _code_block(code, _CODE_EXT_LANG.get(ext, ext.lstrip(".") or "text")) + "\n"


def _lookup_param(params: dict[str, Any], key: str, page_meta: dict[str, Any]) -> str | None:
    if key in page_meta and page_meta[key] is not None:
        return str(page_meta[key])
    cur: Any = params
    for part in key.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return str(cur) if cur is not None else None


def _non_rendering(meta: dict[str, Any]) -> bool:
    build = meta.get("build") or meta.get("_build")
    return bool(meta.get("headless")) or (
        isinstance(build, dict) and str(build.get("render", "")).lower() in {"never", "false"}
    )


def _api_reference(site: HugoSiteConfig, lang: str, args: dict[str, str]) -> str | None:
    """Resolve Docsy API links from real pages, including renamed API groups."""
    page = args.get("page", "")
    if not re.fullmatch(r"[\w-]+/[\w.-]+", page):
        return None
    languages = {item.code: item for item in site.languages}
    for destination in redirect_chain(f"/docs/reference/kubernetes-api/{page}/", site.redirects):
        url, _, default_anchor = destination.partition("#")
        for code in dict.fromkeys((lang, site.default_language)):
            if code not in languages:
                continue
            path = site.source_root / languages[code].content_dir / (url.strip("/") + ".md")
            if not path.is_file() or not path.resolve().is_relative_to(site.source_root):
                continue
            meta, _, error = parse_hugo_frontmatter(
                path.read_text(encoding="utf-8", errors="replace")
            )
            if error or meta.get("draft") or _non_rendering(meta):
                continue
            metadata = meta.get("api_metadata") or {}
            kind = metadata.get("kind") if isinstance(metadata, dict) else ""
            anchor = args.get("anchor") or default_anchor
            label = args.get("text") or anchor or kind or meta.get("title") or page
            prefix = "" if code == site.default_language else f"/{code}"
            fragment = f"#{anchor}" if anchor else ""
            return f"[{label}]({prefix}{url}{fragment})"
    return None


@dataclass(frozen=True, slots=True)
class _FeatureGate:
    title: str
    removed: bool
    stages: list[dict[str, Any]]
    path: Path
    body: str
    first_line: int


def _feature_gates(site: HugoSiteConfig, lang: str) -> list[_FeatureGate]:
    """Read the Kubernetes feature-gate bundle as data, never as separate articles."""
    for root in _content_dirs(site, lang):
        directory = root / "docs/reference/command-line-tools-reference/feature-gates"
        gates = []
        for path in sorted(directory.glob("*.md")):
            if path.stem in {"index", "_index"} or not path.resolve().is_relative_to(
                site.source_root
            ):
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            meta, body, error = parse_hugo_frontmatter(text)
            if error or meta.get("draft") or meta.get("content_type") != "feature_gate":
                continue
            title = str(meta.get("title", ""))
            stages = meta.get("stages")
            if not re.fullmatch(r"[\w.-]+", title) or not isinstance(stages, list) or not stages:
                continue
            if not all(
                isinstance(item, dict) and isinstance(item.get("stage"), str) for item in stages
            ):
                continue
            gates.append(
                _FeatureGate(
                    title,
                    bool(meta.get("removed")),
                    stages,
                    path,
                    body,
                    1 + text.count("\n", 0, len(text) - len(body)),
                )
            )
        if gates:
            return sorted(gates, key=lambda gate: gate.title)
    return []


def _gate_table(gates: list[_FeatureGate], removed: bool, labels: dict[str, str]) -> str:
    def row(*cells: str) -> str:
        return (
            "| " + " | ".join(cell.replace("|", r"\|").replace("\n", " ") for cell in cells) + " |"
        )

    versions = ("from", "to") if removed else ("since", "until")
    headers = ("feature", "default", "stage", *versions)
    lines = [
        row(*(labels.get(f"feature_gate_table_header_{key}", key.title()) for key in headers)),
        row(*(["---"] * len(headers))),
    ]
    for gate in gates:
        for item in gate.stages:
            stage = item["stage"]
            default = str(item.get("defaultValue", "—")).lower()
            lines.append(
                row(
                    f"[`{gate.title}`](#{gate.title})",
                    default,
                    labels.get(f"feature_gate_stage_{stage}", stage.title()),
                    str(item.get("fromVersion", "—")),
                    str(item.get("toVersion", "—")),
                )
            )
    return "\n\n" + "\n".join(lines) + "\n\n"


def _page_api_reference(
    site: HugoSiteConfig, lang: str, meta: dict[str, Any], kind: str
) -> str | None:
    records = meta.get("api_metadata")
    if not isinstance(records, list):
        return None
    for record in records:
        if not isinstance(record, dict) or record.get("kind") != kind:
            continue
        group, _, version = str(record.get("apiVersion", "")).partition("/")
        name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", kind).lower()
        page = f"{group.split('.')[0]}/{name}-{version}" if version else f"core/{name}-{group}"
        return _api_reference(
            site, lang, {"page": page, "text": str(record.get("override_link_text") or kind)}
        )
    return None


def _docsy_version_list(site: HugoSiteConfig, lang: str, source: Path, title: str) -> str | None:
    versions = site.params.get("versions")
    if not isinstance(versions, list):
        return None
    prefix = "" if lang == site.default_language else f"/{lang}"
    root = _content_dirs(site, lang)[0]
    slug = _canonical_slug_for(source.relative_to(root))
    links = []
    for item in versions:
        if not isinstance(item, dict) or item.get("version") == site.params.get("version"):
            continue
        host = str(item.get("url", "")).rstrip("/")
        version = str(item.get("version", ""))
        if re.fullmatch(r"https://[\w.-]+", host) and version:
            links.append(f"- [{title} ({version})]({host}{prefix}/{slug}/)")
    return "\n\n" + "\n".join(links) + "\n\n" if links else None


def _resource_link(label: str, destination: str) -> str:
    """Convert link-bearing shortcodes without activating executable URL schemes."""
    target = destination.strip()
    if re.fullmatch(r"[\w-]+(?:[/?#][^:]*)?", target):
        target = "/" + target
    if not re.fullmatch(r"(?:https?://[^/\s]+/?.*|/(?!/).*|#.+)", target):
        return ""
    if re.search(r"""[\s<>"'()\\]""", target):
        return ""
    text = " ".join(label.split()).replace("[", r"\[").replace("]", r"\]")
    return f"- [{text or target}]({target})"


def _reading_links(meta: dict[str, Any]) -> str:
    entries = meta.get("further_reading")
    if not isinstance(entries, list):
        return ""
    links = []
    for entry in entries:
        if (
            isinstance(entry, dict)
            and isinstance(entry.get("link"), str)
            and (link := _resource_link(str(entry.get("text") or ""), entry["link"]))
        ):
            links.append(link)
    return "\n".join(links)


def transform_hugo_shortcodes(
    body: str,
    *,
    site: HugoSiteConfig,
    lang: str,
    source_path: Path,
    rel_dir: Path,
    page_meta: dict[str, Any],
    stats: ShortcodeStats,
    first_line: int = 1,
    _parents: tuple[Path, ...] = (),
) -> str:
    """Convert Hugo shortcodes to native Patitas/Markdown or graceful fallbacks."""
    rel_label = str(source_path.relative_to(site.source_root))
    fence = "```"

    def include(name: str, language: str = "", *, page: bool = False) -> str | None:
        if page:
            path = _included_page(site, lang, name)
        else:
            local = (source_path.parent, source_path.parent / "includes")
            roots = local + tuple(root / "includes" for root in _content_dirs(site, lang))
            path = _source_file(site, roots, name, infer=True)
        if path is None or path == source_path or path in _parents or len(_parents) >= 12:
            return None
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
        if language or path.suffix.lower() not in {".md", ".markdown"}:
            return _code_block(text, language or path.suffix.lstrip("."))
        meta, inner, error = parse_hugo_frontmatter(text)
        if error or meta.get("draft"):
            return None
        return transform_hugo_shortcodes(
            inner,
            site=site,
            lang=lang,
            source_path=path,
            rel_dir=rel_dir,
            page_meta=meta,
            stats=stats,
            first_line=1 + text.count("\n", 0, len(text) - len(inner)),
            _parents=(*_parents, source_path),
        ).strip()

    # Reuse the same parsed bundle for all the tables and descriptions on a page.
    gate_data: list[_FeatureGate] | None = None

    def render_gates(name: str, args: dict[str, str]) -> str | None:
        nonlocal gate_data
        if _parents:
            return None
        if gate_data is None:
            gate_data = _feature_gates(site, lang)
        if not gate_data:
            return None
        removed = args.get("show-removed", "").lower() == "true"
        include_stages = set(args.get("include", "").replace("ga", "stable").split(","))
        selected = []
        for gate in gate_data:
            if name == "feature-gate-description":
                if gate.title == args.get("name"):
                    selected.append(gate)
                continue
            if removed != gate.removed:
                continue
            stages = {item["stage"] for item in gate.stages}
            # Graduated gates carry their complete history in the stable table only.
            if name == "feature-gate-table" and stages & {"stable", "deprecated"}:
                stages &= {"stable", "deprecated"}
            if removed or stages & include_stages:
                selected.append(gate)
        if not selected:
            return None
        if name == "feature-gate-table":
            labels = site.i18n_strings.get(site.default_language, {}) | site.i18n_strings.get(
                lang, {}
            )
            return _gate_table(selected, removed, labels)
        parts = []
        for gate in selected:
            if name == "feature-gate-list":
                parts.append(f'<a id="{gate.title}"></a>`{gate.title}`')
            parts.append(
                transform_hugo_shortcodes(
                    gate.body,
                    site=site,
                    lang=lang,
                    source_path=gate.path,
                    rel_dir=rel_dir,
                    page_meta={"title": gate.title},
                    stats=stats,
                    first_line=gate.first_line,
                    _parents=(source_path,),
                ).strip()
            )
        return "\n\n" + "\n\n".join(parts) + "\n\n"

    def _render_single(
        name: str, raw_args: str, line_no: int, *, inline_heading: bool = False
    ) -> str:
        low = name.lower()
        named, pos = _parse_shortcode_args(raw_args)

        if low in {"feature-gate-list", "feature-gate-table", "feature-gate-description"}:
            rendered = render_gates(low, named)
            if rendered is not None:
                stats.record_converted(low)
                return rendered

        if low in {"legacy-repos-deprecation", "dockershim-removal"}:
            key = (
                "legacy_repos_message"
                if low == "legacy-repos-deprecation"
                else "dockershim_message"
            )
            message = site.i18n_strings.get(lang, {}).get(key) or site.i18n_strings.get(
                site.default_language, {}
            ).get(key)
            if message:
                message = re.sub(r'<a href="(/[^"]+)">([^<]+)</a>', r"[\2](\1)", message)
                stats.record_converted(low)
                return f"\n:::{{note}}\n{message.strip()}\n:::\n"

        if low in {"latest-semver", "latest-release-notes"}:
            version = str(site.params.get("latest", "")).removeprefix("v")
            if re.fullmatch(r"\d+\.\d+(?:\.\d+)?", version):
                stats.record_converted(low)
                if low == "latest-semver":
                    return version
                return f"https://git.k8s.io/kubernetes/CHANGELOG/CHANGELOG-{version}.md"

        if low == "page-api-reference":
            link = _page_api_reference(site, lang, page_meta, named.get("kind", ""))
            if link:
                stats.record_converted(low)
                return link

        if low == "doc-versions-list":
            versions = _docsy_version_list(
                site,
                lang,
                source_path,
                str(page_meta.get("title") or (pos[0] if pos else site.title)),
            )
            if versions:
                stats.record_converted(low)
                return versions

        if low == "tutorials/carousel-item" and named.get("image"):
            stats.record_substitution(low)
            image = named["image"]
            label = named.get("alt") or Path(image).stem.replace("_", " ")
            return f"\n\n![{label}]({image})\n\n"

        if low == "cncf-landscape" and re.fullmatch(r"[\w-]+", named.get("category", "")):
            stats.record_substitution(low)
            category = named["category"]
            return (
                f"\n[CNCF Landscape](https://landscape.cncf.io/embed/embed.html?key={category})\n"
            )

        if low == "cve-feed":
            feed = site.params.get("cveFeedBucket", "")
            if isinstance(feed, str) and re.fullmatch(r"https://[\w./-]+", feed):
                stats.record_substitution(low)
                return f"\n[Official CVE feed (JSON)]({feed})\n"

        if low == "toc":
            # The page outline is generated by the reader from the final headings.
            stats.record_converted(low)
            return ""

        if (
            low == "kat-button"
            and (site.source_root / "layouts/shortcodes/kat-button.html").is_file()
        ):
            # Kubernetes retired its interactive terminal. Disclose the missing
            # runtime rather than importing a button with no action.
            stats.record_substitution(low)
            return "\n:::{note}\nUse a local terminal for the commands in this tutorial.\n:::\n"

        if low == "api-reference":
            link = _api_reference(site, lang, named)
            if link:
                stats.record_converted(low)
                return link

        if low in {"link", "tutorials/module"}:
            target = named.get("url") or named.get("path") or ""
            label = named.get("text") or named.get("title") or named.get("alt") or ""
            if label and target.startswith(("/", "https://", "http://", "#")):
                stats.record_converted(low)
                link = f"[{label}]({target})"
                return f"\n- {link}\n" if low == "tutorials/module" else link

        if low in {"ref", "relref"}:
            target = named.get("path") or (pos[0] if pos else "")
            stats.record_converted(low)
            return _resolve_hugo_ref(
                target, rel_dir=rel_dir, lang=lang, default_lang=site.default_language
            )

        if low == "heading":
            key = (pos[0] if pos else named.get("id", "")).strip()
            title = next(
                (
                    value
                    for code in (lang, site.default_language)
                    for token in (f"{key}_heading", f"main_{key}", key)
                    if (value := site.i18n_strings.get(code, {}).get(token))
                ),
                _DEFAULT_HEADINGS.get(key.lower())
                or key.replace("-", " ").replace("_", " ").title(),
            )
            stats.record_converted(low)
            return title if inline_heading else f"\n## {title}\n"

        if low == "param":
            key = pos[0] if pos else named.get("name", "")
            val = _lookup_param(site.params, key, page_meta)
            stats.record_converted(low)
            return val if val is not None else f"`{key}`"

        if low in {"skew", "latest-version", "release-branch"}:
            key = pos[0] if pos else low
            low_key = key.lower()
            raw_ver = str(site.params.get("version") or site.params.get("fullversion") or "latest")
            bare_ver = raw_ver.lstrip("v")
            stats.record_converted(low)
            if "addminor" in low_key and len(pos) >= 2:
                try:
                    delta = int(pos[1])
                    parts = bare_ver.split(".")
                    if len(parts) >= 2 and parts[1].isdigit():
                        return f"{parts[0]}.{int(parts[1]) + delta}"
                except ValueError:
                    pass
            if "patch" in low_key:
                full = str(site.params.get("fullversion") or raw_ver).lstrip("v")
                return full
            if "prev" in low_key:
                parts = bare_ver.split(".")
                if len(parts) >= 2 and parts[1].isdigit():
                    return f"{parts[0]}.{int(parts[1]) - 1}"
                return f"{bare_ver} (previous)"
            if "next" in low_key:
                parts = bare_ver.split(".")
                if len(parts) >= 2 and parts[1].isdigit():
                    return f"{parts[0]}.{int(parts[1]) + 1}"
                return f"{bare_ver} (next)"
            if "branch" in low_key:
                return f"release-{bare_ver}"
            return bare_ver

        if low == "feature-state":
            ver = named.get("for_k8s_version") or named.get("k8s_version") or ""
            state = named.get("state") or ""
            gate = named.get("feature_gate_name") or ""
            parts = [
                p
                for p in (
                    f"Kubernetes {ver}".strip() if ver else "",
                    f"[{state}]" if state else "",
                    f"(gate: `{gate}`)" if gate else "",
                )
                if p
            ]
            summary = " ".join(parts) or "Feature state"
            stats.record_converted(low)
            return f"\n:::{{note}} Feature state\n{summary}\n:::\n"

        if low in {"glossary_tooltip", "glossary_definition"}:
            term = named.get("term_id") or (pos[0] if pos else "")
            if re.fullmatch(r"[\w.-]+", term):
                label = named.get("text") or term.replace("-", " ")
                prefix = "" if lang == site.default_language else f"/{lang}"
                relative = f"docs/reference/glossary/{term}"
                resource = _source_file(site, _content_dirs(site, lang), relative + ".md")
                if resource is not None:
                    info, definition, error = parse_hugo_frontmatter(
                        resource.read_text(encoding="utf-8", errors="replace")
                    )
                    if not error and not info.get("draft") and not _non_rendering(info):
                        stats.record_converted(low)
                        if (
                            low == "glossary_definition"
                            and resource not in _parents
                            and len(_parents) < 12
                        ):
                            if named.get("length") == "short":
                                definition = str(
                                    definition.strip().split("\n\n")[0]
                                    or info.get("short_description", "")
                                )
                            rendered = transform_hugo_shortcodes(
                                definition,
                                site=site,
                                lang=lang,
                                source_path=resource,
                                rel_dir=rel_dir,
                                page_meta=info,
                                stats=stats,
                                _parents=(*_parents, source_path),
                            ).strip()
                            prepend = named.get("prepend")
                            if prepend:
                                return prepend + " " + rendered[:1].lower() + rendered[1:]
                            return rendered
                        return f"[{label}]({prefix}/{relative}/)"
                # Keep the readable term even when the source bundle is absent.
                stats.record_substitution(low)
                return label

        if low in {"code_sample", "codenew", "code"}:
            file_arg = named.get("file") or (pos[0] if pos else "")
            rendered = _resolve_code_sample(file_arg, site=site, lang=lang) if file_arg else None
            if rendered is not None:
                stats.record_converted(low)
                return rendered
            stats.record_unsupported(low, f"{rel_label}:{line_no}")
            return f"\n:::{{note}} Code sample\nSource file: `{file_arg}`\n:::\n"

        if low in {"include", "include-markdown"}:
            file_arg = named.get("file") or (pos[0] if pos else "")
            included = include(file_arg, page=low == "include-markdown") if file_arg else None
            if included is not None:
                stats.record_converted(low)
                return f"\n{included}\n"
            stats.record_unsupported(low, f"{rel_label}:{line_no}")
            return f"<!-- hugo-include: {file_arg} -->"

        if (
            low == "partial"
            and Path(named.get("name", "")).stem == "whats-next"
            and (links := _reading_links(page_meta))
        ):
            stats.record_substitution(low)
            return f"\n\n{links}\n\n"

        if low == "image-card":
            title = named.get("title") or named.get("alt") or named.get("tooltip") or ""
            if card := _resource_link(title, named.get("href", "")):
                stats.record_substitution(low)
                return f"\n{card}\n"

        if low == "region-param" and re.fullmatch(r"[A-Za-z_]\w*", named.get("key", "")):
            # A static site has no selected region. Preserve a visible
            # variable in examples instead of choosing an arbitrary endpoint.
            stats.record_substitution(low)
            return "${" + named["key"].upper() + "}"

        if low == "x":
            template = site.source_root / "layouts/shortcodes" / f"{name}.html"
            if (
                template.is_file()
                and template.resolve().is_relative_to(site.source_root)
                and "icon-check" in template.read_text(encoding="utf-8", errors="replace")
            ):
                stats.record_substitution(low)
                return "✓"

        if low in {"figure", "img"}:
            src = named.get("src") or named.get("link") or (pos[0] if pos else "")
            alt = named.get("alt") or named.get("caption") or named.get("title") or ""
            stats.record_converted(low)
            if src.partition("?")[0].partition("#")[0].lower().endswith((".mp4", ".webm")):
                label = html.escape(alt.strip() or "Video")
                return (
                    f'<video controls playsinline preload="none" aria-label="{label}" '
                    f'src="{html.escape(src)}">{label}</video>'
                )
            return f"![{alt}]({src})"

        if low == "version-check":
            stats.record_converted(low)
            return "\n:::{note}\nCheck your cluster version before following this guide.\n:::\n"

        if low == "thirdparty-content":
            stats.record_converted(low)
            return (
                "\n:::{note} Third-party content\n"
                "This section references third-party projects not maintained by the core project.\n:::\n"
            )

        if low == "tab":
            tab_name = named.get("name") or (pos[0] if pos else "Tab")
            inc = named.get("include") or ""
            codelang = named.get("codelang") or ""
            included = include(inc, codelang) if inc else None
            if included is not None:
                stats.record_converted(low)
                return f"\n::::{{tab-item}} {tab_name}\n{included}\n::::\n"
            stats.record_unsupported(low, f"{rel_label}:{line_no}")
            return f"\n::::{{tab-item}} {tab_name}\n<!-- hugo-tab-include: {inc} -->\n::::\n"

        if low == "comment":
            stats.record_converted(low)
            return ""

        stats.record_unsupported(low, f"{rel_label}:{line_no}")
        return f"<!-- unsupported-hugo-shortcode: {low} -->"

    def _render_paired(name: str, raw_args: str, inner: str, line_no: int) -> str:
        low = name.lower()
        named, pos = _parse_shortcode_args(raw_args)
        inner_clean = inner.strip()

        if low == "comment":
            stats.record_converted(low)
            return ""

        if low == "ui":
            stats.record_converted(low)
            return f"**{inner_clean}**" if inner_clean else ""

        if low == "code-block":
            language = named.get("lang", "")
            if not re.fullmatch(r"[\w.+-]*", language):
                language = ""
            stats.record_converted(low)
            return "\n\n" + _code_block(inner.strip("\n"), language) + "\n\n"

        if low == "nextlink" and (link := _resource_link(inner_clean, named.get("href", ""))):
            stats.record_converted(low)
            return f"\n{link}\n"

        if low in {"whatsnext", "card-grid", "programming-lang-wrapper"}:
            stats.record_converted(low)
            description = named.get("desc", "")
            return f"\n\n{description}\n\n{inner_clean}\n\n"

        if low in {"programming-lang", "site-region"}:
            label = named.get("lang" if low == "programming-lang" else "region")
            if label:
                stats.record_substitution(low)
                return f"\n\n**{label}**\n\n{inner_clean}\n\n"

        if low == "collapse-content" and named.get("title"):
            level = named.get("level", "h3")
            depth = int(level[1]) if re.fullmatch("h[2-6]", level) else 3
            anchor = named.get("id", "")
            suffix = " {#" + anchor + "}" if re.fullmatch(r"[\w.-]+", anchor) else ""
            stats.record_substitution(low)
            return f"\n\n{'#' * depth} {named['title']}{suffix}\n\n{inner_clean}\n\n"

        if low == "callout" and inner_clean:
            stats.record_substitution(low)
            title = named.get("header", "")
            if title == "false":
                title = ""
            return f"\n:::{{note}} {title}\n{inner_clean}\n:::\n"

        if low in _ADMONITION_MAP:
            kind = _ADMONITION_MAP[low]
            title = named.get("title") or ""
            header = f":::{{{kind}}} {title}".rstrip()
            stats.record_converted(low)
            return f"\n{header}\n{inner_clean}\n:::\n"

        if low == "alert":
            color = (named.get("color") or "info").lower()
            kind = _ALERT_COLOR_MAP.get(color, "note")
            title = named.get("title") or ""
            header = f":::{{{kind}}} {title}".rstrip()
            stats.record_converted(low)
            return f"\n{header}\n{inner_clean}\n:::\n"

        if low == "example" and named.get("file"):
            # A paired download can occur mid-sentence. Retain its label and
            # use the source repository configured for the original site.
            params = {key.lower(): value for key, value in site.params.items()}
            raw = str(params.get("githubwebsiteraw") or "")
            branch = str(params.get("github_branch") or params.get("githubbranch") or "main")
            filename = named["file"]
            if re.fullmatch(r"raw\.githubusercontent\.com/[\w.-]+/[\w.-]+", raw) and re.fullmatch(
                r"[\w./-]+", branch + "/" + filename
            ):
                roots = tuple(root / "examples" for root in _content_dirs(site, lang))
                file = _source_file(site, roots, filename)
                if file is not None:
                    rel = file.relative_to(site.source_root)
                    stats.record_converted(low)
                    return f"[{inner_clean or filename}](https://{raw}/{branch}/{rel.as_posix()})"

        if low in {"tutorials/modules", "tutorials/carousel"}:
            stats.record_converted(low)
            return f"\n{inner_clean}\n"

        if low == "tabs":
            stats.record_converted(low)
            # Extract only valid ::::{tab-item} ... :::: blocks so inter-tab HTML comments
            # (e.g. translator reference comments in zh-cn/ja/ko) do not break Patitas tabs.
            tab_blocks = re.findall(r"::::\{tab-item\}.*?\n::::", inner_clean, re.DOTALL)
            if tab_blocks:
                joined = "\n\n".join(tab_blocks)
                return f"\n:::::{{tabs}}\n{joined}\n:::::\n"
            return f"\n{inner_clean}\n"

        if low == "tab":
            tab_name = named.get("name") or (pos[0] if pos else "Tab")
            codelang = named.get("codelang") or ""
            tab_content = inner_clean
            if codelang and tab_content and not tab_content.startswith(fence):
                tab_content = f"{fence}{codelang}\n{tab_content}\n{fence}"
            stats.record_converted(low)
            return f"\n::::{{tab-item}} {tab_name}\n{tab_content}\n::::\n"

        if low == "details":
            summary = named.get("summary") or named.get("title") or (pos[0] if pos else "Details")
            stats.record_converted(low)
            return f"\n:::{{dropdown}} {summary}\n{inner_clean}\n:::\n"

        if low == "highlight":
            code_lang = pos[0] if pos else named.get("lang", "")
            stats.record_converted(low)
            return f"\n{fence}{code_lang}\n{inner_clean}\n{fence}\n"

        if low == "mermaid":
            stats.record_converted(low)
            return f"\n{fence}mermaid\n{inner_clean}\n{fence}\n"

        if low == "table":
            caption = named.get("caption") or ""
            stats.record_converted(low)
            if caption:
                return f"\n**{caption}**\n\n{inner_clean}\n"
            return f"\n{inner_clean}\n"

        stats.record_unsupported(low, f"{rel_label}:{line_no}")
        if inner_clean:
            return f"\n<!-- unsupported-hugo-shortcode: {low} -->\n{inner_clean}\n"
        return f"<!-- unsupported-hugo-shortcode: {low} -->"

    if "{{" not in body:
        return body

    output_stack: list[list[str]] = [[]]
    open_tags: list[tuple[str, str, int]] = []
    last_pos = 0

    line_no = first_line
    # An escaped Hugo example can span many real-looking child tags. Do
    # not execute the inner tags, even if the surrounding fence contains tabs.
    comments = iter(
        re.finditer(r"<!--(?:(?!<!--).)*?-->|\{\{[<%]/\*.*?\*/[>%]\}\}", body, re.DOTALL)
    )
    comment = next(comments, None)
    for tok in _SHORTCODE_TOKEN_RE.finditer(body):
        start, end = tok.span()
        while comment and comment.end() <= start:
            comment = next(comments, None)
        if comment and comment.start() <= start:
            continue
        line_no += body.count("\n", last_pos, start)
        tag_line = line_no
        line_no += body.count("\n", start, end)
        output_stack[-1].append(body[last_pos:start])
        last_pos = end

        is_close = tok.group(2) == "/"
        name = tok.group(3)
        raw_args = tok.group(4) or ""
        is_self_close = tok.group(5) == "/"

        if is_close:
            match_idx = -1
            for idx in range(len(open_tags) - 1, -1, -1):
                if open_tags[idx][0].lower() == name.lower():
                    match_idx = idx
                    break
            if match_idx >= 0:
                while len(open_tags) - 1 > match_idx:
                    u_name, u_args, u_line = open_tags.pop()
                    u_inner = "".join(output_stack.pop())
                    output_stack[-1].append(_render_single(u_name, u_args, u_line))
                    output_stack[-1].append(u_inner)
                o_name, o_args, o_line = open_tags.pop()
                inner_text = "".join(output_stack.pop())
                output_stack[-1].append(_render_paired(o_name, o_args, inner_text, o_line))
        elif name.lower() == "heading":
            prefix = body[body.rfind("\n", 0, start) + 1 : start]
            output_stack[-1].append(
                _render_single(
                    name,
                    raw_args,
                    tag_line,
                    inline_heading=bool(re.fullmatch(r" {0,3}#{1,6}[ \t]+", prefix)),
                )
            )
        elif is_self_close:
            output_stack[-1].append(_render_single(name, raw_args, tag_line))
        else:
            open_tags.append((name, raw_args, tag_line))
            output_stack.append([])

    output_stack[-1].append(body[last_pos:])

    while open_tags:
        u_name, u_args, u_line = open_tags.pop()
        u_inner = "".join(output_stack.pop())
        output_stack[-1].append(_render_single(u_name, u_args, u_line))
        output_stack[-1].append(u_inner)

    rendered = "".join(output_stack[0])
    # Preserve code styling on the label rather than printing a Markdown URL.
    if "glossary_tooltip" in body:
        rendered = re.sub(
            r"`\[([^\]\n`]+)\]\((/[^)\s]*/glossary/[^)\s]+)\)`", r"[`\1`](\2)", rendered
        )
    return rendered


# Remove translation notes after shortcode conversion so reported line numbers
# still refer to the original source. A blank line inside a note can otherwise
# end the Markdown HTML block and expose the remaining prose in the reader.
_PUBLIC_MARKDOWN = re.compile(
    r"^[ \t]*(?P<fence>`{3,}|~{3,})[^\n]*\n[\s\S]*?^[ \t]*(?P=fence)[ \t]*$"
    r"|^(?P<cell> {0,3}(?:\|[ \t]*)?)`(?P<command>[a-z][\w-]*)`(?=[ \t]*\|[ \t]*(?:<code>|`)[\w.-]+[ \t]+(?P=command)(?:[ \t`]|</code>))"
    r"|`+[^`\n]+`+|(?P<comment><!--(?!\s*(?:unsupported-hugo-shortcode|hugo-include|hugo-tab-include):)[\s\S]*?-->)"
    r"|^(?P<indent>[ \t]*)(?P<label>[-*] \[[^\]\n]+\]\()/[^\s)]*(?=(?P=label)/[^\s)]+\))"
    r"|(?P<wide>\]\(\uff03)(?=[\w-]+\))"
    r"|(?P<wide_end>\]\(/(?!/)[\w./-]+#[\w.-]+)\uff09(?=[\uff0c。\uff01\uff1f\s]|$)",
    re.MULTILINE,
)


# CommonMark ends a raw HTML table at the first blank line. Translation
# comments removed between indented rows can turn the remainder into code.
_IMPORT_BLOCK = re.compile(
    r"^[ \t]*(?P<fence>`{3,}|~{3,})[^\n]*\n[\s\S]*?^[ \t]*(?P=fence)[ \t]*$"
    r"|^ {0,3}<(?P<literal>pre|code|textarea)\b[^>]*>[\s\S]*?</(?P=literal)>"
    r"|^(?P<table> {0,3}<table\b[^>]*>[\s\S]*?</table>)"
    r"|^ {0,3}<div(?:\s+style=\"text-align: center;\")?>\s*"
    r"(?P<image>!\[[^\]\n]*\]\([^\s)]+\))\s*</div>[ \t]*$",
    re.MULTILINE | re.IGNORECASE,
)

_TABLE_CONTENT = re.compile(
    r"<(?P<literal>code|pre|a|textarea|script|style)\b[^>]*>[\s\S]*?</(?P=literal)>"
    r"|<tt>(?P<snippet>(?:[^<\n]|<(?!/?(?:tt|td|th)\b))+)<tt>"
    r"|<[^<>\n]+>"
    r"|(?P<gap>\n(?:[ \t]*\n)+)(?=(?: {4}|\t|:::\{note\} Feature state))"
    r"|^:::\{note\} Feature state\n(?P<state>[^\n]+)\n:::$"
    r"|(?<![!\\])\[(?P<label>[^\[\]<>\n]+)\]\((?P<url>/(?!/)[\w./-]+(?:#[\w.-]+)?)\)",
    re.IGNORECASE | re.MULTILINE,
)


def _import_block(match: re.Match[str]) -> str:
    if match["image"]:
        # A standalone Markdown image inside a raw div is displayed as text.
        return match["image"]
    if not match["table"]:
        return match[0]

    def cell(part: re.Match[str]) -> str:
        # A repeated opening tag in place of </tt> leaves placeholders
        # like <object> exposed to the HTML sanitizer, swallowing later rows.
        if snippet := part["snippet"]:
            literal = snippet.replace("<", "&lt;").replace(">", "&gt;")
            return f"<tt>{literal}</tt>"
        if part["gap"]:
            return "\n"
        if state := part["state"]:
            return f"<strong>Feature state</strong> {html.escape(state)}"
        if url := part["url"]:
            return f'<a href="{url}">{html.escape(part["label"])}</a>'
        return part[0]

    table = _TABLE_CONTENT.sub(cell, match[0])
    # Backticks are literal in a raw table. A stray one in generated API
    # prose can otherwise hide the following link from the Markdown scanner.
    if table != match[0] and "`" in table and "<a href=" in table:
        table = table.replace("`", "&#96;")
    return table


def _published_markdown(body: str, meta: dict[str, Any]) -> str:
    # Docsy templates can supply named targets that aren't Markdown headings.
    # Keep explicit page anchors authoritative and never use untrusted HTML.
    api = meta.get("api_metadata")
    kind = api.get("kind") if isinstance(api, dict) else None
    has_commands = "`" in body and "|" in body
    if not isinstance(kind, str) or not re.fullmatch(r"[A-Za-z][\w.-]*", kind):
        kind = None
    # Some translation merges leave a truncated list link followed by a
    # complete copy. Only discard the prefix when marker and label repeat.
    has_blocks = bool(re.search(r"^ {0,3}<(?:table|div)\b", body, re.MULTILINE | re.IGNORECASE))
    if (
        not has_blocks
        and "\uff09" not in body
        and not kind
        and not has_commands
        and "<!--" not in body
        and "\uff03" not in body
        and "* [" not in body
        and "- [" not in body
    ):
        return body

    aliases = (
        set(re.findall(r"""(?:\{#|\b(?:name|id)=["'])([\w.-]+)""", body))
        if kind or has_commands
        else set()
    )

    def clean(match: re.Match[str]) -> str:
        # Only a command cell repeated in the adjacent usage example is a
        # reliable operation name. Anchor the first such row, inside its cell.
        command = match["command"]
        if command and command not in aliases:
            aliases.add(command)
            return f'{match["cell"]}<a name="{command}"></a>`{command}`'
        if match["comment"]:
            return ""
        if match["label"]:
            return match["indent"]
        if match["wide"]:
            return "](#"
        if match["wide_end"]:
            return match["wide_end"] + ")"
        return match[0]

    result = _PUBLIC_MARKDOWN.sub(clean, body)
    if has_blocks:
        result = _IMPORT_BLOCK.sub(_import_block, result)
    if kind and kind not in aliases:
        result = f'<a name="{kind}"></a>\n\n{result}'
    return result


def _extract_weight(meta: dict[str, Any]) -> int:
    raw = meta.get("weight")
    if raw is None and isinstance(meta.get("menu"), dict):
        for entry in meta["menu"].values():
            if isinstance(entry, dict) and entry.get("weight") is not None:
                raw = entry["weight"]
                break
    if raw is None or isinstance(raw, bool):
        return 100
    try:
        return int(float(raw))
    except TypeError, ValueError:
        return 100


def _normalize_frontmatter(
    meta: dict[str, Any],
    *,
    lang: str,
    rel_path: Path,
    canonical_slug: str,
) -> tuple[dict[str, Any], list[str]]:
    title = str(meta.get("title") or meta.get("linkTitle") or "").strip()
    if not title:
        stem = rel_path.parent.name if rel_path.name == "_index.md" else rel_path.stem
        title = stem.replace("-", " ").replace("_", " ").title() or "Documentation"

    out: dict[str, Any] = {
        "title": title,
        "lang": lang,
        "weight": _extract_weight(meta),
        "translation_key": str(
            meta.get("translationKey") or meta.get("translation_key") or canonical_slug or "index"
        ),
    }
    link_title = str(meta.get("linkTitle") or "").strip()
    if meta.get("main_menu") is False:
        out["main_menu"] = False
    if link_title and link_title != title:
        out["nav_title"] = link_title
    desc = str(meta.get("description") or meta.get("summary") or "").strip()
    if desc:
        out["description"] = desc
    if rel_path.name == "_index.md":
        out["section_root"] = True
    if bool(meta.get("draft")):
        out["visibility"] = "draft"

    tags: list[str] = []
    for key in ("tags", "categories", "keywords"):
        val = meta.get(key)
        if isinstance(val, list):
            tags.extend(str(item).strip() for item in val if str(item).strip())
        elif isinstance(val, str) and val.strip():
            tags.append(val.strip())
    if tags:
        out["tags"] = list(dict.fromkeys(tags))

    aliases: list[str] = []
    raw_aliases = meta.get("aliases")
    if isinstance(raw_aliases, list):
        aliases = [str(item).strip() for item in raw_aliases if str(item).strip()]
    elif isinstance(raw_aliases, str) and raw_aliases.strip():
        aliases = [raw_aliases.strip()]
    if aliases:
        out["aliases"] = aliases
    return out, aliases


def _canonical_slug_for(rel_path: Path) -> str:
    parts = list(rel_path.parts)
    if parts and parts[-1] in {"_index.md", "index.md"}:
        parts = parts[:-1]
    elif parts:
        parts[-1] = Path(parts[-1]).stem
    return "/".join(parts)


def _excluded_page(site: HugoSiteConfig, file: Path, relative: Path, meta: dict[str, Any]) -> bool:
    if file.name.endswith(site.ignored_suffixes) or any(
        path.as_posix().startswith(site.ignored_prefixes)
        for path in (relative, file.relative_to(site.source_root))
    ):
        return True
    if _non_rendering(meta):
        return True
    build = meta.get("build") or meta.get("_build")
    if relative.name == "_index.md" or (isinstance(build, dict) and "render" in build):
        return False
    slug = _canonical_slug_for(relative)
    return any(Path(slug).full_match(pattern) for pattern in site.unrendered_pages)


def _outside_section(site: HugoSiteConfig, section: str | None, url: str) -> bool:
    """Verify a conventional Hugo content path omitted by a section-only import."""
    if not section or site.layout_style == "filename_suffix":
        return False
    languages = {item.code: item for item in site.languages}
    relative = url.strip("/")
    first, _, rest = relative.partition("/")
    code = site.default_language
    if first in languages:
        code, relative = first, rest
    if not relative or code not in languages or Path(relative).is_relative_to(section):
        return False
    root = site.source_root / languages[code].content_dir
    for suffix in (".md", "/index.md", "/_index.md"):
        file = root / (relative + suffix)
        if not file.is_file() or not file.resolve().is_relative_to(site.source_root):
            continue
        try:
            meta, _, error = parse_hugo_frontmatter(
                file.read_text(encoding="utf-8", errors="replace")
            )
        except OSError:
            return False
        return not (
            error
            or meta.get("draft")
            or meta.get("url")
            or meta.get("slug")
            or _excluded_page(site, file, file.relative_to(root), meta)
        )
    return False


def _iter_locale_markdown_files(
    site: HugoSiteConfig,
    lang: HugoLanguage,
    *,
    section: str | None,
) -> list[tuple[Path, Path]]:
    base = site.source_root / lang.content_dir
    scan_root = base / section if section else base
    if (
        not scan_root.is_dir()
        or not base.resolve().is_relative_to(site.source_root)
        or not scan_root.resolve().is_relative_to(base.resolve())
    ):
        return []

    known_other_langs = {item.code for item in site.languages if item.code != lang.code}
    results: list[tuple[Path, Path]] = []
    content_root = base.resolve()
    for path in sorted(scan_root.rglob("*.md")):
        if not path.is_file() or not path.resolve().is_relative_to(content_root):
            continue
        rel = path.relative_to(base)
        if site.layout_style == "filename_suffix":
            stem = path.stem
            if "." in stem:
                base_stem, suffix = stem.rsplit(".", 1)
                suffix_low = suffix.lower()
                if suffix_low == lang.code:
                    rel = rel.with_name(f"{base_stem}.md")
                elif suffix_low in known_other_langs or lang.code != site.default_language:
                    continue
            elif lang.code != site.default_language:
                continue
        results.append((path, rel))
    return results


def _write_furatena_scaffold(
    output_dir: Path,
    site: HugoSiteConfig,
    selected_languages: tuple[HugoLanguage, ...],
    aliases: list[tuple[str, str]],
    *,
    fallback_to_default: bool,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "content").mkdir(parents=True, exist_ok=True)
    (output_dir / "data").mkdir(parents=True, exist_ok=True)

    catalogs = json.loads(Path(__file__).with_name("hugo_locales.json").read_bytes())
    for language in selected_languages:
        if language.code not in catalogs:
            continue
        translation = output_dir / "locales" / f"{language.code}.json"
        if translation.exists() or translation.is_symlink():
            continue
        translation.parent.mkdir(exist_ok=True)
        labels = catalogs[language.code]
        translation.write_text(
            json.dumps(labels, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    docs_yaml_data: dict[str, Any] = {
        "shell": "shell.html",
        "site": {
            "name": site.title,
            "description": site.title,
        },
        "views": {
            "doc": "views/doc.html",
            "doc_list": "views/doc_list.html",
            "page": "views/page.html",
            "home": "views/home.html",
            "default": "views/doc.html",
        },
        "theme": {
            "use": "vanilla",
            "id": "furatena",
        },
        "mounts": [
            {
                "id": "docs",
                "label": site.title,
                "content_root": "content",
                "default": True,
            }
        ],
        "rewrites": "data/url_rewrites.yaml",
        "i18n": {
            "default_language": site.default_language,
            "fallback_to_default": fallback_to_default,
            "strategy": "subdir",
            "locale_content_dir": "_locale",
            "languages": [
                {
                    "code": lang.code,
                    "name": lang.name,
                    "hreflang": lang.hreflang or lang.code,
                    "rtl": lang.rtl,
                    "weight": lang.weight,
                }
                for lang in selected_languages
            ],
        },
    }
    (output_dir / "docs.yaml").write_text(
        yaml.safe_dump(docs_yaml_data, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )

    rewrite_rules = [
        {"from": src, "to": dst}
        for src, dst in aliases
        if src.startswith("/") and dst.startswith("/") and src != dst
    ]
    (output_dir / "data" / "url_rewrites.yaml").write_text(
        yaml.safe_dump({"rewrites": rewrite_rules}, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    if aliases:
        (output_dir / "data" / "redirects.json").write_text(
            json.dumps([{"from": src, "to": dst} for src, dst in aliases], indent=2) + "\n",
            encoding="utf-8",
        )


def import_hugo_site(
    source_root: Path,
    output_dir: Path,
    *,
    locales: tuple[str, ...] | None = None,
    section: str | None = None,
    fallback_to_default: bool = True,
    include_drafts: bool = False,
    dry_run: bool = False,
    hugo_public: Path | None = None,
    hugo_sitemaps: tuple[Path, ...] = (),
    hugo_link_map: Path | None = None,
) -> HugoImportResult:
    """Import a Hugo site (including multi-locale trees) into a Furatena project."""
    t0 = time.perf_counter()
    site = parse_hugo_site_config(source_root)
    out_root = output_dir.resolve()

    if locales:
        wanted = {code.strip().lower() for code in locales if code.strip()}
        wanted.add(site.default_language)
        selected = tuple(lang for lang in site.languages if lang.code in wanted)
    else:
        selected = site.languages
    if not selected:
        selected = (site.languages[0],)

    stats = ShortcodeStats()
    links = ImportLinks()
    link_map = load_link_map(hugo_link_map)
    sitemap = load_source_sitemaps(hugo_sitemaps, site.base_url)
    images = ArticleImages(site.source_root, None if dry_run else out_root)
    if hugo_public is not None:
        hugo_public = hugo_public.resolve()
        if not hugo_public.is_dir() or hugo_public == out_root:
            raise ValueError(
                "Choose a separate existing directory containing Hugo's public output."
            )
    aliases: list[tuple[str, str]] = []
    warnings = [f"Review unsupported Hugo exclusion: {rule}" for rule in site.review_patterns]
    slugs_by_locale: dict[str, set[str]] = {}
    raw_counts: dict[str, dict[str, int]] = {}

    ordered = sorted(
        selected,
        key=lambda item: (item.code != site.default_language, item.weight, item.code),
    )

    if not dry_run:
        _write_furatena_scaffold(
            out_root,
            site,
            tuple(ordered),
            [],
            fallback_to_default=fallback_to_default,
        )

    # Preserve authored guides at a distinct path if they occupy a service
    # route. Rewrite their incoming links without shadowing a live endpoint.
    service_links: dict[str, str] = {}
    native_search = False
    default_rel_by_lower: dict[str, Path] = {}
    for lang in ordered:
        files = _iter_locale_markdown_files(site, lang, section=section)
        source_slugs = {_canonical_slug_for(rel) for _, rel in files}
        landing: dict[str, Any] = {}
        imported = 0
        skipped_drafts = 0
        skipped_headless = 0
        parse_errors = 0
        locale_slugs: set[str] = set()

        for src_path, rel_path in files:
            if lang.code == site.default_language:
                default_rel_by_lower[rel_path.as_posix().lower()] = rel_path
            else:
                rel_path = default_rel_by_lower.get(rel_path.as_posix().lower(), rel_path)
            try:
                raw_text = src_path.read_text(encoding="utf-8", errors="replace")
            except Exception as exc:
                parse_errors += 1
                warnings.append(f"{src_path}: read failed: {exc}")
                continue

            meta, body, fm_err = parse_hugo_frontmatter(raw_text)
            if fm_err:
                parse_errors += 1
                warnings.append(f"{src_path.relative_to(site.source_root)}: {fm_err}")

            if bool(meta.get("draft")) and not include_drafts:
                skipped_drafts += 1
                continue

            if _excluded_page(site, src_path, rel_path, meta):
                skipped_headless += 1
                continue

            dest_rel = rel_path
            if dest_rel.name == "index.md":
                dest_rel = dest_rel.with_name("_index.md")

            canonical_slug = _canonical_slug_for(dest_rel)
            if canonical_slug in {"search", "search/suggest", "portal", "healthz", "readyz"}:
                source_url = f"/{canonical_slug}/"
                if lang.code != site.default_language:
                    source_url = f"/{lang.code}{source_url}"
                if (
                    canonical_slug == "search"
                    and not re.sub(r"</?div(?:\s[^>]*)?>", "", body).strip()
                ):
                    # Empty client-side search containers have no content to import.
                    native_search = True
                    if source_url != "/search/":
                        service_links[source_url] = "/search/"
                    skipped_headless += 1
                    warnings.append(f"{source_url} uses built-in search instead of an empty shell")
                    continue
                guide = canonical_slug + "-guide"
                number = 1
                while guide in source_slugs:
                    number += 1
                    guide = f"{canonical_slug}-guide-{number}"
                dest_rel = Path(guide + ".md")
                canonical_slug = guide
                prefix = "" if lang.code == site.default_language else f"/{lang.code}"
                service_links[source_url] = f"{prefix}/{guide}/"
                warnings.append(f"Reserved route {source_url} moved to {service_links[source_url]}")
            locale_slugs.add(canonical_slug)

            norm_meta, page_aliases = _normalize_frontmatter(
                meta,
                lang=lang.code,
                rel_path=dest_rel,
                canonical_slug=canonical_slug,
            )
            dest_url = f"/{canonical_slug}/" if canonical_slug else "/"
            if lang.code != site.default_language:
                dest_url = f"/{lang.code}{dest_url}"
            for alias in page_aliases:
                alias_norm = alias if alias.startswith("/") else f"/{alias}"
                aliases.append((alias_norm, dest_url))

            transformed = transform_hugo_shortcodes(
                body,
                site=site,
                lang=lang.code,
                source_path=src_path,
                rel_dir=dest_rel.parent,
                page_meta=meta,
                stats=stats,
                first_line=1 + raw_text.count("\n", 0, len(raw_text) - len(body)),
            )

            transformed = _published_markdown(transformed, meta)
            if canonical_slug == "docs/home" and not meta.get("draft"):
                landing = norm_meta
            if meta.get("short_description") and "glossary" in rel_path.parts:
                norm_meta.setdefault("description", str(meta["short_description"]).strip())
                full = str(meta.get("full_link", ""))
                if re.fullmatch(r"/(?!/)[\w./#-]+", full):
                    transformed += f"\n\n[{norm_meta['title']} →]({full})\n"
            if not meta.get("draft"):
                transformed = images.rewrite(
                    transformed, src_path, _content_dirs(site, lang.code), lang.code
                )
            dest_root = out_root / "content"
            if lang.code != site.default_language:
                dest_root = dest_root / "_locale" / lang.code
            dest_path = dest_root / dest_rel
            links.collect(
                transformed,
                src_path.relative_to(site.source_root).as_posix(),
                dest_path,
                lang.code,
                dest_url,
            )
            if not dry_run:
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                fm_yaml = yaml.safe_dump(norm_meta, sort_keys=False, allow_unicode=True).strip()
                dest_path.write_text(
                    f"---\n{fm_yaml}\n---\n\n{transformed.lstrip()}", encoding="utf-8"
                )

            imported += 1

        if (lang.code == site.default_language or locale_slugs) and "" not in locale_slugs:
            directory = out_root / "content"
            if lang.code != site.default_language:
                directory = directory / "_locale" / lang.code
            root_index = directory / "_index.md"
            if not dry_run and not root_index.is_file():
                directory.mkdir(exist_ok=True, parents=True)
                home = {
                    "title": landing.get("title") or site.title,
                    "description": landing.get("description")
                    or (f"Documentation for {site.title}." if lang.code == "en" else ""),
                    "lang": lang.code,
                    "section_root": True,
                    "translation_key": "index",
                    "layout": "home",
                    "home_layout": "library",
                }
                root_index.write_text(
                    "---\n" + yaml.safe_dump(home, sort_keys=False, allow_unicode=True) + "---\n",
                    encoding="utf-8",
                )
            locale_slugs.add("")
            imported += 1

        slugs_by_locale[lang.code] = locale_slugs
        raw_counts[lang.code] = {
            "source_files": len(files),
            "imported_pages": imported,
            "skipped_drafts": skipped_drafts,
            "skipped_headless": skipped_headless,
            "parse_errors": parse_errors,
        }

    if not dry_run and aliases:
        _write_furatena_scaffold(
            out_root,
            site,
            tuple(ordered),
            aliases,
            fallback_to_default=fallback_to_default,
        )

    default_slugs = slugs_by_locale.get(site.default_language, set())
    default_total = max(len(default_slugs), 1)
    locale_metrics: list[LocaleImportMetrics] = []
    for lang in ordered:
        counts = raw_counts[lang.code]
        lang_slugs = slugs_by_locale.get(lang.code, set())
        if lang.code == site.default_language:
            missing = 0
            coverage = 100.0
        else:
            missing = len(default_slugs - lang_slugs)
            translated = len(default_slugs & lang_slugs)
            coverage = round(100.0 * translated / default_total, 1)
        locale_metrics.append(
            LocaleImportMetrics(
                code=lang.code,
                name=lang.name,
                direction=lang.direction,
                source_files=counts["source_files"],
                imported_pages=counts["imported_pages"],
                skipped_drafts=counts["skipped_drafts"],
                skipped_headless=counts["skipped_headless"],
                parse_errors=counts["parse_errors"],
                missing_translations=missing,
                coverage_pct=coverage,
            )
        )

    published = {"/"}
    if native_search and "/search/" not in service_links:
        published.add("/search/")
    for code, slugs in slugs_by_locale.items():
        prefix = "" if code == site.default_language else f"/{code}"
        paths = slugs | default_slugs if fallback_to_default else slugs
        published.update(f"{prefix}/{slug}".rstrip("/") + "/" for slug in paths)
    link_audit = links.resolve(
        root=site.source_root,
        origin=site.base_url,
        published=published,
        hugo_public=hugo_public,
        locales=tuple(code for code in slugs_by_locale if code != site.default_language),
        outside_section=lambda url: _outside_section(site, section, url),
        aliases=aliases,
        redirects={**site.redirects, **service_links},
        write=not dry_run,
        link_map=link_map,
        sitemap=sitemap,
    )
    elapsed = round(time.perf_counter() - t0, 2)
    return HugoImportResult(
        site=site,
        output_dir=out_root,
        selected_locales=tuple(lang.code for lang in ordered),
        section_filter=section,
        import_seconds=elapsed,
        locale_metrics=tuple(locale_metrics),
        aliases=tuple(aliases),
        converted_shortcodes=dict(stats.converted.most_common()),
        shortcode_substitutions=dict(stats.substitutions.most_common()),
        unsupported_shortcodes=dict(stats.unsupported.most_common()),
        unsupported_samples={k: tuple(v) for k, v in stats.unsupported_samples.items()},
        warnings=tuple(warnings),
        default_canonical_slugs=tuple(sorted(default_slugs)),
        link_audit=link_audit,
        image_audit={"resolved": len(images.files), "missing": images.missing},
        video_audit={"resolved": len(images.videos), "missing": images.missing_videos},
    )


def _validate_agent_outputs(
    build_dir: Path,
    default_lang: str,
    locales: tuple[str, ...],
) -> dict[str, Any]:
    per_locale: list[dict[str, Any]] = []
    all_valid = True

    for lang in locales:
        prefix = Path() if lang == default_lang else Path(lang)
        catalog_path = build_dir / prefix / "catalog.json"
        search_path = build_dir / prefix / "search.json"
        llms_path = build_dir / prefix / "llms.txt"

        cat_ok = False
        cat_pages = 0
        if catalog_path.is_file():
            try:
                data = json.loads(catalog_path.read_bytes().decode("utf-8"))
                cat_pages = int(data.get("page_count", len(data.get("pages", []))))
                cat_ok = isinstance(data.get("pages"), list)
            except Exception:
                cat_ok = False

        search_ok = False
        search_entries = 0
        if search_path.is_file():
            try:
                data = json.loads(search_path.read_text(encoding="utf-8"))
                entries = data.get("entries") or data.get("pages") or []
                search_entries = len(entries) if isinstance(entries, list) else 0
                search_ok = isinstance(entries, list)
            except Exception:
                search_ok = False

        llms_ok = llms_path.is_file() and llms_path.stat().st_size > 0

        if lang == default_lang:
            other_langs = {other for other in locales if other != default_lang}
            md_files = [
                p
                for p in build_dir.rglob("*.md")
                if p.relative_to(build_dir).parts[:1][0] not in other_langs
            ]
            html_files = [
                p
                for p in build_dir.rglob("*.html")
                if p.relative_to(build_dir).parts[:1][0] not in other_langs
            ]
            locale_bytes = sum(
                p.stat().st_size
                for p in build_dir.rglob("*")
                if p.is_file() and p.relative_to(build_dir).parts[:1][0] not in other_langs
            )
        else:
            lang_dir = build_dir / lang
            md_files = list(lang_dir.rglob("*.md")) if lang_dir.is_dir() else []
            html_files = list(lang_dir.rglob("*.html")) if lang_dir.is_dir() else []
            locale_bytes = (
                sum(p.stat().st_size for p in lang_dir.rglob("*") if p.is_file())
                if lang_dir.is_dir()
                else 0
            )

        locale_valid = cat_ok and search_ok and llms_ok and len(md_files) > 0
        if not locale_valid:
            all_valid = False

        per_locale.append(
            {
                "lang": lang,
                "valid": locale_valid,
                "html_files": len(html_files),
                "markdown_files": len(md_files),
                "catalog_json_valid": cat_ok,
                "catalog_pages": cat_pages,
                "search_json_valid": search_ok,
                "search_entries": search_entries,
                "llms_txt_valid": llms_ok,
                "output_size_mb": round(locale_bytes / (1024 * 1024), 2),
            }
        )

    return {"all_valid": all_valid, "locales": per_locale}


def _measure_nav_share_pct(html_paths: list[Path], sample_size: int = 25) -> dict[str, Any]:
    """Estimate what share of typical HTML doc pages is sidebar/nav markup."""
    if not html_paths:
        return {"sample_count": 0, "nav_share_pct": 0.0, "nav_kb_median": 0.0}
    step = max(1, len(html_paths) // sample_size)
    sampled = html_paths[::step][:sample_size]
    shares: list[float] = []
    nav_sizes: list[int] = []
    aside_re = re.compile(r"<aside\b[^>]*>.*?</aside>", re.DOTALL | re.IGNORECASE)
    nav_re = re.compile(r"<nav\b[^>]*>.*?</nav>", re.DOTALL | re.IGNORECASE)
    for hp in sampled:
        try:
            raw = hp.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            _LOG.debug("Skipping unreadable HTML file %s", hp)
            continue
        total = len(raw.encode("utf-8"))
        if total == 0:
            continue
        asides = aside_re.findall(raw)
        if asides:
            nav_bytes = sum(len(block.encode("utf-8")) for block in asides)
            stripped = aside_re.sub("", raw)
            nav_bytes += sum(len(block.encode("utf-8")) for block in nav_re.findall(stripped))
        else:
            nav_bytes = sum(len(block.encode("utf-8")) for block in nav_re.findall(raw))
        nav_sizes.append(nav_bytes)
        shares.append(100.0 * nav_bytes / total)
    if not shares:
        return {"sample_count": 0, "nav_share_pct": 0.0, "nav_kb_median": 0.0}
    shares.sort()
    nav_sizes.sort()
    mid = len(shares) // 2
    return {
        "sample_count": len(shares),
        "nav_share_pct": round(shares[mid], 1),
        "nav_kb_median": round(nav_sizes[mid] / 1024, 1),
    }


def _measure_build_size_breakdown(
    build_dir: Path,
    import_result: HugoImportResult,
) -> dict[str, Any]:
    """Measure output size by category, per-locale breakdown, HTML size percentiles, and nav share."""
    default_lang = import_result.site.default_language
    locales = import_result.selected_locales
    other_langs = {lc for lc in locales if lc != default_lang}
    imported_by_lang = {m.code: m.imported_pages for m in import_result.locale_metrics}

    categories: dict[str, dict[str, int]] = {
        "html": {"files": 0, "bytes": 0},
        "og_images": {"files": 0, "bytes": 0},
        "markdown": {"files": 0, "bytes": 0},
        "sidecar_json_xml_txt": {"files": 0, "bytes": 0},
        "other_assets": {"files": 0, "bytes": 0},
    }
    html_sizes: list[int] = []
    doc_html_paths: list[Path] = []
    locale_bytes: dict[str, int] = {lc: 0 for lc in locales}
    locale_html_counts: dict[str, int] = {lc: 0 for lc in locales}
    locale_md_counts: dict[str, int] = {lc: 0 for lc in locales}

    for path in build_dir.rglob("*"):
        if not path.is_file():
            continue
        size = path.stat().st_size
        rel = path.relative_to(build_dir)
        top = rel.parts[0] if rel.parts else ""
        suffix = path.suffix.lower()

        if top == "og":
            cat = "og_images"
        elif suffix == ".html":
            cat = "html"
            html_sizes.append(size)
            if "docs" in rel.parts:
                doc_html_paths.append(path)
        elif suffix == ".md":
            cat = "markdown"
        elif suffix in {".json", ".xml", ".txt"}:
            cat = "sidecar_json_xml_txt"
        else:
            cat = "other_assets"

        categories[cat]["files"] += 1
        categories[cat]["bytes"] += size

        if top in other_langs:
            locale_bytes[top] += size
            if suffix == ".html":
                locale_html_counts[top] += 1
            elif suffix == ".md":
                locale_md_counts[top] += 1
        elif top != "og":
            locale_bytes[default_lang] += size
            if suffix == ".html":
                locale_html_counts[default_lang] += 1
            elif suffix == ".md":
                locale_md_counts[default_lang] += 1

    html_sizes.sort()
    median_kb = round(html_sizes[len(html_sizes) // 2] / 1024, 1) if html_sizes else 0.0
    p95_idx = min(len(html_sizes) - 1, int(len(html_sizes) * 0.95)) if html_sizes else 0
    p95_kb = round(html_sizes[p95_idx] / 1024, 1) if html_sizes else 0.0
    nav_stats = _measure_nav_share_pct(doc_html_paths)

    per_locale: list[dict[str, Any]] = []
    for lc in locales:
        total_html = locale_html_counts[lc]
        real_translations = imported_by_lang.get(lc, 0)
        fallback_copies = max(0, total_html - real_translations) if lc != default_lang else 0
        per_locale.append(
            {
                "lang": lc,
                "size_mb": round(locale_bytes[lc] / (1024 * 1024), 2),
                "html_pages": total_html,
                "real_translations": real_translations,
                "fallback_copies": fallback_copies,
                "markdown_files": locale_md_counts[lc],
            }
        )

    total_bytes = sum(v["bytes"] for v in categories.values())
    cat_summary = {
        k: {
            "files": v["files"],
            "bytes": v["bytes"],
            "size_mb": round(v["bytes"] / (1024 * 1024), 2),
            "share_pct": round(100.0 * v["bytes"] / total_bytes, 1) if total_bytes else 0.0,
        }
        for k, v in categories.items()
    }

    return {
        "categories": cat_summary,
        "per_locale": per_locale,
        "html_page_size_kb": {
            "count": len(html_sizes),
            "median_kb": median_kb,
            "p95_kb": p95_kb,
        },
        "sidebar_nav_estimate": nav_stats,
    }


def _estimate_gap_effort(
    result: HugoImportResult,
    link_audit: dict[str, Any],
    agent_validation: dict[str, Any] | None,
) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    unsupported_distinct = len(result.unsupported_shortcodes)
    unsupported_total = sum(result.unsupported_shortcodes.values())
    if unsupported_distinct > 0:
        tier = (
            "Low (1-2 days)"
            if unsupported_distinct <= 5
            else ("Medium (3-5 days)" if unsupported_distinct <= 20 else "High (1-2 weeks)")
        )
        top_names = ", ".join(list(result.unsupported_shortcodes.keys())[:5])
        items.append(
            {
                "area": "Unsupported Hugo shortcodes",
                "effort": tier,
                "detail": (
                    f"{unsupported_distinct} distinct shortcodes ({unsupported_total} occurrences; "
                    f"top: {top_names}). Map high-frequency ones to Patitas directives."
                ),
            }
        )
    broken = int(link_audit.get("broken_count", 0))
    if broken > 0:
        tier = (
            "Low (<1 day)"
            if broken <= 50
            else ("Medium (1-3 days)" if broken <= 500 else "High (3-5 days)")
        )
        items.append(
            {
                "area": "Broken internal links",
                "effort": tier,
                "detail": (
                    f"{broken} link references across {link_audit.get('unique_broken_targets', 0)} "
                    "targets (typically generated API refs, cross-section links outside scope, "
                    "or custom Hugo permalink rules)."
                ),
            }
        )
    if result.aliases:
        items.append(
            {
                "area": "HTTP/static redirects for Hugo aliases",
                "effort": "Low (<1 day)",
                "detail": (
                    f"{len(result.aliases)} Hugo alias redirects captured in "
                    "data/url_rewrites.yaml and data/redirects.json; wire host redirect rules "
                    "or meta-refresh pages."
                ),
            }
        )
    missing_total = sum(m.missing_translations for m in result.locale_metrics)
    if missing_total > 0:
        items.append(
            {
                "area": "Translation coverage & localized chrome",
                "effort": "Ongoing (content team)",
                "detail": (
                    f"{missing_total} untranslated page slots served via Furatena "
                    "default-language fallback; add UI locale strings in locales/<lang>.json if needed."
                ),
            }
        )
    if agent_validation and not agent_validation.get("all_valid"):
        items.append(
            {
                "area": "Agent output validation gaps",
                "effort": "Low (1 day)",
                "detail": "One or more locales failed catalog.json, search.json, llms.txt, or Markdown copy checks.",
            }
        )
    if not items:
        items.append(
            {
                "area": "Production cutover",
                "effort": "Low (1-2 days)",
                "detail": "No blocking gaps detected; ready for theme polish and DNS/CI cutover.",
            }
        )
    return items


def run_hugo_build(
    project_dir: Path,
    build_output_dir: Path,
    *,
    include_index_txt: bool = False,
) -> dict[str, Any]:
    """Run Furatena static export against an imported Hugo project and measure timing/size."""
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.static_export import StaticExportOptions, export_static_site

    t0 = time.perf_counter()
    docs_app = DocsApp.from_paths(
        project_dir / "docs.yaml",
        repo_root=project_dir,
        autodoc=False,
    )
    load_seconds = round(time.perf_counter() - t0, 2)

    t1 = time.perf_counter()
    options = StaticExportOptions(
        output_dir=build_output_dir,
        include_index_txt=include_index_txt,
        include_search=True,
        include_portal=False,
    )
    export_result = export_static_site(docs_app, options)
    export_seconds = round(time.perf_counter() - t1, 2)

    total_files = 0
    total_bytes = 0
    for path in build_output_dir.rglob("*"):
        if path.is_file():
            total_files += 1
            total_bytes += path.stat().st_size

    return {
        "build_output_dir": str(build_output_dir.resolve()),
        "load_seconds": load_seconds,
        "export_seconds": export_seconds,
        "total_build_seconds": round(load_seconds + export_seconds, 2),
        "exported_pages": export_result.page_count,
        "exported_sidecars": export_result.sidecar_count,
        "total_files": total_files,
        "total_size_bytes": total_bytes,
        "total_size_mb": round(total_bytes / (1024 * 1024), 2),
        "catalog_node_count": len(docs_app.catalog.nodes),
    }


def build_hugo_dry_run_report(
    import_result: HugoImportResult,
    *,
    build_metrics: dict[str, Any] | None = None,
    build_output_dir: Path | None = None,
) -> dict[str, Any]:
    """Assemble the reusable JSON migration dry-run report for any Hugo site."""
    link_audit = import_result.link_audit or {
        "total_internal_links": 0,
        "broken_count": 0,
        "unique_broken_targets": 0,
        "top_broken": [],
    }

    agent_validation = (
        _validate_agent_outputs(
            build_output_dir,
            import_result.site.default_language,
            import_result.selected_locales,
        )
        if build_output_dir is not None and build_output_dir.is_dir()
        else None
    )

    size_breakdown = (
        _measure_build_size_breakdown(build_output_dir, import_result)
        if build_output_dir is not None and build_output_dir.is_dir()
        else None
    )

    effort = _estimate_gap_effort(import_result, link_audit, agent_validation)

    return {
        "schema_version": 1,
        "kind": "hugo_migration_dry_run",
        "source_stack": {
            "site_title": import_result.site.title,
            "source_root": str(import_result.site.source_root),
            "config_file": import_result.site.config_file,
            "base_url": import_result.site.base_url,
            "themes_and_modules": list(import_result.site.themes),
            "content_layout": import_result.site.layout_style,
            "default_language": import_result.site.default_language,
            "detected_locales": [lang.code for lang in import_result.site.languages],
            "selected_locales": list(import_result.selected_locales),
            "section_filter": import_result.section_filter,
        },
        "locales": [
            {
                "code": m.code,
                "name": m.name,
                "direction": m.direction,
                "source_files": m.source_files,
                "imported_pages": m.imported_pages,
                "skipped_drafts": m.skipped_drafts,
                "skipped_headless": m.skipped_headless,
                "parse_errors": m.parse_errors,
                "missing_translations": m.missing_translations,
                "coverage_pct": m.coverage_pct,
            }
            for m in import_result.locale_metrics
        ],
        "build": {
            "import_seconds": import_result.import_seconds,
            "project_dir": str(import_result.output_dir),
            **(build_metrics or {}),
        },
        "shortcodes": {
            "converted_total": sum(import_result.converted_shortcodes.values()),
            "converted_distinct": len(import_result.converted_shortcodes),
            "converted_by_name": import_result.converted_shortcodes,
            "substitutions_by_name": import_result.shortcode_substitutions,
            "unsupported_total": sum(import_result.unsupported_shortcodes.values()),
            "unsupported_distinct": len(import_result.unsupported_shortcodes),
            "unsupported_by_name": import_result.unsupported_shortcodes,
            "unsupported_samples": {
                k: list(v) for k, v in import_result.unsupported_samples.items()
            },
        },
        "aliases_count": len(import_result.aliases),
        "broken_links": link_audit,
        "rendered_links": audit_rendered_articles(build_output_dir)
        if build_output_dir is not None and build_output_dir.is_dir()
        else None,
        "images": import_result.image_audit,
        "videos": import_result.video_audit,
        "missing_translations": {
            "default_language_pages": len(import_result.default_canonical_slugs),
            "total_missing_slots": sum(
                m.missing_translations for m in import_result.locale_metrics
            ),
            "by_locale": {
                m.code: {
                    "missing": m.missing_translations,
                    "coverage_pct": m.coverage_pct,
                }
                for m in import_result.locale_metrics
                if m.code != import_result.site.default_language
            },
        },
        "agent_outputs": agent_validation,
        "size_breakdown": size_breakdown,
        "estimated_effort": effort,
        "warnings_count": len(import_result.warnings),
        "warnings_sample": list(import_result.warnings[:20]),
    }


def render_hugo_dry_run_markdown(report: dict[str, Any]) -> str:
    """Render a reusable Markdown migration dry-run report."""
    stack = report["source_stack"]
    build = report["build"]
    sc = report["shortcodes"]
    links = report["broken_links"]
    agent = report.get("agent_outputs")

    lines = [
        f"# Hugo Migration Dry-Run Report: {stack['site_title']}",
        "",
        "## 1. Source Stack",
        f"- **Config:** `{stack['config_file']}`",
        f"- **Themes / Modules:** {', '.join(stack['themes_and_modules']) or 'none detected'}",
        f"- **Content layout:** `{stack['content_layout']}` (default language: `{stack['default_language']}`)",
        f"- **Detected locales ({len(stack['detected_locales'])}):** {', '.join(stack['detected_locales'])}",
        f"- **Imported locales ({len(stack['selected_locales'])}):** {', '.join(stack['selected_locales'])}",
        f"- **Section filter:** `{stack['section_filter'] or 'all'}`",
        "",
        "## 2. Locales and Pages",
        "| Locale | Name | Dir | Source Files | Imported Pages | Missing Translations | Coverage |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for loc in report["locales"]:
        lines.append(
            f"| `{loc['code']}` | {loc['name']} | {loc['direction']} | "
            f"{loc['source_files']} | {loc['imported_pages']} | "
            f"{loc['missing_translations']} | {loc['coverage_pct']}% |"
        )

    lines.extend(
        [
            "",
            "## 3. Build Time and Output Size",
            f"- **Import time:** {build['import_seconds']}s",
            f"- **Furatena project path:** `{build['project_dir']}`",
        ]
    )
    if "total_build_seconds" in build:
        lines.extend(
            [
                f"- **Catalog load time:** {build['load_seconds']}s ({build['catalog_node_count']} nodes)",
                f"- **Static export time:** {build['export_seconds']}s ({build['exported_pages']} HTML routes, {build['exported_sidecars']} sidecars)",
                f"- **Total build time:** {build['total_build_seconds']}s",
                f"- **Output files:** {build['total_files']} ({build['total_size_mb']} MB)",
                f"- **Build output path:** `{build['build_output_dir']}`",
            ]
        )
    else:
        lines.append(
            "- **Static build:** skipped (run with `--build` to measure export time and size)"
        )

    sb = report.get("size_breakdown")
    if sb:
        lines.extend(
            [
                "",
                "### Output Size Breakdown",
                "| Category | Files | Size (MB) | Share |",
                "|---|---:|---:|---:|",
            ]
        )
        for cat_name, cat_data in sb["categories"].items():
            lines.append(
                f"| {cat_name} | {cat_data['files']} | {cat_data['size_mb']} | {cat_data['share_pct']}% |"
            )
        hp = sb["html_page_size_kb"]
        nav = sb["sidebar_nav_estimate"]
        lines.extend(
            [
                "",
                f"- **HTML page size:** median {hp['median_kb']} KB, p95 {hp['p95_kb']} KB ({hp['count']} HTML files)",
                f"- **Sidebar/nav markup share:** ~{nav['nav_share_pct']}% of typical doc HTML (~{nav['nav_kb_median']} KB median, n={nav['sample_count']})",
                "",
                "| Locale | Size (MB) | HTML Pages | Real Translations | Fallback Copies | `.md` Files |",
                "|---|---:|---:|---:|---:|---:|",
            ]
        )
        for loc in sb["per_locale"]:
            lines.append(
                f"| `{loc['lang']}` | {loc['size_mb']} | {loc['html_pages']} | "
                f"{loc['real_translations']} | {loc['fallback_copies']} | {loc['markdown_files']} |"
            )

    lines.extend(
        [
            "",
            "## Article images",
            f"- Local files resolved: {report.get('images', {}).get('resolved', 0)}",
            f"- Missing paths: {len(report.get('images', {}).get('missing', {}))}",
            "",
            "## Article videos",
            f"- Local files resolved: {report.get('videos', {}).get('resolved', 0)}",
            f"- Missing paths: {len(report.get('videos', {}).get('missing', {}))}",
            "",
            "## 4. Shortcodes (Converted vs. Unsupported)",
            f"- **Converted (including static substitutes):** {sc['converted_total']} occurrences across {sc['converted_distinct']} shortcodes",
            f"- **Unsupported (graceful fallback):** {sc['unsupported_total']} occurrences across {sc['unsupported_distinct']} shortcodes",
            "",
        ]
    )
    if substitutions := sc.get("substitutions_by_name"):
        lines.append("Review these static substitutes for interactive or missing content.")
        lines.extend(f"- `{name}` ({count})" for name, count in substitutions.items())
        lines.append("")
    if sc["unsupported_by_name"]:
        lines.extend(
            [
                "| Unsupported Shortcode | Count | Sample Location |",
                "|---|---:|---|",
            ]
        )
        for name, count in list(sc["unsupported_by_name"].items())[:20]:
            sample = (sc["unsupported_samples"].get(name) or [""])[0]
            lines.append(f"| `{name}` | {count} | `{sample}` |")
    else:
        lines.append("No unsupported shortcodes found.")

    lines.extend(
        [
            "",
            "## 5. Broken Internal Links",
            f"- **Internal links scanned:** {links['total_internal_links']}",
            f"- **Redirected to imported pages:** {links.get('redirected_count', 0)}",
            f"- **Sitemap matches:** {links.get('sitemap_count', 0)} source links rely on saved URLs. Remote fragments are unverified.",
            f"- **Pages on the source site:** {links.get('source_hosted_count', 0)} links still require the original host.",
            f"- **Other external destinations:** {links.get('external_count', 0)} references use reviewed HTTPS links.",
            f"- **Section links repaired:** {links.get('fragment_rewrite_count', 0)} references now target verified sections or replacement pages.",
            f"- **Unused replacements:** {len(links.get('unused_link_map', []))} link map entries.",
            f"- **Reviewed replacements:** {links.get('reviewed_count', 0)} references use the supplied link map.",
            f"- **Broken references:** {links['broken_count']} ({links['unique_broken_targets']} unique targets)",
        ]
    )
    if links["top_broken"]:
        lines.extend(["", "| Target | Count | Example source |", "|---|---:|---|"])
        for item in links["top_broken"][:15]:
            lines.append(f"| `{item['target']}` | {item['count']} | `{item.get('source', '')}` |")

    if missing := links.get("unresolved_fragments"):
        lines.extend(
            [
                "",
                "### Source sections to review",
                f"Could not verify {links['unresolved_fragment_count']} section links "
                f"across {len(missing)} targets before rendering. Check the published "
                "article audit for generated anchors and fallback pages.",
            ]
        )
        for item in missing[:15]:
            lines.append(f"- `{item['target']}` from `{item['sources'][0]}`")

    if rendered := report.get("rendered_links"):
        lines.extend(
            [
                "",
                "### Published article links",
                f"Checked {rendered['checked']} local links and images including fallback copies. "
                f"{rendered['broken_count']} references point to {rendered['unique_broken_targets']} "
                "missing paths. External hosts are excluded.",
            ]
        )
        for item in rendered["unresolved"][:15]:
            lines.append(f"- `{item['target']}` from `{item['sources'][0]}`")

        if fragments := rendered.get("fragments"):
            lines.append(
                f"Checked {fragments['checked']} section links, including "
                f"{fragments.get('toc_checked', 0)} table of contents entries. "
                f"{fragments['broken_count']} references point to missing anchors."
            )
            for item in fragments["unresolved"][:15]:
                lines.append(f"- `{item['target']}` from `{item['sources'][0]}`")

    mt = report["missing_translations"]
    lines.extend(
        [
            "",
            "## 6. Missing Translations",
            f"- **Default-language canonical pages:** {mt['default_language_pages']}",
            f"- **Total missing translation slots across imported locales:** {mt['total_missing_slots']}",
        ]
    )

    lines.extend(["", "## 7. Agent-Output Validity"])
    if agent is None:
        lines.append(
            "- Static build not executed; run with `--build` to validate per-locale "
            "`.md`, `catalog.json`, `search.json`, and `llms.txt`."
        )
    else:
        lines.append(f"- **All locales valid:** {'YES' if agent['all_valid'] else 'NO'}")
        lines.extend(
            [
                "",
                "| Locale | HTML | `.md` | `catalog.json` | `search.json` | `llms.txt` | Size (MB) | Valid |",
                "|---|---:|---:|---:|---:|---|---:|---|",
            ]
        )
        for loc in agent["locales"]:
            cat_str = f"OK ({loc['catalog_pages']})" if loc["catalog_json_valid"] else "FAIL"
            search_str = f"OK ({loc['search_entries']})" if loc["search_json_valid"] else "FAIL"
            llms_str = "OK" if loc["llms_txt_valid"] else "FAIL"
            lines.append(
                f"| `{loc['lang']}` | {loc['html_files']} | {loc['markdown_files']} | "
                f"{cat_str} | {search_str} | {llms_str} | {loc['output_size_mb']} | "
                f"{'YES' if loc['valid'] else 'NO'} |"
            )

    lines.extend(
        [
            "",
            "## 8. Estimated Effort to Close Gaps",
            "| Area | Effort | Notes |",
            "|---|---|---|",
        ]
    )
    for item in report["estimated_effort"]:
        lines.append(f"| {item['area']} | {item['effort']} | {item['detail']} |")

    ba = report.get("before_after")
    if isinstance(ba, dict) and ba.get("before") and ba.get("after"):
        before = ba["before"]
        after = ba["after"]
        lines.extend(["", "## 9. Before vs After Optimization", ""])
        lines.extend(["| Metric | Before | After | Change |", "|---|---:|---:|---:|"])

        def _fmt_delta(b_val, a_val, unit="", lower_better=True):
            if b_val is None or a_val is None or b_val == 0:
                return "—"
            pct = ((a_val - b_val) / b_val) * 100.0
            sign = "+" if pct > 0 else ""
            return f"{sign}{pct:.1f}%"

        rows = [
            ("Build time (s)", before.get("build_seconds"), after.get("build_seconds"), "s"),
            ("Total files", before.get("total_files"), after.get("total_files"), ""),
            ("Total size (MB)", before.get("total_mb"), after.get("total_mb"), " MB"),
            ("HTML median (KB)", before.get("html_median_kb"), after.get("html_median_kb"), " KB"),
            ("HTML p95 (KB)", before.get("html_p95_kb"), after.get("html_p95_kb"), " KB"),
            ("Sidecars (MB)", before.get("sidecars_mb"), after.get("sidecars_mb"), " MB"),
            (
                "Sidebar share (%)",
                before.get("sidebar_share_pct"),
                after.get("sidebar_share_pct"),
                "%",
            ),
        ]
        for label, bv, av, unit in rows:
            if bv is None and av is None:
                continue
            b_str = f"{bv}{unit}" if bv is not None else "—"
            a_str = f"{av}{unit}" if av is not None else "—"
            lines.append(f"| {label} | {b_str} | {a_str} | {_fmt_delta(bv, av, unit)} |")

    lines.append("")
    return "\n".join(lines)


def write_hugo_dry_run_report(
    report: dict[str, Any],
    report_dir: Path,
) -> tuple[Path, Path]:
    """Write dry-run-report.md and dry-run-report.json into report_dir."""
    report_dir.mkdir(parents=True, exist_ok=True)
    md_path = report_dir / "dry-run-report.md"
    json_path = report_dir / "dry-run-report.json"
    md_path.write_text(render_hugo_dry_run_markdown(report), encoding="utf-8")
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return md_path, json_path
