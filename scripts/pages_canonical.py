"""Prefer the live Furatena site on mirrored Pages articles after export checks."""

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

PAGES = "https://lbliii.github.io/furatena/"
SITE = "https://furatena.dev/"
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def prefer_live(root: Path, snapshots: list[Path]) -> None:
    """Only use remote locations for membership checks against local public paths."""
    live = {node.text for path in snapshots for node in ET.parse(path).iter(NS + "loc")}
    if SITE not in live:
        raise ValueError("Missing furatena.dev homepage in the live sitemaps")
    local = {
        PAGES + path.parent.relative_to(root).as_posix() + "/": path
        for path in root.rglob("index.html")
    }
    local[PAGES] = root / "index.html"
    index = root / "sitemap.xml"
    catalog = ET.parse(index)
    shards = {PAGES + "sitemaps/" + p.name: p for p in (root / "sitemaps").glob("*.xml")}
    # The public export is also the inventory for clients of this mirror.
    # Advertise only Pages-exclusive URLs to crawlers via robots.txt.
    exclusive = ET.Element(NS + "urlset")
    for entry in catalog.getroot():
        shard = shards[entry.findtext(NS + "loc", "")]
        tree = ET.parse(shard)
        for url in tree.getroot():
            old = url.findtext(NS + "loc", "")
            new = SITE + old.removeprefix(PAGES)
            if old not in local or new not in live:
                exclusive.append(url)
                continue
            path = local[old]
            html = path.read_text(encoding="utf-8")
            for prefix in (
                'id="fura-doc-canonical" rel="canonical" href=',
                'id="fura-doc-og-url" property="og:url" content=',
            ):
                original = f'{prefix}"{old}"'
                if html.count(original) != 1:
                    raise ValueError(f"Unexpected metadata in {path}: {prefix}")
                html = html.replace(original, f'{prefix}"{new}"')
            path.write_text(html, encoding="utf-8")
    advertised = ""
    if len(exclusive):
        canonical = root / "sitemap-canonical.xml"
        ET.ElementTree(exclusive).write(
            canonical, encoding="utf-8", xml_declaration=True, default_namespace=NS[1:-1]
        )
        advertised = f"Sitemap: {PAGES}{canonical.name}"
    robots = root / "robots.txt"
    robots.write_text(
        robots.read_text(encoding="utf-8")
        .replace("Sitemap: " + PAGES + "sitemap.xml", advertised)
        .rstrip()
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    prefer_live(Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]])
