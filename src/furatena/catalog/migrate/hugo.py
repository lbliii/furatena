"""Hugo documentation site importer and reusable migration dry-run report."""

from __future__ import annotations

import collections
import json
import logging
import re
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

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
    r"\{\{([<%])\s*(/?)\s*([A-Za-z0-9_-]+)(.*?)\s*(/?)\s*([%>])\}\}",
    re.DOTALL,
)
_ATTR_RE = re.compile("([A-Za-z0-9_-]+)\\s*=\\s*(?:\"([^\"]*)\"|'([^']*)'|([^\\s\"'=<>]+))")
_POS_ARG_RE = re.compile("(?:\"([^\"]*)\"|'([^']*)'|([^\\s\"'=<>]+))")
_MD_LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\((/[^)#\s]+)(?:#[^)]*)?\)")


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


@dataclass
class ShortcodeStats:
    """Tracks native conversions vs. unsupported shortcodes."""

    converted: collections.Counter[str] = field(default_factory=collections.Counter)
    unsupported: collections.Counter[str] = field(default_factory=collections.Counter)
    unsupported_samples: dict[str, list[str]] = field(default_factory=dict)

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
    for path in sorted(i18n_dir.iterdir()):
        if not path.is_file() or path.suffix.lower() not in {".toml", ".yaml", ".yml", ".json"}:
            continue
        lang = path.stem.lower()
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
            result[lang] = strings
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


def _resolve_code_sample(
    file_arg: str,
    *,
    site: HugoSiteConfig,
    lang: str,
) -> str | None:
    rel = file_arg.lstrip("/")
    candidates = [
        site.source_root / site.content_dir / lang / "examples" / rel,
        site.source_root / site.content_dir / site.default_language / "examples" / rel,
        site.source_root / site.content_dir / lang / rel,
        site.source_root / site.content_dir / site.default_language / rel,
        site.source_root / "static" / rel,
    ]
    for path in candidates:
        if path.is_file():
            try:
                code = path.read_text(encoding="utf-8", errors="replace").rstrip()
            except Exception:
                return None
            ext = path.suffix.lower()
            lang_hint = _CODE_EXT_LANG.get(ext, ext.lstrip(".") or "text")
            fence = "```"
            return f"\n{fence}{lang_hint}\n{code}\n{fence}\n"
    return None


def _resolve_include_file(
    file_arg: str,
    *,
    site: HugoSiteConfig,
    lang: str,
    source_path: Path,
) -> str | None:
    rel = file_arg.lstrip("/")
    candidates = [
        source_path.parent / rel,
        source_path.parent / "includes" / rel,
        site.source_root / site.content_dir / lang / "includes" / rel,
        site.source_root / site.content_dir / site.default_language / "includes" / rel,
    ]
    for path in candidates:
        if path.is_file():
            try:
                _, body, _ = parse_hugo_frontmatter(
                    path.read_text(encoding="utf-8", errors="replace")
                )
                return body.strip()
            except Exception:
                return None
    return None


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


def transform_hugo_shortcodes(
    body: str,
    *,
    site: HugoSiteConfig,
    lang: str,
    source_path: Path,
    rel_dir: Path,
    page_meta: dict[str, Any],
    stats: ShortcodeStats,
) -> str:
    """Convert Hugo shortcodes to native Patitas/Markdown or graceful fallbacks."""
    rel_label = str(source_path.relative_to(site.source_root))
    fence = "```"

    def _render_single(name: str, raw_args: str, line_no: int) -> str:
        low = name.lower()
        named, pos = _parse_shortcode_args(raw_args)

        if low in {"ref", "relref"}:
            target = named.get("path") or (pos[0] if pos else "")
            stats.record_converted(low)
            return _resolve_hugo_ref(
                target, rel_dir=rel_dir, lang=lang, default_lang=site.default_language
            )

        if low == "heading":
            key = (pos[0] if pos else named.get("id", "")).strip()
            i18n_lang = (
                site.i18n_strings.get(lang) or site.i18n_strings.get(site.default_language) or {}
            )
            title = (
                i18n_lang.get(f"main_{key}")
                or i18n_lang.get(key)
                or _DEFAULT_HEADINGS.get(key.lower())
                or key.replace("-", " ").replace("_", " ").title()
            )
            stats.record_converted(low)
            return f"\n## {title}\n"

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

        if low == "glossary_tooltip":
            term_id = named.get("term_id") or (pos[0] if pos else "")
            label = named.get("text") or term_id.replace("-", " ")
            prefix = f"/{lang}" if lang != site.default_language else ""
            stats.record_converted(low)
            return f"[{label}]({prefix}/docs/reference/glossary/#term-{term_id})"

        if low == "glossary_definition":
            term_id = named.get("term_id") or (pos[0] if pos else "")
            prefix = f"/{lang}" if lang != site.default_language else ""
            stats.record_converted(low)
            return f"[Glossary: {term_id}]({prefix}/docs/reference/glossary/#term-{term_id})"

        if low in {"code_sample", "codenew", "code"}:
            file_arg = named.get("file") or (pos[0] if pos else "")
            rendered = _resolve_code_sample(file_arg, site=site, lang=lang) if file_arg else None
            stats.record_converted(low)
            if rendered is not None:
                return rendered
            return f"\n:::{{note}} Code sample\nSource file: `{file_arg}`\n:::\n"

        if low == "include":
            file_arg = named.get("file") or (pos[0] if pos else "")
            included = (
                _resolve_include_file(file_arg, site=site, lang=lang, source_path=source_path)
                if file_arg
                else None
            )
            stats.record_converted(low)
            if included is not None:
                return f"\n{included}\n"
            return f"<!-- hugo-include: {file_arg} -->"

        if low in {"figure", "img"}:
            src = named.get("src") or named.get("link") or (pos[0] if pos else "")
            alt = named.get("alt") or named.get("caption") or named.get("title") or ""
            stats.record_converted(low)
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
            included = (
                _resolve_include_file(inc, site=site, lang=lang, source_path=source_path)
                if inc
                else None
            )
            stats.record_converted(low)
            if included is not None:
                body_txt = f"{fence}{codelang}\n{included}\n{fence}" if codelang else included
                return f"\n::::{{tab-item}} {tab_name}\n{body_txt}\n::::\n"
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

    tokens = list(_SHORTCODE_TOKEN_RE.finditer(body))
    if not tokens:
        return body

    output_stack: list[list[str]] = [[]]
    open_tags: list[tuple[str, str, int]] = []
    last_pos = 0

    for tok in tokens:
        start, end = tok.span()
        output_stack[-1].append(body[last_pos:start])
        last_pos = end

        is_close = tok.group(2) == "/"
        name = tok.group(3)
        raw_args = tok.group(4) or ""
        is_self_close = tok.group(5) == "/"
        line_no = body.count("\n", 0, start) + 1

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
        elif is_self_close:
            output_stack[-1].append(_render_single(name, raw_args, line_no))
        else:
            open_tags.append((name, raw_args, line_no))
            output_stack.append([])

    output_stack[-1].append(body[last_pos:])

    while open_tags:
        u_name, u_args, u_line = open_tags.pop()
        u_inner = "".join(output_stack.pop())
        output_stack[-1].append(_render_single(u_name, u_args, u_line))
        output_stack[-1].append(u_inner)

    return "".join(output_stack[0])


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


def _iter_locale_markdown_files(
    site: HugoSiteConfig,
    lang: HugoLanguage,
    *,
    section: str | None,
) -> list[tuple[Path, Path]]:
    base = site.source_root / lang.content_dir
    scan_root = base / section if section else base
    if not scan_root.is_dir():
        return []

    known_other_langs = {item.code for item in site.languages if item.code != lang.code}
    results: list[tuple[Path, Path]] = []
    for path in sorted(scan_root.rglob("*.md")):
        if not path.is_file():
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

    docs_yaml_data: dict[str, Any] = {
        "shell": "shell.html",
        "site": {
            "name": site.title,
            "description": f"Imported from Hugo ({site.title})",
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
        "mounts": "mounts.yaml",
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

    mounts_yaml_data = {
        "mounts": [
            {
                "id": "docs",
                "label": site.title,
                "content_root": "content",
                "default": True,
            }
        ]
    }
    (output_dir / "mounts.yaml").write_text(
        yaml.safe_dump(mounts_yaml_data, sort_keys=False, allow_unicode=True),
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
    aliases: list[tuple[str, str]] = []
    warnings: list[str] = []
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

    default_rel_by_lower: dict[str, Path] = {}
    for lang in ordered:
        files = _iter_locale_markdown_files(site, lang, section=section)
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

            build_meta = meta.get("build") or meta.get("_build")
            is_headless = bool(meta.get("headless")) or (
                isinstance(build_meta, dict)
                and str(build_meta.get("render", "")).lower() == "never"
            )
            if is_headless:
                skipped_headless += 1
                continue

            dest_rel = rel_path
            if dest_rel.name == "index.md":
                dest_rel = dest_rel.with_name("_index.md")

            canonical_slug = _canonical_slug_for(dest_rel)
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
            )

            if not dry_run:
                if lang.code == site.default_language:
                    dest_path = out_root / "content" / dest_rel
                else:
                    dest_path = out_root / "content" / "_locale" / lang.code / dest_rel
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                fm_yaml = yaml.safe_dump(norm_meta, sort_keys=False, allow_unicode=True).strip()
                dest_path.write_text(
                    f"---\n{fm_yaml}\n---\n\n{transformed.lstrip()}", encoding="utf-8"
                )

            imported += 1

        if not dry_run and lang.code == site.default_language:
            root_index = out_root / "content" / "_index.md"
            if not root_index.is_file():
                root_index.write_text(
                    f"---\ntitle: {site.title}\n"
                    f"description: Documentation for {site.title}.\n"
                    f"lang: {lang.code}\nsection_root: true\n---\n",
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
        unsupported_shortcodes=dict(stats.unsupported.most_common()),
        unsupported_samples={k: tuple(v) for k, v in stats.unsupported_samples.items()},
        warnings=tuple(warnings),
        default_canonical_slugs=tuple(sorted(default_slugs)),
    )


def _audit_internal_links(
    project_dir: Path, default_lang: str, locales: tuple[str, ...]
) -> dict[str, Any]:
    content_root = project_dir / "content"
    known_urls: set[str] = {"/"}
    for path in content_root.rglob("*.md"):
        rel = path.relative_to(content_root)
        parts = list(rel.parts)
        if parts and parts[0] == "_locale" and len(parts) >= 3:
            lang = parts[1]
            sub = Path(*parts[2:])
            slug = _canonical_slug_for(sub)
            url = f"/{lang}/{slug}/" if slug else f"/{lang}/"
        else:
            slug = _canonical_slug_for(rel)
            url = f"/{slug}/" if slug else "/"
        known_urls.add(url)
        known_urls.add(url.rstrip("/") or "/")

    en_urls = [
        u
        for u in list(known_urls)
        if u.startswith("/")
        and not any(u.startswith(f"/{lc}/") for lc in locales if lc != default_lang)
    ]
    for lc in locales:
        if lc == default_lang:
            continue
        for u in en_urls:
            known_urls.add(f"/{lc}{u}")

    asset_exts = (
        ".png",
        ".jpg",
        ".jpeg",
        ".svg",
        ".gif",
        ".webp",
        ".pdf",
        ".yaml",
        ".yml",
        ".json",
        ".txt",
        ".zip",
    )
    broken_counter: collections.Counter[str] = collections.Counter()
    total_links = 0
    for path in content_root.rglob("*.md"):
        text = path.read_text(encoding="utf-8", errors="replace")
        for match in _MD_LINK_RE.finditer(text):
            href = match.group(1)
            if any(href.lower().endswith(ext) for ext in asset_exts):
                continue
            total_links += 1
            norm = href if href.endswith("/") else f"{href}/"
            if norm not in known_urls and href not in known_urls:
                broken_counter[norm] += 1

    return {
        "total_internal_links": total_links,
        "broken_count": sum(broken_counter.values()),
        "unique_broken_targets": len(broken_counter),
        "top_broken": [
            {"target": target, "count": count} for target, count in broken_counter.most_common(25)
        ],
    }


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
                data = json.loads(catalog_path.read_text(encoding="utf-8"))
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
    link_audit = (
        _audit_internal_links(
            import_result.output_dir,
            import_result.site.default_language,
            import_result.selected_locales,
        )
        if (import_result.output_dir / "content").is_dir()
        else {
            "total_internal_links": 0,
            "broken_count": 0,
            "unique_broken_targets": 0,
            "top_broken": [],
        }
    )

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
            "unsupported_total": sum(import_result.unsupported_shortcodes.values()),
            "unsupported_distinct": len(import_result.unsupported_shortcodes),
            "unsupported_by_name": import_result.unsupported_shortcodes,
            "unsupported_samples": {
                k: list(v) for k, v in import_result.unsupported_samples.items()
            },
        },
        "aliases_count": len(import_result.aliases),
        "broken_links": link_audit,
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
            "## 4. Shortcodes (Converted vs. Unsupported)",
            f"- **Converted natively:** {sc['converted_total']} occurrences across {sc['converted_distinct']} shortcodes",
            f"- **Unsupported (graceful fallback):** {sc['unsupported_total']} occurrences across {sc['unsupported_distinct']} shortcodes",
            "",
        ]
    )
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
            f"- **Broken references:** {links['broken_count']} ({links['unique_broken_targets']} unique targets)",
        ]
    )
    if links["top_broken"]:
        lines.extend(["", "| Target | Count |", "|---|---:|"])
        for item in links["top_broken"][:15]:
            lines.append(f"| `{item['target']}` | {item['count']} |")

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
