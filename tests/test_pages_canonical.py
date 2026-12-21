"""GitHub Pages retains old paths and downloads without publishing the reader."""

from pathlib import Path

import pytest


def test_redirect_cutover_keeps_old_bookmarks_and_downloads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts.pages_canonical import ROUTES, SITE, build_redirects

    root = tmp_path / "public"
    root.mkdir()
    for filename in ["index.html", "404.html", "robots.txt", "export.manifest.json"]:
        (root / filename).write_text("old article")
    (root / "docs").mkdir()
    (root / "docs/index.html").write_text("old article")
    (root / "docs/preview.html").write_text("unpublished page")
    for filename in ["sitemap.xml", "docs/index.md", "llms.txt", "objects.inv", "catalog.json"]:
        (root / filename).write_bytes(b"raw download")

    output = tmp_path / "redirects"
    build_redirects(root, output)
    paths = ROUTES.read_text().splitlines()
    assert {"/", "/docs/", "/api/", "/shared/", "/search/", "/develop/"}.issubset(paths)
    assert len(list(output.rglob("index.html"))) == len(paths)
    for route in paths:
        html = (output / route[1:] / "index.html").read_text()
        target = SITE + route[1:]
        assert f'<meta http-equiv="refresh" content="0; url={target}">' in html
        assert f'<link rel="canonical" href="{target}">' in html
        assert f'<a href="{target}">' in html
        assert "location.replace(target.href)" in html
        assert "target.search = location.search" in html
        assert "target.hash = location.hash" in html
        assert "old article" not in html

    assert (root / "docs/index.html").read_text() == "old article"
    assert not (output / "docs/preview.html").exists()
    assert not (output / "export.manifest.json").exists()
    assert "refresh" not in (output / "404.html").read_text()
    assert "Sitemap:" not in (output / "robots.txt").read_text()
    assert (output / ".nojekyll").exists()
    for filename in ["sitemap.xml", "docs/index.md", "llms.txt", "objects.inv", "catalog.json"]:
        assert (output / filename).read_bytes() == b"raw download"


@pytest.mark.parametrize(
    "route", ["//other.example/", "/../escape/", "/x/./", "/x%2f/", "/a?b/", "/x#y/"]
)
def test_redirects_require_clean_directory_paths(
    tmp_path: Path, route: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts.pages_canonical import build_redirects

    root = tmp_path / "public"
    root.mkdir()
    (root / "index.html").touch()
    (root / "sitemap.xml").touch()
    routes = tmp_path / "routes"
    routes.write_text(f"/\n{route}\n")
    with pytest.raises(ValueError, match="Invalid legacy path"):
        build_redirects(root, tmp_path / "output", routes=routes)
    with pytest.raises(ValueError, match="outside"):
        build_redirects(root, root / "output")
