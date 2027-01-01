"""Crawler-facing previews on customer sites, including static project paths."""

from __future__ import annotations

import asyncio
import io
import json
import re
from dataclasses import replace
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from chirp.testing import TestClient
from PIL import Image, ImageChops

from furatena.catalog.artifact_audit import audit_static_artifacts
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.exceptions import CatalogConfigError
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.catalog.seo_cards import page_card, render_images
from furatena.catalog.static_export import StaticExportOptions, export_static_site
from tests.support import write_inline_mounts, write_minimal_docs_yaml

ORIGIN = "https://docs.example.org"
BRAND = "Pine & River"
TITLE = 'A "quick" start'


def _site(tmp_path: Path, layout: str = "docs") -> DocsApp:
    app = tmp_path / "app"
    content = app / "content"
    (content / "guides").mkdir(parents=True, exist_ok=True)
    (content / "_index.md").write_text("---\ntitle: Welcome\nlayout: home\n---\n# Welcome\n")
    (content / "guides/start.md").write_text(
        f"---\ntitle: '{TITLE}'\ndescription: 'Start <here> & build.'\n---\n# Go\n"
    )
    for boundary in ("private", "draft", "archived"):
        (content / f"withheld-{boundary}.md").write_text(
            f"---\ntitle: Reserved {boundary}\nvisibility: {boundary}\n---\n# Reserved\n"
        )
    write_minimal_docs_yaml(app / "docs.yaml")
    with (app / "docs.yaml").open("a") as stream:
        stream.write(
            f"site:\n  name: '{BRAND}'\n  description: Site summary\npresentation:\n  layout: {layout}\nextras:\n  og_images: true\n  develop: true\n"
        )
    write_inline_mounts(app / "docs.yaml", content)
    return DocsApp.from_paths(
        app / "docs.yaml",
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
    )


class _Head(HTMLParser):
    def __init__(self, html: str) -> None:
        super().__init__()
        self.fields: dict[str, str] = {}
        self.feed(html.split("</head>")[0])

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "link" and values.get("rel") == "canonical":
            self.fields["canonical"] = values["href"] or ""
        if tag != "meta":
            return
        key = values.get("property") or values.get("name") or ""
        if key.startswith(("og:", "twitter:")) or key == "description":
            assert key not in self.fields
            assert (
                "name" if key.startswith("twitter:") else "property"
            ) in values or key == "description"
            self.fields[key] = values["content"] or ""


@pytest.mark.parametrize(("layout", "prefix"), [("docs", ""), ("vanilla", "/manual")])
def test_shared_links(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, layout: str, prefix: str
) -> None:
    monkeypatch.setenv("FURA_BASE_URL", ORIGIN)
    docs = _site(tmp_path, layout)
    assert docs.config.presentation.layout == layout
    out = tmp_path / "out"
    base = ORIGIN + prefix
    export_static_site(docs, StaticExportOptions(output_dir=out, base_path=prefix, site_url=base))
    manifest = json.loads((out / "export.manifest.json").read_text())
    media = {a["path"]: a["media_type"] for a in manifest["artifacts"]}
    assert len([p for p in (out / "og").iterdir() if not p.name.startswith("tool-")]) == 4
    for path in out.rglob("index.html"):
        fields = _Head(path.read_text()).fields
        for field in ("og:image", "twitter:image"):
            assert (out / fields[field].removeprefix(base + "/")).is_file(), path

    async def exercise() -> None:
        async with TestClient(docs.create_app()) as client:
            for path, title, description in (
                ("/", "Welcome", "Site summary"),
                ("/guides/start/", TITLE, "Start <here> & build."),
            ):
                markup = (out / path.strip("/") / "index.html").read_text()
                tags = _Head(markup).fields
                live = _Head((await client.get(path)).text).fields
                assert tags["canonical"] == tags["og:url"] == base + path
                assert tags["og:type"] == ("website" if path == "/" else "article")
                assert tags["og:site_name"] == BRAND
                assert tags["og:title"] == tags["twitter:title"] == title
                assert (
                    tags["og:description"]
                    == tags["twitter:description"]
                    == tags["description"]
                    == description
                )
                assert tags["twitter:card"] == "summary_large_image"
                assert tags["og:image:type"] == "image/png"
                assert (tags["og:image:width"], tags["og:image:height"]) == ("1200", "630")
                assert tags["og:image:alt"] == tags["twitter:image:alt"] == f"{BRAND} — {title}"
                schema = json.loads(
                    re.findall(r'type="application/ld\+json"[^>]*>(.*?)</script>', markup, re.S)[0]
                )
                assert schema["image"] == tags["og:image"]
                assert schema["@type"] == ("WebSite" if path == "/" else "TechArticle")
                for field, fmt, height in (
                    ("og:image", "PNG", 630),
                    ("twitter:image", "JPEG", 600),
                ):
                    assert tags[field].startswith(base + "/og/")
                    rel = tags[field].removeprefix(base + "/")
                    assert live[field] == ORIGIN + "/" + rel
                    response = await client.get("/" + rel)
                    assert response.status == 200
                    assert response.content_type == media[rel] == "image/" + fmt.lower()
                    data = (out / rel).read_bytes()
                    assert response.body == data
                    assert len(data) < 5_000_000
                    with Image.open(io.BytesIO(data)) as image:
                        image.load()
                        assert image.format == fmt and image.size == (1200, height)
            for path in ("/portal/", "/develop/catalog/", "/search?q=hidden-query"):
                tags = _Head((await client.get(path)).text).fields
                assert "hidden-query" not in str(tags)
                assert (await client.get(urlsplit(tags["og:image"]).path)).status == 200
            legacy = await client.get("/og/default")
            assert "Pine &amp; River" in legacy.text
            assert (await client.get("/og/bogus.jpg")).status == 404

    asyncio.run(exercise())
    audit = audit_static_artifacts(out, site_url=base, base_path=prefix)
    assert not [f for f in audit.findings if "/og/" in f.target or "social" in f.code]
    assert {"og:image", "twitter:image"} <= {r.kind for r in audit.references}


def test_author_only_nodes_do_not_have_public_images(tmp_path: Path) -> None:
    config = _site(tmp_path).config
    docs = DocsApp(
        config,
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
    )

    async def exercise() -> None:
        async with TestClient(docs.create_app()) as client:
            for boundary in ("draft", "private", "archived"):
                node = docs.catalog.get_path(f"/withheld-{boundary}/")
                assert node is not None
                assert not docs.render_context.page_context(node)["og_image_url"]
                stem = page_card(docs.config, node, docs.render_context.card_theme).stem
                for ext in ("png", "jpg"):
                    assert (await client.get(f"/og/{stem}.{ext}")).status == 404

    asyncio.run(exercise())


def test_custom_artwork_and_incremental_repair(tmp_path: Path) -> None:
    docs = _site(tmp_path)
    out = tmp_path / "out"
    options = StaticExportOptions(output_dir=out, site_url=ORIGIN, incremental=True)
    art = tmp_path / "app/theme/social/guides/start/card.png"
    art.parent.mkdir(parents=True)
    Image.new("RGB", (1200, 630), "teal").save(art)
    export_static_site(docs, options)
    page = out / "guides/start/index.html"
    tags = _Head(page.read_text()).fields
    original = out / urlsplit(tags["og:image"]).path.lstrip("/")
    jpeg = original.with_suffix(".jpg")
    with Image.open(original) as image:
        assert image.getpixel((10, 10)) == (0, 128, 128)
    original.unlink()
    jpeg.write_bytes(b"broken")
    audit = audit_static_artifacts(out, site_url=ORIGIN, base_path="")
    assert {"missing-target", "social-image"} <= {f.code for f in audit.findings}
    export_static_site(docs, options)
    assert original.is_file() and jpeg.read_bytes().startswith(b"\xff\xd8")
    Image.new("RGB", (1200, 630), "red").save(art)
    export_static_site(docs, options)
    assert not original.exists() and not jpeg.exists()
    assert _Head(page.read_text()).fields["og:image"] != tags["og:image"]
    art.write_bytes(b"corrupt")
    with pytest.raises(CatalogConfigError, match="1200 x 630"):
        export_static_site(docs, options)


def test_old_editions_and_long_routes(tmp_path: Path) -> None:
    from tests.test_edition_routing import _docs

    base_docs = _docs(tmp_path)
    docs_yaml = base_docs.config.root / "docs.yaml"
    with docs_yaml.open("a", encoding="utf-8") as stream:
        stream.write("\nextras:\n  og_images: true\n  develop: true\n")
    docs = DocsApp.from_paths(
        docs_yaml,
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
    )

    async def exercise() -> None:
        async with TestClient(docs.create_app()) as client:
            images = []
            for path in ("/guide/", "/v1.0.0/guide/"):
                tag = _Head((await client.get(path)).text).fields["og:image"]
                response = await client.get(urlsplit(tag).path)
                assert response.status == 200
                images.append(response.body)
            assert images[0] != images[1]

    asyncio.run(exercise())
    node = docs.catalog.get_path("/guide/")
    assert node is not None
    card = page_card(
        docs.config,
        replace(node, title="W" * 500, url="/" + "a" * 300 + "/"),
        docs.render_context.card_theme,
    )
    assert len(card.stem) < 250
    assert render_images(card) == render_images(card)


def test_audit_flags_missing_tags_and_bad_image_paths(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text(f"""
<head>
<link id="fura-doc-canonical" rel="canonical" href="{ORIGIN}/">
<meta property="og:image" content="{ORIGIN}/og/missing.png">
<meta property="og:image:height" content="0">
<meta name="twitter:image" content="/unqualified.jpg">
<meta property="og:image:secure_url" content="https://cdn.example.org/card.png">
</head>""")
    audit = audit_static_artifacts(tmp_path, site_url=ORIGIN, base_path="")
    errors = {(f.code, f.target) for f in audit.findings}
    assert ("missing-social-tag", "twitter:card") in errors
    assert ("invalid-social-tag", "og:image:height") in errors
    assert ("missing-target", ORIGIN + "/og/missing.png") in errors
    assert ("social-image-url", "/unqualified.jpg") in errors
    assert not any("cdn.example.org" in target for _, target in errors)


def test_customer_brands_have_distinct_pixels_and_isolated_urls(tmp_path: Path) -> None:
    first = _site(tmp_path / "first")
    second = DocsApp(
        replace(first.config, site=replace(first.config.site, name="Second site")),
        repo_root=tmp_path / "first",
        serve=first.serve,
        autodoc=False,
    )

    async def exercise() -> None:
        async with TestClient(first.create_app()) as left, TestClient(second.create_app()) as right:
            paths = []
            for client in (left, right):
                response = await client.get("/guides/start/")
                paths.append(urlsplit(_Head(response.text).fields["og:image"]).path)
            assert paths[0] != paths[1]
            assert (await right.get(paths[0])).status == 404
            assert (await left.get(paths[1])).status == 404
            a, b, repeat = await asyncio.gather(
                left.get(paths[0]), right.get(paths[1]), left.get(paths[0])
            )
            assert a.body == repeat.body
            assert isinstance(a.body, bytes) and isinstance(b.body, bytes)
            with Image.open(io.BytesIO(a.body)) as one, Image.open(io.BytesIO(b.body)) as two:
                bounds = ImageChops.difference(one, two).getbbox()
                assert bounds is not None
                assert 300 <= bounds[0] < bounds[2] <= 900

    asyncio.run(exercise())


def _themed_site(root: Path) -> DocsApp:
    base = _site(root)
    config = base.config
    theme = replace(config.theme, fonts=replace(config.theme.fonts, display="Outfit"))
    return DocsApp(
        replace(
            config,
            presentation=replace(config.presentation, skin="vanilla"),
            theme=theme,
        ),
        repo_root=root,
        serve=base.serve,
        autodoc=False,
    )


def test_selected_skin_and_customer_assets_drive_live_and_incremental_cards(tmp_path: Path) -> None:
    docs = _themed_site(tmp_path)
    style = docs.render_context.card_theme
    assert style.background == (255, 255, 255)
    assert style.text == (20, 33, 59)
    assert style.accent == (36, 84, 204)
    assert not style.logo
    assert style.display == style.sans

    # Fonts are opt-in site assets. Exercise their resolution independently of Vanilla.
    import shutil

    from fontTools.ttLib import TTFont

    assets = Path(__file__).parents[1] / "app/theme/site"
    root = docs.config.theme_dir
    (root / "skin").mkdir(parents=True)
    (root / "styles.css").write_text('@import url("skin/fonts.css");')
    shutil.copyfile(assets / "skin/fonts.css", root / "skin/fonts.css")
    shutil.copytree(assets / "assets/fonts", root / "assets/fonts")
    overrides = replace(
        docs.config.theme.overrides, styles="theme/styles.css", fonts="theme/assets/fonts"
    )
    docs = DocsApp(
        replace(docs.config, theme=replace(docs.config.theme, overrides=overrides)),
        repo_root=tmp_path,
        serve=docs.serve,
        autodoc=False,
    )
    style = docs.render_context.card_theme
    for data, family in ((style.display, "Outfit"), (style.sans, "Inter")):
        with TTFont(io.BytesIO(data)) as face:
            assert family in (face["name"].getDebugName(1) or "")
            assert getattr(face["OS/2"], "usWeightClass", None) == 700
            assert "fvar" not in face
    options = StaticExportOptions(output_dir=tmp_path / "out", site_url=ORIGIN, incremental=True)
    export_static_site(docs, options)
    page = tmp_path / "out/guides/start/index.html"
    previous = urlsplit(_Head(page.read_text()).fields["og:image"]).path

    root = docs.config.theme_dir
    branding = root / "assets/branding"
    branding.mkdir(parents=True)
    logo = branding / "logo.png"
    Image.new("RGB", (180, 180), "#dc6c48").save(logo)
    css = root / "tokens.css"
    css.write_text("""
        @layer docs.tokens {
          :root { --paper: #181c2b; --fura-bg: var(--paper); --font-display: Inter; }
          [data-theme="light"] { --fura-text: #181c2b; --fura-accent: rgb(255 204 85); }
          [data-theme="dark"] { --fura-bg: red; }
          .different-component { --fura-bg: white; }
        }
    """)
    custom_theme = replace(
        docs.config.theme, overrides=replace(docs.config.theme.overrides, tokens="theme/tokens.css")
    )

    def build() -> DocsApp:
        return DocsApp(
            replace(docs.config, theme=custom_theme),
            repo_root=tmp_path,
            serve=docs.serve,
            autodoc=False,
        )

    custom = build()
    current = custom.render_context.card_theme
    assert current.background == (24, 28, 43)
    assert current.text == (255, 255, 255)  # Unreadable text gets a contrasting fallback.
    assert current.accent == (255, 204, 85)
    assert current.display == style.sans
    export_static_site(custom, options)
    route = urlsplit(_Head(page.read_text()).fields["og:image"]).path
    assert previous != route
    assert not (tmp_path / "out" / previous.lstrip("/")).exists()

    async def exercise() -> None:
        async with TestClient(custom.create_app()) as client:
            assert (await client.get(previous)).status == 404
            for path in ("/guides/start/", "/portal/"):
                fields = _Head((await client.get(path)).text).fields
                image_path = urlsplit(fields["og:image"]).path
                if path == "/guides/start/":
                    assert image_path == route
                data = (await client.get(image_path)).body
                assert isinstance(data, bytes)
                assert data == (tmp_path / "out" / image_path.lstrip("/")).read_bytes()
                with Image.open(io.BytesIO(data)) as image:
                    assert image.getpixel((600, 10)) == current.background
                    colors = {color for _, color in image.getcolors(100_000) or ()}
                    assert {(220, 108, 72), current.accent, current.text} <= colors

    asyncio.run(exercise())
    Image.new("RGB", (180, 180), "blue").save(logo)
    assert build().render_context.card_theme.revision != current.revision
    logo.write_bytes(b"broken")
    with pytest.raises(CatalogConfigError, match="Invalid social logo"):
        build()


def test_site_artwork_is_overridden_per_page(tmp_path: Path) -> None:
    docs = _site(tmp_path)
    directory = docs.config.theme_dir / "social"
    directory.mkdir(parents=True)
    Image.new("RGB", (1200, 630), "blue").save(directory / "default.png")
    Image.new("RGB", (1200, 630), "red").save(directory / "card.png")
    out = tmp_path / "out"
    export_static_site(docs, StaticExportOptions(output_dir=out, site_url=ORIGIN))
    for path in ("", "guides/start", "portal"):
        tags = _Head((out / path / "index.html").read_text()).fields
        with Image.open(out / urlsplit(tags["og:image"]).path.lstrip("/")) as image:
            assert image.getpixel((600, 315)) == ((0, 0, 255) if path else (255, 0, 0))


def test_local_font_and_frozen_branding_are_site_owned(tmp_path: Path) -> None:
    from importlib.resources import files

    from furatena.catalog.freeze import _freeze_assets
    from furatena.catalog.seo_theme import social_theme
    from furatena.catalog.theme import DocsTheme

    docs = _site(tmp_path)
    config = docs.config
    root = config.theme_dir
    branding = root / "assets/branding"
    branding.mkdir(parents=True)
    logo = branding / "mark.png"
    Image.new("RGBA", (180, 180), "orange").save(logo)
    font_data = files("reportlab").joinpath("fonts", "Vera.ttf").read_bytes()
    (root / "local.ttf").write_bytes(font_data)
    (root / "fonts.css").write_text("""
        @font-face {
          font-family: "Local Display";
          src: url("https://example.org/remote.ttf"), url("local.ttf");
          font-weight: bold;
        }
        :root { --font-display: "Local Display"; }
    """)
    (root / "styles.css").write_text('@import url("fonts.css");')
    config = replace(
        config,
        theme=replace(
            config.theme, overrides=replace(config.theme.overrides, styles="theme/styles.css")
        ),
    )
    live = social_theme(config, DocsTheme.from_docs_config(config))
    assert live.display == font_data
    assert live.logo
    frozen = tmp_path / "frozen"
    _freeze_assets(frozen, app_root=config.root, theme_id=config.theme.id, skin_pack=None)
    assert (frozen / "assets/branding/mark.png").read_bytes() == logo.read_bytes()
    logo.unlink()
    assert social_theme(config, DocsTheme.from_docs_config(config, frozen_dir=frozen)) == live


@pytest.mark.parametrize("layout", ["docs", "vanilla"])
def test_published_kit_controls_card_and_frozen_identity(tmp_path: Path, layout: str) -> None:
    import yaml

    from furatena.catalog.brand import initial_brand
    from furatena.catalog.config import load_docs_config
    from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
    from tests.test_site_settings import app, make_site

    config = make_site(tmp_path, layout)
    root = config.root
    with (root / "docs.yaml").open("a", encoding="utf-8") as stream:
        stream.write("\nextras:\n  og_images: true\n  develop: true\n")
    assert config.brand_path is not None
    kit = yaml.safe_load(config.brand_path.read_text())
    kit["colors"]["light"] = {"background": "#FFFAE8", "accent": "#50108A", "text": "#1D1432"}
    kit["social_pattern"] = "grid"
    kit["fonts"] = {"headings": "Custom", "body": "Reading"}
    kit["font_files"] = {"Custom": "assets/outfit-700.woff2", "Reading": "assets/inter-400.woff2"}
    pack = Path(__file__).parents[1] / "app/theme/site/assets/fonts"
    for rel in kit["font_files"].values():
        (config.brand_path.parent / rel).write_bytes((pack / Path(rel).name).read_bytes())
    config.brand_path.write_text(yaml.safe_dump(kit))
    # A kit owns the identity even if the host site retained legacy branding.
    branding = root / "theme/assets/branding"
    branding.mkdir(parents=True)
    (branding / "apple-touch-icon.png").write_bytes(b"must not be loaded")
    source = root / "docs.yaml"
    live = app(load_docs_config(source))
    style = live.render_context.card_theme
    assert (style.background, style.accent, style.text) == (
        (255, 250, 232),
        (80, 16, 138),
        (29, 20, 50),
    )
    assert style.display != style.sans
    assert style.logo and not style.mark
    assert style.pattern == "grid"
    frozen = tmp_path / "snapshot"
    freeze_catalog(FreezeCatalogOptions(source, root, tmp_path, frozen, workers=1, autodoc=False))
    config.brand_path.write_text(yaml.safe_dump(initial_brand("Later")))
    later = app(load_docs_config(source))
    assert not later.render_context.card_theme.logo
    assert later.render_context.card_theme.mark == "L"
    reader = app(load_docs_config(source), mode=ServeMode.PREVIEW, frozen=frozen)
    assert reader.render_context.card_theme == style
    out = tmp_path / "out"
    export_static_site(
        reader, StaticExportOptions(output_dir=out, site_url=ORIGIN, frozen_dir=frozen)
    )
    exported = _Head(
        (out / "tenants/org/workspaces/field/sites/atlas/doc/index.html").read_text()
    ).fields
    assert exported["og:site_name"] == "Canopy"
    route = urlsplit(exported["og:image"]).path
    data = (out / route.lstrip("/")).read_bytes()
    with Image.open(io.BytesIO(data)) as image:
        colors = {color for _, color in image.getcolors(100_000) or ()}
        assert {(18, 103, 68), style.background, style.text, style.accent} <= colors

    async def exercise() -> None:
        for docs in (live, reader, later):
            async with TestClient(docs.create_app()) as client:
                response = await client.get(route)
                if docs is later:
                    assert response.status == 404
                else:
                    assert response.status == 200
                    assert response.body == data

    asyncio.run(exercise())


def test_system_pages_kit_inherits_site_identity(tmp_path: Path) -> None:
    import yaml

    from furatena.catalog.brand import initial_brand
    from furatena.catalog.config import load_docs_config

    docs = _themed_site(tmp_path)
    root = docs.config.root
    branding = root / "theme/assets/branding"
    branding.mkdir(parents=True)
    Image.new("RGB", (180, 180), "green").save(branding / "apple-touch-icon.png")
    settings = root / "docs.yaml"
    raw = yaml.safe_load(settings.read_text())
    raw["presentation"].update(skin="vanilla", trusted_capabilities=["scripts"])
    settings.write_text(yaml.safe_dump(raw))

    def build() -> DocsApp:
        return DocsApp(
            load_docs_config(settings), repo_root=tmp_path, serve=docs.serve, autodoc=False
        )

    original = build()
    assert original.render_context.card_theme.logo
    kit = initial_brand("Unused identity")
    kit["inherit_theme"] = True
    kit["system_pages"] = {"404": {"headline": "Find another guide"}}
    (root / "brand").mkdir()
    (root / "brand/brand.yaml").write_text(yaml.safe_dump(kit))
    raw["brand"] = "brand/brand.yaml"
    settings.write_text(yaml.safe_dump(raw))
    inherited = build()
    assert inherited.config.brand is not None and inherited.config.brand.inherit_theme
    assert inherited.config.site.name == BRAND
    assert inherited.render_context.card_theme == original.render_context.card_theme
    kit["social_pattern"] = "contours"
    (root / "brand/brand.yaml").write_text(yaml.safe_dump(kit))
    assert build().render_context.card_theme == replace(
        original.render_context.card_theme, pattern="contours"
    )
    kit["inherit_theme"] = False
    (root / "brand/brand.yaml").write_text(yaml.safe_dump(kit))
    explicit = build()
    assert explicit.config.site.name == "Unused identity"
    style = explicit.render_context.card_theme
    assert not style.logo and style.mark == "U"
    assert style.display != style.sans


def test_patterns_are_distinct_deterministic_and_keep_titles_clear(tmp_path: Path) -> None:
    from furatena.catalog.brand import SOCIAL_PATTERNS
    from furatena.catalog.seo_cards import sample_card

    docs = _themed_site(tmp_path)
    base = docs.render_context.card_theme
    assert base.pattern == "minimal"
    titles, sides, revisions = set(), set(), set()
    for pattern in SOCIAL_PATTERNS:
        style = replace(base, pattern=pattern)
        revisions.add(style.revision)
        sample = sample_card(docs.config, style)
        images = render_images(sample)
        assert render_images(sample) == images
        with Image.open(io.BytesIO(images["png"])) as image:
            titles.add(image.crop((320, 0, 880, 630)).tobytes())
            edge = image.crop((0, 0, 250, 630))
            sides.add(edge.tobytes())
            assert (edge.getcolors(1) is not None) == (pattern == "minimal")
    assert len(titles) == 1
    assert len(revisions) == len(sides) == 5


def test_reviewed_social_art_is_frozen_and_page_art_still_wins(tmp_path: Path) -> None:
    import base64
    from zipfile import ZipFile

    from furatena.catalog.brand import initial_brand
    from furatena.catalog.config import load_docs_config
    from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
    from furatena.catalog.site_settings import operate
    from tests.test_site_settings import app, make_site, payload, subject

    config = make_site(tmp_path)
    path = config.brand_path
    assert path is not None
    source = config.root / "docs.yaml"
    kit = initial_brand("Field manual")
    revision = payload(operate(config, subject(), {"action": "read"}, managed=False))["brand"][
        "revision"
    ]

    def call(action: str, **extra: object):
        return operate(
            config,
            subject(),
            {"action": action, "kind": "brand", "revision": revision, "data": kit, **extra},
            managed=False,
        )

    for bad in ("rings", "", None, ["dots"]):
        kit["social_pattern"] = bad
        response = call("propose")
        assert response.status == 422 and "social_pattern" in response.text
    kit["social_pattern"] = "dots"
    kit["social_image"] = "assets/icon.svg"
    assert call("preview").status == 422
    kit["social_image"] = "assets/card.png"
    image = path.parent / "assets/card.png"
    Image.new("RGB", (200, 200), "blue").save(image)
    assert call("propose").status == 422
    Image.new("RGB", (1200, 630), "blue").save(image)
    samples = payload(call("preview", social=True))["social"]
    assert "social_image" not in path.read_text()
    with ZipFile(io.BytesIO(base64.b64decode(payload(call("download"))["archive"]))) as archive:
        assert archive.read("brand/assets/card.png") == image.read_bytes()
    proposal = payload(call("propose"))["id"]
    assert call("approve", id=proposal, confirmed=True).status == 200
    assert payload(call("read"))["brand"]["previews"]["assets/card.png"].endswith(".png")
    frozen = tmp_path / "frozen"
    freeze_catalog(
        FreezeCatalogOptions(source, config.root, tmp_path, frozen, workers=1, autodoc=False)
    )
    path.write_text(json.dumps(initial_brand("Later")))
    image.unlink()
    reader = app(load_docs_config(source), mode=ServeMode.PREVIEW, frozen=frozen)
    theme = reader.render_context.card_theme
    assert theme.pattern == "dots"
    directory = reader.config.theme_dir / "social"
    directory.mkdir(parents=True)
    Image.new("RGB", (1200, 630), "green").save(directory / "default.png")
    Image.new("RGB", (1200, 630), "red").save(directory / "card.png")
    for url in ("/doc/", "/"):
        node = reader.catalog.get_path(url)
        assert node is not None
        outputs = render_images(page_card(reader.config, node, theme))
        if url == "/doc/":
            assert outputs == {key: base64.b64decode(data) for key, data in samples.items()}
        with Image.open(io.BytesIO(outputs["png"])) as art:
            assert art.getpixel((600, 315)) == ((255, 0, 0) if url == "/" else (0, 0, 255))


def test_preview_failure_keeps_the_previous_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from furatena.catalog import static_export
    from furatena.catalog.exceptions import ExportError

    docs = _site(tmp_path)
    out = tmp_path / "out"
    options = StaticExportOptions(output_dir=out, site_url=ORIGIN)
    export_static_site(docs, options)
    before = (out / "index.html").read_bytes()
    render = static_export.render_images

    def broken(*args, **kwargs):
        return {**render(*args, **kwargs), "jpg": b"invalid"}

    damaged = before.replace(b"twitter:card", b"missing:card")
    (out / "index.html").write_bytes(damaged)
    finalize = static_export._finalize_static_html

    def missing_card(*args, **kwargs):
        return finalize(*args, **kwargs).replace("twitter:card", "missing:card")

    # Damage invalidates cached HTML. If the freshly rendered repair is also
    # invalid, preview validation must abort without publishing the staging tree.
    with monkeypatch.context() as patch:
        patch.setattr(static_export, "_finalize_static_html", missing_card)
        with pytest.raises(ExportError, match="twitter:card"):
            export_static_site(docs, replace(options, incremental=True))
    assert (out / "index.html").read_bytes() == damaged
    export_static_site(docs, replace(options, incremental=True))
    before = (out / "index.html").read_bytes()
    assert b"twitter:card" in before and b"missing:card" not in before

    monkeypatch.setattr(static_export, "render_images", broken)
    with pytest.raises(ExportError, match=r"Link preview check failed.*social-image"):
        export_static_site(docs, replace(options, incremental=False))
    assert (out / "index.html").read_bytes() == before
    assert all(card.read_bytes().startswith(b"\xff\xd8") for card in (out / "og").glob("*.jpg"))


def test_recheck_staged_previews(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from furatena.catalog.preview_audit import main

    out = tmp_path / "out"
    base = ORIGIN + "/manual"
    export_static_site(_site(tmp_path), StaticExportOptions(output_dir=out, site_url=base))
    args = [str(out), "--site-url", base]
    assert main(args) == 0
    path = out / "guides/start/index.html"
    html = path.read_text()
    home = _Head((out / "index.html").read_text()).fields
    fields = _Head(html).fields
    for changed, reason in (
        ("<head></head>", "og:title"),
        (html.replace('property="og:title"', 'name="og:title"'), 'property="og:title"'),
        (html.replace('rel="canonical"', 'rel="alternate"'), "canonical"),
        (
            html.replace("</head>", '<meta name="twitter:title" content="Again"></head>'),
            "duplicate-social-tag",
        ),
        (
            html.replace('name="twitter:title" content="', 'name="twitter:title" content="Other '),
            "twitter:title",
        ),
        (html.replace(fields["og:image"], home["og:image"]), "distinct"),
        (html.replace(fields["og:image"], ORIGIN + "/og/other.png"), "absolute"),
        (html.replace(fields["og:image"], base + "/og/../outside.png"), "absolute"),
    ):
        path.write_text(changed)
        assert main(args) == 1
        assert reason in capsys.readouterr().err
    path.write_text(html)
    assert main([*args, "--extra-page", "gallery.html"]) == 1
    assert "gallery.html" in capsys.readouterr().err
    shard = next((out / "sitemaps").glob("*.xml"))
    shard.write_text(shard.read_text().replace("/guides/start/", "/missing/"))
    assert main(args) == 1
    assert "/guides/start/" in capsys.readouterr().err


def test_audit_accepts_text_only_social_tags_when_preview_images_are_off(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text(f"""
<head>
<title>Docs</title>
<meta name="description" content="Docs home">
<link id="fura-doc-canonical" rel="canonical" href="{ORIGIN}/">
<meta property="og:title" content="Docs">
<meta property="og:description" content="Docs home">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Docs">
<meta property="og:url" content="{ORIGIN}/">
</head>""")
    audit = audit_static_artifacts(tmp_path, site_url=ORIGIN, base_path="")
    assert not [f for f in audit.findings if "social-tag" in f.code]


def _preview_pages(out: Path) -> dict[str, str]:
    catalog = json.loads((out / "catalog.json").read_text())
    pages = {}
    for item in catalog["pages"]:
        route = item["url"].removeprefix("/manual")
        pages[route] = "website" if route == "/" else "article"
    return pages


def _preview_error(out: Path, pages: dict[str, str], workers: str, monkeypatch) -> str | None:
    from furatena.catalog.preview_audit import verify_previews

    monkeypatch.setenv("FURA_EXPORT_WORKERS", workers)
    try:
        verify_previews(out, ORIGIN + "/manual", pages)
    except ValueError as exc:
        return str(exc)
    return None


@pytest.mark.parametrize("damage", ["early-image", "early-image-and-later-head", "later-image"])
def test_parallel_preview_check_reports_the_serial_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str
) -> None:
    out = tmp_path / "out"
    base = ORIGIN + "/manual"
    export_static_site(_site(tmp_path), StaticExportOptions(output_dir=out, site_url=base))
    pages = _preview_pages(out)
    ordered = sorted(pages)
    first = out / "index.html"
    last_route = ordered[-1].strip("/")
    last = out / last_route / "index.html"
    image = _Head(first.read_text()).fields["og:image"]
    image_path = out / "og" / image.rsplit("/", 1)[-1]
    if damage in ("early-image", "early-image-and-later-head"):
        image_path.write_bytes(b"not an image")
    if damage == "early-image-and-later-head":
        last.write_text("<head></head>")
    if damage == "later-image":
        later = _Head(last.read_text()).fields["og:image"]
        (out / "og" / later.rsplit("/", 1)[-1]).write_bytes(b"not an image")

    serial = _preview_error(out, pages, "1", monkeypatch)
    parallel = _preview_error(out, pages, "4", monkeypatch)
    assert serial is not None
    assert parallel == serial
