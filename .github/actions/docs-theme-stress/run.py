"""Mount just the staged Pages site under its deployment prefix for Plume."""

import argparse
import functools
import http.server
import os
import re
import subprocess
import threading
from pathlib import Path
from string import Template
from tempfile import TemporaryDirectory

# Keep this file standalone so a consumer can run the same pinned script locally.
THEME = Template("""\
[project]
name = "$library"

[tool.plume.theme]
widths = [390, 1280]
height = 844
schemes = ["light", "dark"]

[tool.plume.theme.pages]
home = { path = "/$library/", ready = "h1", scope = ".fura-root" }
reader = { path = "/$library/docs/", ready = 'body:not(:has([data-fura-nav-src]:not([data-fura-nav-loaded]))) [data-fura-part="article-title"]', scope = ".fura-root" }

[tool.plume.stress]
font = ["--interface", "--book", "--head"]
spacing = ["--space-2", "--space-3", "--space-4", "--ui-space-8", "--ui-space-12", "--ui-space-rem-55", "--ui-space-step-px", "--ui-space-step-rem", "--ui-space-step-em"]
corners = ["--radius-md", "--radius-lg", "--ui-radius-8", "--ui-radius-rem-80", "--ui-radius-rem-100"]
accent = ["--accent"]
""")
TOOLS = [
    "uv",
    "run",
    "--no-project",
    "--python",
    "3.14",
    "--with",
    "plume-pages[visual] @ git+https://github.com/lbliii/plume.git@fff0638b73d816baa94435db395a380ec89ead47",
    "--with",
    "playwright==1.66.0",
]


def export(library: str, destination: Path, release_feed: bool) -> Path:
    publisher = [
        "uv",
        "run",
        "--no-project",
        "--python",
        "3.14t",
        "--with-requirements",
        "site/publisher.txt",
    ]
    env = {**os.environ, "PYTHON_GIL": "0", "FURA_OUTPUT_ROOT": str(destination)}
    subprocess.run(
        [
            *publisher,
            "fura",
            "--app-root",
            "site",
            "build",
            "--full",
            "--workers",
            "2",
            "--base-path",
            f"/{library}",
            "--base-url",
            f"https://lbliii.github.io/{library}",
            *(["--release-feed"] if release_feed else []),
        ],
        env=env,
        check=True,
    )
    # Each project stages its public assets and any library-specific extras.
    subprocess.run([*publisher, "python", "site/verify_pages.py"], env=env, check=True)
    return destination / "pages"


class Server(http.server.ThreadingHTTPServer):
    # A docs page loads many independent CSS and font files at once.
    request_queue_size = 128


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_request(self, *args, **kwargs) -> None:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library")
    parser.add_argument("pages", type=Path, nargs="?")
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--studio", action="store_true", help="Open local Plume Studio")
    parser.add_argument("--release-feed", action="store_true")
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_intermixed_args()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", args.library):
        parser.error("Expected a repository name, without the owner")
    if not args.studio and (not args.pages or not args.output):
        parser.error("Stress checks require a Pages directory and an output directory")
    if args.studio and args.output:
        parser.error("Studio does not take an output directory")
    with TemporaryDirectory() as temp:
        pages = (
            args.pages.resolve()
            if args.pages
            else export(args.library, Path(temp) / "guide", args.release_feed)
        )
        for index in ("index.html", "docs/index.html"):
            if not (pages / index).is_file():
                parser.error(f"Missing {pages / index}")
        root = Path(temp) / "www"
        root.mkdir()
        (root / args.library).symlink_to(pages, target_is_directory=True)
        config = Path(temp) / "theme.toml"
        text = THEME.substitute(library=args.library)
        env = os.environ.copy()
        env.pop("PYTHON_GIL", None)
        command = [*TOOLS, "plume"]
        if args.studio:
            if local := env.get("PLUME"):
                command = [local]
            else:
                subprocess.run([*TOOLS, "playwright", "install", "chromium"], env=env, check=True)
            if Path("site/presentation").is_dir():
                text += '\n[tool.plume.design]\ninclude = ["site/presentation"]\n'
            command.extend(["theme", "studio"])
            for folder in ("docs-theme", "docs-assets"):
                command.extend(["--reference-css", str(pages / folder)])
            if args.no_open:
                command.append("--no-open")
        else:
            command.extend(["theme", "stress", "--output", args.output])
        config.write_text(text)
        handler = functools.partial(Handler, directory=str(root))
        with Server(("127.0.0.1", 0), handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                subprocess.run(
                    [
                        *command,
                        "--config",
                        config,
                        "--url",
                        f"http://127.0.0.1:{server.server_port}",
                    ],
                    env=env,
                    check=True,
                )
            finally:
                server.shutdown()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit(130) from None
