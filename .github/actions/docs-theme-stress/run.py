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


class Server(http.server.ThreadingHTTPServer):
    # A docs page loads many independent CSS and font files at once.
    request_queue_size = 128


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_request(self, *args, **kwargs) -> None:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library")
    parser.add_argument("pages", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", args.library):
        parser.error("Expected a repository name, without the owner")
    pages = args.pages.resolve()
    for index in ("index.html", "docs/index.html"):
        if not (pages / index).is_file():
            parser.error(f"Missing {pages / index}")
    template = Template(Path(__file__).with_name("theme.toml").read_text())
    with TemporaryDirectory() as temp:
        root = Path(temp) / "www"
        root.mkdir()
        (root / args.library).symlink_to(pages, target_is_directory=True)
        config = Path(temp) / "theme.toml"
        config.write_text(template.substitute(library=args.library))
        handler = functools.partial(Handler, directory=str(root))
        with Server(("127.0.0.1", 0), handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                env = os.environ.copy()
                env.pop("PYTHON_GIL", None)
                subprocess.run(
                    [
                        "uv",
                        "run",
                        "--no-project",
                        "--python",
                        "3.14",
                        "--with",
                        "plume-pages[visual] @ git+https://github.com/lbliii/plume.git@f8105f78a19d5b33d72944ada66980e091dd9e47",
                        "--with",
                        "playwright==1.66.0",
                        "plume",
                        "theme",
                        "stress",
                        "--config",
                        config,
                        "--url",
                        f"http://127.0.0.1:{server.server_port}",
                        "--output",
                        args.output,
                    ],
                    env=env,
                    check=True,
                )
            finally:
                server.shutdown()


if __name__ == "__main__":
    main()
