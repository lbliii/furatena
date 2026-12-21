"""Validate site brand files and materialize only the resolved public presentation."""

from __future__ import annotations

import base64
import hashlib
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from furatena.catalog._brand_colors import Palette
from furatena.catalog.settings_store import (
    check_path,
    key,
    label,
    mapping,
    parse_settings,
    read_source,
)

PREFIX = "/docs-theme/kit"
SOCIAL_PATTERNS = ("minimal", "contours", "grid", "dots", "gradient")
PAIRS = {
    "Forest": ("#14634B", "#87DCB4"),
    "Teal": ("#087280", "#83E6EA"),
    # Older governance files can reference this swatch by name.
    "Lagoon": ("#087280", "#83E6EA"),
    "Cobalt": ("#325FD4", "#9AB8FF"),
    "Iris": ("#7843C7", "#CCAAFF"),
    "Berry": ("#BB3663", "#FFAACA"),
    "Ember": ("#BD5019", "#FFB488"),
    "Graphite": ("#303942", "#DFE3E8"),
}
FAMILIES = (
    "Arial",
    "Georgia",
    "Verdana",
    "Helvetica",
    "Trebuchet MS",
    "Times New Roman",
    "system-ui",
)
_FILES = {"logo", "dark_logo", "favicon"}
_FONT = re.compile(r"[\w][\w .-]{0,79}")
_SVG_NS = "{http://www.w3.org/2000/svg}"


def initial_brand(name: str) -> dict[str, Any]:
    return {
        "version": 1,
        "identity": {
            "name": name,
            "logo": "",
            "dark_logo": "",
            "favicon": "",
            "show_credit": False,
        },
        "colors": {
            "light": {"accent": "#14634B", "background": "#FFFFFF", "text": "#182E26"},
            "dark": {"accent": "#87DCB4", "background": "#10251F", "text": "#EBF5EF"},
        },
        "fonts": {"headings": "Georgia", "body": "Arial"},
        "font_files": {},
    }


def _svg(data: bytes) -> None:
    # Serve only a small, passive SVG subset. External references, style sheets,
    # animations, scripts and foreign namespaces are excluded even on direct reads.
    try:
        text = data.decode("utf-8").strip()
        if "<!" in text or "<?" in text:
            raise ValueError("Export the logo as a plain SVG without declarations.")
        root = ElementTree.fromstring(text)
    except (UnicodeError, ElementTree.ParseError) as exc:
        raise ValueError("Upload a valid UTF-8 SVG logo.") from exc
    if root.tag != _SVG_NS + "svg":
        raise ValueError("Include the SVG namespace on the logo.")
    tags = {
        "svg",
        "g",
        "title",
        "desc",
        "path",
        "rect",
        "circle",
        "ellipse",
        "polygon",
        "polyline",
        "line",
    }
    attributes = set(
        [
            "viewBox",
            "width",
            "height",
            "transform",
            "fill",
            "fill-rule",
            "stroke",
            "stroke-width",
            "stroke-linejoin",
            "stroke-linecap",
            "stroke-opacity",
            "fill-opacity",
            "opacity",
            "d",
            "x",
            "y",
            "x1",
            "y1",
            "x2",
            "y2",
            "rx",
            "ry",
            "r",
            "cx",
            "cy",
            "points",
            "preserveAspectRatio",
        ]
    )
    for element in root.iter():
        if element.tag.removeprefix(_SVG_NS) not in tags or not element.tag.startswith(_SVG_NS):
            raise ValueError("Use plain SVG shapes or upload a PNG instead.")
        for attr, value in element.attrib.items():
            if (
                attr not in attributes
                or not re.fullmatch(r"[a-zA-Z0-9#.,%+() /-]*", value)
                or "url" in value.lower()
            ):
                raise ValueError(
                    "Remove external references, styling and active SVG attributes or upload a PNG."
                )


def validate_asset(name: str, data: bytes, *, font: bool) -> None:
    if not data or len(data) > (3_000_000 if font else 1_000_000):
        raise ValueError("Choose a nonempty logo up to 1 MB or WOFF2 font up to 3 MB.")
    ext = Path(name).suffix.lower()
    if font:
        if (
            ext != ".woff2"
            or len(data) < 48
            or not data.startswith(b"wOF2")
            or data[4:8] not in (b"\x00\x01\x00\x00", b"OTTO")
            or int.from_bytes(data[8:12]) != len(data)
            or not 1 <= int.from_bytes(data[12:14]) <= 4095
            or int.from_bytes(data[14:16]) != 0
            or not 12 < int.from_bytes(data[16:20]) <= 32_000_000
            or not 0 < int.from_bytes(data[20:24]) < len(data) - 48
        ):
            raise ValueError("Choose a valid WOFF2 file for the brand font.")
    elif ext == ".svg":
        _svg(data)
    elif ext in {".png", ".webp"}:
        from io import BytesIO

        from PIL import Image

        try:
            with Image.open(BytesIO(data), formats=[ext[1:].upper()]) as image:
                if max(image.size) > 4096 or getattr(image, "is_animated", False):
                    raise ValueError("Use a still logo up to 4096 pixels per side.")
                image.verify()
        except (OSError, Image.DecompressionBombError, SyntaxError) as exc:
            raise ValueError("Choose a valid PNG or WebP image for the brand.") from exc
    else:
        raise ValueError("Use an SVG, PNG or WebP image for the brand.")


def upload_asset(folder: Path, file_name: str, encoded: str, *, font: bool) -> str:
    """Publish only the content-addressed file, never the client-supplied path."""
    if len(encoded) > 4_000_000:
        raise ValueError("Choose a smaller image or font file to upload.")
    data = base64.b64decode(encoded, validate=True)
    validate_asset(file_name, data, font=font)
    name = hashlib.sha256(data).hexdigest() + Path(file_name).suffix.lower()
    target = folder / "assets" / name
    if folder.is_symlink():
        raise ValueError("The brand folder cannot be a symbolic link.")
    check_path(target)
    _write_asset(target, data)
    return "assets/" + name


def _write_asset(path: Path, data: bytes) -> None:
    if path.is_file() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(data)
    try:
        os.replace(handle.name, path)
    finally:
        Path(handle.name).unlink(missing_ok=True)


def _asset(folder: Path, value: object, *, font: bool = False) -> tuple[str, bytes]:
    if not isinstance(value, str) or not value.startswith("assets/"):
        raise ValueError("Reference a kit asset as assets/filename.")
    path = folder / "assets" / key(value[7:], "asset name")
    check_path(path)
    if not path.is_file() or path.stat().st_size > 3_000_000:
        raise ValueError(f"Add {value} to the brand kit or choose a smaller file.")
    data = path.read_bytes()
    validate_asset(path.name, data, font=font)
    return hashlib.sha256(data).hexdigest() + path.suffix.lower(), data


def _choices(raw: object, allowed: tuple[str, ...], field_name: str) -> tuple[str, ...]:
    if (
        not isinstance(raw, list)
        or not raw
        or not all(isinstance(v, str) and v in allowed for v in raw)
    ):
        raise ValueError(f"Choose permitted values for {field_name} from {', '.join(allowed)}.")
    return tuple(dict.fromkeys(str(v) for v in raw))


def resolve_rules(data: dict[str, Any], site: str, team: str) -> dict[str, Any]:
    """Compute permitted choices from the trusted site binding. A child may only narrow."""
    policy = mapping(data["governance"], "governance", "rules teams sites")
    rules = mapping(policy.get("rules"), "rules", "accent headings")
    teams = mapping(policy.get("teams"), "teams")
    sites = mapping(policy.get("sites"), "sites")
    if site not in sites or team not in teams:
        raise ValueError("Bind the current site and workspace in the brand governance policy.")
    if len(sites) > 500 or len(teams) > 500:
        raise ValueError("Use at most 500 teams and sites per brand kit.")
    bindings = {}
    for team_name, group in teams.items():
        mapping(group, key(team_name, "team"), "defaults allow lock")
    for name, raw in sites.items():
        binding = mapping(raw, key(name, "site"), "team overrides")
        owner = key(binding.get("team"), "site team")
        if owner not in teams or (name == site and owner != team):
            raise ValueError(f"Correct the trusted team assignment for site {name}.")
        group = mapping(teams[owner], owner, "defaults allow lock")
        defaults = mapping(group.get("defaults", {}), "team defaults", "accent headings")
        grants = mapping(group.get("allow", {}), "team choices", "accent headings")
        locks = group.get("lock", [])
        if not isinstance(locks, list) or not all(k in ("accent", "headings") for k in locks):
            raise ValueError("Lock only accent or headings at team scope.")
        overrides = mapping(binding.get("overrides", {}), "site overrides", "accent headings")
        fields = {}
        for k, library in (
            ("accent", tuple(PAIRS)),
            ("headings", (*FAMILIES, *data.get("font_files", {}))),
        ):
            rule = mapping(rules.get(k), k, "value allow")
            value = rule.get("value")
            allowed = _choices(rule.get("allow", [value]), library, k)
            if value not in allowed:
                raise ValueError(f"Select an approved organization default for {k}.")
            locked = "organization" if len(allowed) == 1 else ""
            if k in grants:
                allowed = _choices(grants[k], allowed, f"{owner}.{k}")
            if k in defaults:
                if locked or defaults[k] not in allowed:
                    raise ValueError(f"Remove or correct the {k} override for team {owner}.")
                value = defaults[k]
            if value not in allowed:
                raise ValueError(f"Select a permitted {k} default for team {owner}.")
            if not locked and (k in locks or len(allowed) == 1):
                locked = owner
            if k in overrides and (locked or overrides[k] not in allowed):
                raise ValueError(
                    f"Remove or correct the {k} override for site {name}. Locked or outside the approved choices."
                )
            fields[k] = {
                "value": overrides.get(k, value),
                "default": value,
                "allowed": list(allowed),
                "locked_by": locked,
            }
        bindings[name] = fields
    return bindings


@dataclass(frozen=True, slots=True)
class BrandImage:
    src: str
    alt: str


# These are presentation choices. They never decide access, status or redirects.
SYSTEM_PAGES = {
    "404": "Page not found",
    "403": "Access denied",
    "401": "Sign in required",
    "405": "Method not allowed",
    "410": "Page retired",
    "413": "Request too large",
    "500": "Something went wrong",
    "503": "Temporarily unavailable",
    "empty": "No search results",
    "offline": "You're offline",
    "archived": "Archived documentation",
}


@dataclass(frozen=True, slots=True)
class SystemPage:
    headline: str = ""
    body: str = ""
    action: str = ""
    href: str = ""
    src: str = ""
    alt: str = ""


def _system_page(name: str, raw: object, folder: Path, public: dict[str, bytes]) -> SystemPage:
    field = "system_pages." + name
    entry = mapping(raw, field, "headline body action href src alt")
    values = {k: label(v, field + "." + k) for k, v in entry.items() if k != "src" and v != ""}
    href = values.get("href", "")
    if bool(href) != bool(values.get("action")):
        raise ValueError(f"Set both action and href for {field}, or remove both.")
    if href and (
        not re.fullmatch(r"/[a-zA-Z0-9_./~-]*", href)
        or "//" in href
        or any(part in {".", ".."} for part in href.split("/"))
    ):
        raise ValueError(f"Use a local page path such as /docs/ for {field}.href.")
    if "src" in entry:
        filename, body = _asset(folder, entry["src"])
        public[filename] = body
        values["src"] = PREFIX + "/" + filename
    elif "alt" in values:
        raise ValueError(f"Choose an image before adding alt text to {field}.")
    return SystemPage(**values)


@dataclass(frozen=True, slots=True)
class Brand:
    name: str
    light: Palette
    dark: Palette
    headings: str
    body: str
    logo: str
    dark_logo: str
    favicon: str
    show_credit: bool
    fonts: tuple[tuple[str, str], ...]
    assets: tuple[tuple[str, bytes], ...] = field(repr=False)

    artwork: tuple[tuple[str, BrandImage], ...] = ()
    system_pages: tuple[tuple[str, SystemPage], ...] = ()
    inherit_theme: bool = False
    social_pattern: str = "minimal"
    social_image: str = ""
    accent_locked: bool = False

    @property
    def social_artwork(self) -> bytes | None:
        if not self.social_image:
            return None
        return dict(self.assets)[self.social_image.rsplit("/", 1)[-1]]

    def system_page(self, name: str) -> SystemPage | None:
        return dict(self.system_pages).get(name)

    @property
    def images(self) -> dict[str, BrandImage]:
        """Only validated public asset URLs and plain text reach templates."""
        return dict(self.artwork)

    def stylesheet(self) -> str:
        def rules(selector: str, p: Palette, dark: bool) -> str:
            return f"""{selector} {{
 color-scheme: {"dark" if dark else "light"};
 --fura-accent:{p.accent}; --fura-accent-hover:{p.accent}; --fura-on-accent:{p.on_accent};
 --fura-bg:{p.background}; --fura-text:{p.text}; --fura-surface:{p.background};
 --color-primary-hover:{p.accent}; --color-primary-active:{p.accent}; --color-text-inverse:{p.on_accent};
 --color-primary:{p.accent}; --color-text-link:{p.accent}; --color-text:{p.text};
 --fura-text-muted:{p.text}; --color-text-muted:{p.text}; --color-bg:{p.background};
 --vanilla-bg:{p.background}; --vanilla-text:{p.text}; --vanilla-link:{p.accent};
 --kit-button:{p.button or p.accent}; --kit-label:{p.on_button}; --kit-edge:{p.button_edge};
 --reader-mark:{"transparent" if self.logo else "var(--fura-accent)"};
 --kit-logo:{("url(" + (self.dark_logo if dark else self.logo) + ")") if self.logo else "none"};
}}"""

        faces = "\n".join(
            f'@font-face{{font-family:"{name}";src:url("{url}") format("woff2");font-display:swap}}'
            for name, url in self.fonts
        )
        base = rules(":root", self.light, False)
        dark = rules(':root[data-theme="dark"],:root[data-theme="oled"]', self.dark, True)
        auto = rules(':root:not([data-theme]),:root[data-theme="system"]', self.dark, True)
        logo = (
            ""
            if not self.logo
            else """.brand-mark,.chirp-theme-home__mark,.chirp-theme-doc-catalog-rail__brand-mark,.vanilla-brand::before{
content:"";display:inline-block;width:1.45em;height:1.45em;vertical-align:middle;margin-right:.35em;
background:var(--kit-logo) center/contain no-repeat;mask:none;color:transparent;font-size:inherit;overflow:hidden}"""
        )
        return f"""{faces}
{base}
{dark}
@media(prefers-color-scheme:dark){{{auto}}}
:root{{--font-display:"{self.headings}",sans-serif;--font-display-default:var(--font-display);--font-family-sans:"{self.body}",sans-serif}}
body{{background-color:var(--fura-bg);color:var(--fura-text);font-family:var(--font-family-sans)}}
h1,h2,h3,h4,h5,h6,.brand-word,.vanilla-brand{{font-family:var(--font-display)}}
#page-root .fura-marketing-button--primary,
#page-root:has(.docs-modes) .chirp-theme-home__hero-copy .fura-marketing-button--primary {{
 background:var(--kit-button);color:var(--kit-label);box-shadow:inset 0 0 0 1px var(--kit-edge);
}}
{logo}
@media screen {{
 body.fura-root[data-fura-presentation] {{
  /* The reader derives --fura-* from the skin. Inherit the approved root values first. */
  --fura-bg:inherit; --fura-text:inherit; --fura-accent:inherit; --fura-accent-hover:inherit;
  --accent:var(--fura-accent); --jade:var(--accent); --glow:var(--accent);
  --button:var(--kit-button); --strong:var(--kit-label);
  --bg:var(--fura-bg); --paper:var(--bg); --card:var(--bg); --sheet:var(--bg);
  --top:var(--bg); --panel:var(--bg); --wash:var(--bg);
  --ink:var(--fura-text); --quiet:var(--ink); --muted:var(--ink);
  --mast:var(--bg); --mast-ink:var(--ink); --mast-active:var(--accent);
  --mast-link:var(--ink); --mast-rule:var(--hair); --mast-hover:var(--selection);
  --gold:var(--accent); --hair:color-mix(in srgb,var(--ink) 25%,var(--bg));
  --selection:color-mix(in srgb,var(--accent) 10%,var(--bg));
  --head:var(--font-display); --sans:var(--font-family-sans); --interface:var(--sans);
 }}
 body.fura-root[data-fura-presentation] #page-root {{
  --interface:var(--font-family-sans);
 }}
 .fura-root .fura-landing {{ --accent:var(--fura-accent); }}
 .fura-root .fura-landing :is(.landing-actions a:first-child,.landing-find button) {{
  background:var(--kit-button); color:var(--kit-label);box-shadow:inset 0 0 0 1px var(--kit-edge);
 }}
 /* Do not brighten a validated pair on hover. */
 body.fura-root[data-fura-presentation] #page-root .gilded .btn,
 body.fura-root[data-fura-presentation] #page-root #page-content .chirp-theme-home__hero .chirp-theme-button--primary,
 body.fura-root[data-fura-presentation] #page-root .valley-study > p:last-child a:last-child {{
  filter:none; background:var(--kit-button); color:var(--kit-label);
  box-shadow:inset 0 0 0 1px var(--kit-edge);
 }}
 .fura-root #page-root .gilded .btn:focus-visible,
 .fura-root #page-root .chirp-theme-button--primary:focus-visible,
 .fura-root .fura-landing :is(a,button,input):focus-visible,
 #page-root .fura-marketing-button--primary:focus-visible {{
   outline:2px solid var(--fura-text);outline-offset:3px;
 }}
 body.fura-root[data-fura-presentation] #page-content :is(h1,h2,h3,h4,h5,h6) {{
  font-family:var(--font-display);
 }}
}}
@media print{{{rules(":root:root:root", self.light, False)}}}
"""

    def materialize(self, cache: Path) -> Path:
        css = b"" if self.inherit_theme else self.stylesheet().encode()
        digest = hashlib.sha256(css)
        for _, page in self.system_pages:
            digest.update(page.src.encode())
        for role, image in self.artwork:
            digest.update(f"\0{role}\0{image.src}".encode())
        root = cache / "kits" / digest.hexdigest()
        for name, data in self.assets:
            _write_asset(root / name, data)
        _write_asset(root / "brand.css", css)
        return root


def brand_from_data(path: Path, data: dict[str, Any], *, site: str, team: str) -> Brand:
    mapping(
        data,
        "brand",
        "version identity colors fonts font_files governance artwork system_pages inherit_theme "
        "social_pattern social_image",
    )
    pattern = data.get("social_pattern", "minimal")
    if pattern not in SOCIAL_PATTERNS:
        raise ValueError(
            "Set social_pattern in the Brand Kit to one of " + ", ".join(SOCIAL_PATTERNS) + "."
        )
    inherit = data.get("inherit_theme", False)
    if type(inherit) is not bool:
        raise ValueError("Set inherit_theme to true or false in the brand kit.")
    if inherit and "governance" in data:
        raise ValueError("Use the approved brand palette and fonts for a governed kit.")
    identity = mapping(data.get("identity"), "identity", "name logo dark_logo favicon show_credit")
    name = label(identity.get("name"), "site name")
    if type(identity.get("show_credit", False)) is not bool:
        raise ValueError("Set show_credit to true or false in the brand identity.")
    colors = mapping(data.get("colors"), "colors", "light dark")
    fonts = mapping(data.get("fonts"), "fonts", "headings body")
    files = mapping(data.get("font_files", {}), "font_files")
    if len(files) > 20:
        raise ValueError("Keep at most 20 fonts in the brand library.")
    for family in (*files, fonts.get("headings"), fonts.get("body")):
        if not isinstance(family, str) or not _FONT.fullmatch(family):
            raise ValueError("Choose a plain font family name for headings and body.")
    bindings = {}
    selected = None
    headings = fonts["headings"]
    if "governance" in data:
        bindings = resolve_rules(data, site, team)
        selected = bindings[site]
        headings = selected["headings"]["value"]
    palettes = []
    for i, mode in enumerate(("light", "dark")):
        values = mapping(colors.get(mode), mode, "accent background text button").copy()
        if selected:
            for accent in {
                choice for binding in bindings.values() for choice in binding["accent"]["allowed"]
            }:
                Palette.checked(
                    accent=PAIRS[accent][i],
                    background=values.get("background"),
                    text=values.get("text"),
                    field=f"colors.{mode} ({accent})",
                )
            values["accent"] = PAIRS[selected["accent"]["value"]][i]
        palettes.append(
            Palette.checked(
                accent=values.get("accent"),
                background=values.get("background"),
                text=values.get("text"),
                button=values.get("button"),
                field="colors." + mode,
            )
        )
    public: dict[str, bytes] = {}
    pages = mapping(data.get("system_pages", {}), "system_pages", " ".join(SYSTEM_PAGES))
    system_pages = tuple(
        (name, _system_page(name, entry, path.parent, public))
        for name, entry in sorted(pages.items())
    )

    def load(value: object, font: bool = False) -> str:
        filename, body = _asset(path.parent, value, font=font)
        public[filename] = body
        return PREFIX + "/" + filename

    social_image = ""
    if "social_image" in data:
        from io import BytesIO

        from PIL import Image

        social_image = load(data["social_image"])
        error = "Choose a still 1200 x 630 PNG up to 1 MB for social_image."
        if not social_image.endswith(".png"):
            raise ValueError(error)
        with Image.open(BytesIO(public[social_image.rsplit("/", 1)[-1]])) as image:
            if image.size != (1200, 630):
                raise ValueError(error)
            try:
                image.load()
            except OSError as exc:
                raise ValueError(error) from exc

    if inherit:
        for name in sorted(_FILES):
            if identity.get(name):
                _asset(path.parent, identity[name])
    images = {
        k: load(identity[k]) if identity.get(k) and not inherit else "" for k in sorted(_FILES)
    }
    artwork = []
    for role, entry in sorted(mapping(data.get("artwork", {}), "artwork").items()):
        slot = mapping(entry, "artwork." + role, "src alt")
        alt = slot.get("alt", "")
        artwork.append(
            (
                key(role, "artwork"),
                BrandImage(
                    load(slot.get("src")), "" if alt == "" else label(alt, role + " alt text")
                ),
            )
        )
    # Even unselected library entries must be valid before policy can delegate them.
    for family in sorted(files.keys() if inherit else files.keys() - {headings, fonts["body"]}):
        _asset(path.parent, files[family], font=True)
    faces = tuple(
        (family, load(files[family], True))
        for family in sorted({headings, fonts["body"]})
        if family in files and not inherit
    )
    return Brand(
        name,
        palettes[0],
        palettes[1],
        headings,
        fonts["body"],
        images["logo"],
        images["dark_logo"] or images["logo"],
        images["favicon"] or images["logo"],
        identity.get("show_credit", False),
        faces,
        tuple(sorted(public.items())),
        tuple(artwork),
        system_pages,
        inherit,
        pattern,
        social_image,
        accent_locked=bool(selected and selected["accent"]["locked_by"]),
    )


def starter_brand(path: Path, name: str) -> dict[str, Any]:
    """Read public page defaults for a new kit. Approved kits are self-contained."""
    data = initial_brand(name)
    starter = path.with_name("starter.yaml")
    if starter.is_file():
        seed = mapping(
            parse_settings(read_source(starter)), "starter", "version system_pages social_pattern"
        )
        if "social_pattern" in seed:
            data["social_pattern"] = seed["social_pattern"]
        data["inherit_theme"] = True
        data["system_pages"] = seed.get("system_pages", {})
    return data


def read_brand(path: Path, *, site: str, team: str) -> Brand:
    return brand_from_data(path, parse_settings(read_source(path)), site=site, team=team)


def public_kit(brand: Brand) -> dict[str, Any]:
    """Only selected values and content-addressed paths may leave the author workspace."""
    from dataclasses import asdict

    def colors(palette: Palette) -> dict[str, str]:
        return {key: value for key, value in asdict(palette).items() if value is not None}

    def local(url: str) -> str:
        return url.replace(PREFIX + "/", "assets/")

    pages = {}
    for name, page in brand.system_pages:
        fields = {k: v for k, v in asdict(page).items() if v}
        if page.src:
            fields["src"] = local(page.src)
        pages[name] = fields
    return {
        "version": 1,
        **({"inherit_theme": True} if brand.inherit_theme else {}),
        "social_pattern": brand.social_pattern,
        **({"social_image": local(brand.social_image)} if brand.social_image else {}),
        **({"system_pages": pages} if pages else {}),
        "identity": {
            "name": brand.name,
            "logo": local(brand.logo),
            "dark_logo": local(brand.dark_logo),
            "favicon": local(brand.favicon),
            "show_credit": brand.show_credit,
        },
        **(
            {
                "artwork": {
                    role: {"src": local(image.src), "alt": image.alt}
                    for role, image in brand.artwork
                }
            }
            if brand.artwork
            else {}
        ),
        "colors": {"light": colors(brand.light), "dark": colors(brand.dark)},
        "fonts": {"headings": brand.headings, "body": brand.body},
        "font_files": {name: local(url) for name, url in brand.fonts},
    }


def freeze_brand(root: Path, brand: Brand | None) -> bool:
    """Update the staged public kit even if no pages changed in this freeze."""
    import json

    directory = root / "brand-kit"
    target = directory / "brand.yaml"
    content = json.dumps(public_kit(brand), sort_keys=True).encode() if brand else b""
    changed = (target.read_bytes() if target.is_file() else b"") != content
    files = dict(brand.assets) if brand else {}
    assets = directory / "assets"
    for old in assets.glob("*"):
        if old.is_file() and old.name not in files:
            old.unlink()
    for name, data in files.items():
        _write_asset(assets / name, data)
    if brand:
        _write_asset(target, content)
    elif changed:
        target.unlink()
    return changed


def kit_files(path: Path, doc: dict[str, Any]) -> dict[str, bytes]:
    """Collect explicitly named, validated brand assets, including delegated choices."""
    files = {}
    for font, entries in (
        (False, [doc.get("social_image")]),
        (False, [doc["identity"].get(name) for name in sorted(_FILES)]),
        (False, [entry["src"] for entry in doc.get("artwork", {}).values()]),
        (False, [entry.get("src") for entry in doc.get("system_pages", {}).values()]),
        (True, list(doc.get("font_files", {}).values())),
    ):
        for value in entries:
            if value:
                files[value] = _asset(path.parent, value, font=font)[1]
    return files
