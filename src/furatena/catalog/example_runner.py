"""Disposable workers for reviewed examples. Isolation here is not a security sandbox."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple


class Outcome(NamedTuple):
    status: str
    reason: str = ""


# Only import names sent by the parent. Do not send the example to this worker.
_PROBE = """
import contextlib, json, sys
results = []
with contextlib.redirect_stdout(sys.stderr):
    for module, name in json.load(sys.stdin):
        try:
            loaded = __import__(module, fromlist=[name] if name else [])
            if name:
                getattr(loaded, name)
        except AttributeError:
            results.append(["failed", f"{module} does not export {name}. Check the import in this example."])
        except ModuleNotFoundError as e:
            status = "failed" if e.name == module and "." in module else "blocked"
            results.append([status, f"Cannot load {e.name}. Check the installed version and dependencies."])
        except (Exception, SystemExit) as e:
            results.append(["blocked", f"Import raised {type(e).__name__}. Check the installed package."])
        else:
            results.append(["passed",""])
print(json.dumps(results))
"""


def _worker(python: str, program: str, payload: str, timeout: float) -> tuple[int, str]:
    """Avoid project imports, inherited credentials and echoing example output in diagnostics."""
    with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryFile() as output:
        env = {"HOME": directory, "PATH": str(Path(python).parent) + os.pathsep + os.defpath}
        if "SYSTEMROOT" in os.environ:
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        with subprocess.Popen(
            [python, "-I", "-B", "-X", "utf8", "-c", program],
            cwd=directory,
            env=env,
            stdin=subprocess.PIPE,
            stdout=output,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        ) as worker:
            try:
                worker.communicate(payload.encode(), timeout=timeout)
            except subprocess.TimeoutExpired:
                if os.name == "posix":
                    try:
                        os.killpg(worker.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        worker.wait()
                else:
                    worker.kill()
                worker.wait()
                return -1000, "Execution timed out. Check for blocking calls."
        if worker.returncode:
            return (
                worker.returncode,
                f"Worker exited with status {worker.returncode}. Reproduce in the selected environment.",
            )
        output.seek(0)
        data = output.read(1_048_577)
        if len(data) > 1_048_576:
            return -1001, "Output exceeded 1 MiB."
        return 0, data.decode("utf-8", errors="replace")


def check_imports(python: str, refs: list[tuple[str, str]], timeout: float) -> list[Outcome]:
    """Check each distinct import once, reporting failures at all use sites."""
    status, output = _worker(python, _PROBE, json.dumps(refs), timeout)
    if status:
        return [Outcome("blocked", output)] * len(refs)
    results = json.loads(output)
    if (
        not isinstance(results, list)
        or len(results) != len(refs)
        or not all(
            isinstance(pair, list)
            and len(pair) == 2
            and pair[0] in ("passed", "failed", "blocked")
            and isinstance(pair[1], str)
            for pair in results
        )
    ):
        raise ValueError(
            "The import worker returned invalid results. Check the selected Python executable."
        )
    return [Outcome(*pair) for pair in results]


class _Indentation(HTMLParser):
    """Track class membership for visible characters, across nested syntax token spans."""

    def __init__(self, tag: str, css: str) -> None:
        super().__init__()
        self.tag = tag
        self.css = css
        self.stack: list[bool] = []
        self.lines: list[list[tuple[str, bool]]] = [[]]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == self.tag:
            self.stack.append(self.css in (dict(attrs).get("class") or "").split())

    def handle_endtag(self, tag: str) -> None:
        if tag == self.tag and self.stack:
            self.stack.pop()

    def handle_data(self, data: str) -> None:
        active = any(self.stack)
        for char in data:
            if char == "\n":
                self.lines.append([])
            else:
                self.lines[-1].append((char, active))


def _check_indent(output: str, claim: tuple[str, str, int, bool]) -> str:
    tag, css, index, include = claim
    parser = _Indentation(tag, css)
    parser.feed(output)
    parser.close()
    line = parser.lines[index - 1] if 0 < index <= len(parser.lines) else []
    first = next((i for i, (c, _) in enumerate(line) if not c.isspace()), None)
    if not first or not line[first][1]:
        return f"Expected an indented line {index} with text inside {tag}.{css}."
    inside = sum(marked for _, marked in line[:first])
    if inside != (first if include else 0):
        return f"{inside} of {first} indentation characters are inside {tag}.{css} on line {index}."
    return ""


def run_example(
    python: str,
    code: str,
    timeout: float,
    expected: str | None,
    indent: tuple[str, str, int, bool] | None,
) -> Outcome:
    """Execute a single reviewed example. Never reuse state across examples."""
    # A caught failure must not leak exception messages or example output to CI logs.
    program = """
import sys
try:
    exec(compile(sys.stdin.read(), "<example>", "exec"), {"__name__": "__main__"})
except AssertionError:
    sys.exit(71)
except ModuleNotFoundError:
    sys.exit(72)
except SystemExit:
    sys.exit(73)
except FileNotFoundError:
    sys.exit(74)
else:
    sys.stdout.write(chr(0))
"""
    status, output = _worker(python, program, code, timeout)
    if status == 71:
        return Outcome("failed", "Example assertion failed.")
    if status == 72:
        return Outcome("blocked", "Missing dependency. Check the selected environment.")
    if status == 73:
        return Outcome("failed", "Example exited before completing.")
    if status == 74:
        return Outcome("blocked", "Missing file or executable. Provide setup in this example.")
    if status:
        return Outcome("failed", output)
    # A successful exit alone can mean the example replaced or terminated the interpreter.
    if not output.endswith("\0"):
        return Outcome("failed", "Example exited before completing.")
    output = output[:-1]
    if expected is not None and output.removesuffix("\n") != expected.removesuffix("\n"):
        return Outcome("failed", "Printed output differs from the documented output.")
    if indent and (error := _check_indent(output, indent)):
        return Outcome("failed", error)
    return Outcome("passed")
