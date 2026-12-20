"""Contract for search metadata on the project's own Pages mirror."""

from pathlib import Path

import pytest


@pytest.mark.parametrize("mirror_all", [True, False])
def test_prefer_only_shared_public_pages(
    tmp_path: Path, mirror_all: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts.pages_canonical import NS, PAGES, SITE, prefer_live

    maps = tmp_path / "sitemaps"
    maps.mkdir()
    index = tmp_path / "sitemap.xml"
    ns = NS[1:-1]
    index.write_text(
        f'<sitemapindex xmlns="{ns}"><sitemap><loc>{PAGES}sitemaps/docs.xml</loc></sitemap></sitemapindex>'
    )
    robots = tmp_path / "robots.txt"
    robots.write_text(f"User-agent: *\nAllow: /\nSitemap: {PAGES}sitemap.xml\n")
    shard = maps / "docs.xml"
    snapshot = tmp_path / "live.xml"
    for file, host in ((shard, PAGES), (snapshot, SITE)):
        paths = ["", "beta/"] if mirror_all or host == PAGES else [""]
        urls = "".join(f"<url><loc>{host}{path}</loc></url>" for path in paths)
        file.write_text(f'<urlset xmlns="{ns}">{urls}</urlset>')
    for path in ("", "beta/"):
        folder = tmp_path / path
        folder.mkdir(exist_ok=True)
        (folder / "index.html").write_text(
            f'<link id="fura-doc-canonical" rel="canonical" href="{PAGES}{path}"><meta id="fura-doc-og-url" property="og:url" content="{PAGES}{path}"><a href="{PAGES}{path}">Local</a>'
        )
    inventory = index.read_bytes(), shard.read_bytes()
    prefer_live(tmp_path, [snapshot])
    assert (index.read_bytes(), shard.read_bytes()) == inventory
    canonical = tmp_path / "sitemap-canonical.xml"
    page = (tmp_path / "index.html").read_text()
    assert page.count(SITE) == 2
    assert f'<a href="{PAGES}">' in page
    beta = (tmp_path / "beta/index.html").read_text()
    if mirror_all:
        assert SITE + "beta/" in beta
        assert not canonical.exists()
        assert robots.read_text() == "User-agent: *\nAllow: /\n"
    else:
        assert SITE not in beta
        assert PAGES + "beta/" in canonical.read_text()
        assert PAGES + "</loc>" not in canonical.read_text()
        assert robots.read_text().splitlines()[-1] == f"Sitemap: {PAGES}sitemap-canonical.xml"
