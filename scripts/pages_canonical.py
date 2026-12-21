"""Build a separate GitHub Pages compatibility artifact after testing the full export."""

from __future__ import annotations

import html
import shutil
import sys
from pathlib import Path
from urllib.parse import quote

SITE = "https://furatena.dev/"
ROUTES = Path(__file__).resolve().parents[1] / "config" / "pages-redirects.txt"
# Preserve file downloads and machine clients. GitHub Pages cannot send a 301 for these.
DOWNLOADS = {".bin", ".inv", ".json", ".md", ".txt", ".xml", ".jpg", ".png"}


def redirect_page(route: str) -> str:
    """Use a fixed destination. Only the query and fragment come from the browser."""
    target = html.escape(SITE + quote(route.lstrip("/"), safe="/-._~"))
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Furatena documentation has moved</title>
<link rel="canonical" href="{target}">
<meta http-equiv="refresh" content="0; url={target}">
<script>
if (location.search || location.hash) {{
  const target = new URL(document.querySelector('link[rel="canonical"]').href);
  target.search = location.search;
  target.hash = location.hash;
  location.replace(target.href);
}}
</script>
</head>
<body><p>This page has moved to <a href="{target}">{target}</a>.</p></body>
</html>
"""


def build_redirects(root: Path, output: Path, *, routes: Path = ROUTES) -> None:
    """Never copy rendered articles or redirect unknown URLs to the homepage."""
    if not (root / "index.html").is_file() or not (root / "sitemap.xml").is_file():
        raise ValueError(f"Missing static export in {root}")
    if output.resolve().is_relative_to(root.resolve()):
        raise ValueError("Publish to a fresh directory outside the static export")
    paths = routes.read_text(encoding="utf-8").splitlines()
    if "/" not in paths or paths != sorted(set(paths)):
        raise ValueError(f"{routes} must contain sorted, unique routes including /")
    output.mkdir()
    for route in paths:
        if (
            not route.startswith("/")
            or not route.endswith("/")
            or "//" in route
            or set(route.split("/")) & {".", ".."}
            or any(c in route for c in "\\?#%")
        ):
            raise ValueError(f"Invalid legacy path in {routes}: {route!r}")
        page = output / route[1:] / "index.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(redirect_page(route), encoding="utf-8")

    for source in root.rglob("*"):
        if source.is_symlink():
            raise ValueError(f"Unexpected symlink in static export: {source}")
        if (
            source.is_file()
            and source.suffix in DOWNLOADS
            and source.name not in {"robots.txt", "export.manifest.json"}
        ):
            dest = output / source.relative_to(root)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)
    (output / ".nojekyll").touch()
    (output / "robots.txt").write_text("User-agent: *\nAllow: /\n", encoding="utf-8")
    (output / "404.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Page not found</title>'
        '<h1>Page not found</h1><p><a href="https://furatena.dev/search/">'
        "Search the Furatena documentation</a></p></html>\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    build_redirects(Path(sys.argv[1]), Path(sys.argv[2]))
