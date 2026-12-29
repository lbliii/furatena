"""Serve a fresh public export on loopback for the isolated Plume browser CLI."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from verify.visual_diff import start_threaded_server

ROOT = Path(__file__).resolve().parents[1]


def review(public: Path) -> int:
    if not (public / "index.html").is_file():
        sys.exit("FURA_THEME_EXPORT needs a public Furatena export with index.html")
    server, port = start_threaded_server(public)
    try:
        command = [os.environ.get("PLUME", "plume"), "theme", *sys.argv[1:]]
        command.extend(["--url", f"http://127.0.0.1:{port}"])
        env = os.environ.copy()
        env.pop("PYTHON_GIL", None)  # The isolated CLI can use regular CPython.
        return subprocess.run(command, cwd=ROOT, check=False, env=env).returncode
    except FileNotFoundError:
        sys.exit("Set PLUME to the Plume executable with its visual extra.")
    finally:
        server.shutdown()
        server.server_close()


def main() -> int:
    if current := os.environ.get("FURA_THEME_EXPORT"):
        return review(Path(current).resolve())
    with TemporaryDirectory() as tmp:
        public = Path(tmp) / "public"
        build = subprocess.run(
            [
                str(Path(sys.executable).with_name("fura")),
                "--app-root",
                "app",
                "build",
                str(public),
                "--workers",
                "2",
            ],
            cwd=ROOT,
            stdout=sys.stderr,
            check=False,
        )
        return build.returncode or review(public)


if __name__ == "__main__":
    sys.exit(main())
