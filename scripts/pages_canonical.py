"""Prefer the live Furatena site on mirrored Pages articles after export checks."""

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

PAGES = "https://lbliii.github.io/furatena/"
SITE = "https://furatena.dev/"
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def _save(path: Path, node: ET.Element) -> None:
    if len(node):
        ET.ElementTree(node).write(
            path, encoding="utf-8", xml_declaration=True, default_namespace=NS[1:-1]
        )
    else:
        path.unlink()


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
    for entry in list(catalog.getroot()):
        shard = shards[entry.findtext(NS + "loc", "")]
        tree = ET.parse(shard)
        for url in list(tree.getroot()):
            old = url.findtext(NS + "loc", "")
            new = SITE + old.removeprefix(PAGES)
            if old not in local or new not in live:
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
            tree.getroot().remove(url)
        _save(shard, tree.getroot())
        if not shard.exists():
            catalog.getroot().remove(entry)
    _save(index, catalog.getroot())
    if not index.exists():
        robots = root / "robots.txt"
        robots.write_text(
            robots.read_text(encoding="utf-8")
            .replace("Sitemap: " + PAGES + "sitemap.xml", "")
            .rstrip()
            + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    prefer_live(Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]])
