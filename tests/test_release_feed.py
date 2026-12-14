"""Release metadata travels with public documents through freeze and static export."""

import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

from furatena.cli.main import run_command
from tests.support import write_mounts_yaml

URL = "https://example.org/manual"


def test_release_feed_is_opt_in_and_respects_the_public_projection(tmp_path: Path) -> None:
    site = tmp_path / "site"
    site.mkdir()
    source = tmp_path / "content"
    (source / "docs").mkdir(parents=True)
    (source / "docs/start.md").write_text("---\ntitle: Welcome\n---\nHi")
    (source / "releases").mkdir()
    for name, fields in [
        ("1.2.0", "date: 2026-12-13"),
        ("1.1.0", "date: '2026-02-16'"),
        ("secret", "visibility: private\ndate: 2026-12-11"),
        ("next", "draft: true\ndate: 2026-12-10"),
        ("undated", "date: invalid"),
    ]:
        (source / f"releases/{name}.md").write_text(
            f"---\ntitle: Release {name} & fixes\ntype: doc\n{fields}\n---\nNotes"
        )
    write_mounts_yaml(site / "mounts.yaml", source, mount_id="guide")
    (site / "docs.yaml").write_text(
        "site:\n  name: Manual\ntheme:\n  id: furatena\nmounts: mounts.yaml\n"
    )
    command = ["--app-root", str(site), "export", "--base-url", URL, "--fresh"]
    run_command(command)
    out = site / "public"
    feed = out / "rss.xml"
    page = out / "releases/1.2.0/index.html"
    assert not feed.exists()
    assert "application/rss+xml" not in page.read_text()
    block = re.search(r'id="fura-doc-jsonld"[^>]*>(.*?)</script>', page.read_text(), re.S)
    assert block and json.loads(block[1])["datePublished"] == "2026-12-13"
    assert "datePublished" not in (out / "releases/undated/index.html").read_text()
    run_command([*command, "--release-feed", "--incremental"])
    assert 'type="application/rss+xml" href="/manual/rss.xml"' in page.read_text()
    items = ET.parse(feed).findall("channel/item")
    assert [item.findtext("link") for item in items] == [
        f"{URL}/releases/1.2.0/",
        f"{URL}/releases/1.1.0/",
    ]
    assert items[0].findtext("title") == "Release 1.2.0 & fixes"
    assert items[0].findtext("guid") == "/manual/releases/1.2.0/"
    assert items[0].findtext("pubDate") == "Sun, 13 Dec 2026 00:00:00 +0000"
    assert "rss.xml" in (out / "export.manifest.json").read_text()
    first = feed.read_bytes()
    run_command([*command, "--incremental", "--release-feed"])
    assert feed.read_bytes() == first
    release = source / "releases/1.2.0.md"
    release.write_text(release.read_text().replace("2026-12-13", "2026-12-14"))
    run_command([*command, "--incremental", "--release-feed"])
    block = re.search(r'id="fura-doc-jsonld"[^>]*>(.*?)</script>', page.read_text(), re.S)
    assert block and json.loads(block[1])["datePublished"] == "2026-12-14"
    assert ET.parse(feed).findtext("channel/item/pubDate") == "Mon, 14 Dec 2026 00:00:00 +0000"
    run_command([*command, "--incremental"])
    assert not feed.exists()
    assert "application/rss+xml" not in page.read_text()
