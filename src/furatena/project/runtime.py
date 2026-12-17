"""Check that ``fura`` runs on the free-threaded interpreter the project model names."""

from __future__ import annotations

import sys
import sysconfig

from furatena.project.spec import DEFAULT_SPEC


def free_threading_problem() -> str | None:
    """Return why this interpreter cannot run Furatena, or None when it can."""
    check = getattr(sys, "_is_gil_enabled", None)
    spec = DEFAULT_SPEC
    if check is not None and not check():
        return None
    version = ".".join(str(part) for part in sys.version_info[:3])
    if not sysconfig.get_config_var("Py_GIL_DISABLED"):
        reason = f"this is Python {version}, which was built with the GIL"
    else:
        reason = f"the GIL is enabled in free-threaded Python {version}"
    lines = [
        f"fura needs free-threaded Python {spec.runtime.python} ({spec.uv_python}), but {reason}."
    ]
    if sysconfig.get_config_var("Py_GIL_DISABLED"):
        lines.append("Unset PYTHON_GIL, or set PYTHON_GIL=0, and run the command again.")
    lines += [
        "",
        "Start a new site with the runtime uv downloads for you:",
        f"  {spec.install()}",
        "",
        "In an existing site, pin the free-threaded interpreter and run again:",
        f"  uv python pin {spec.uv_python}",
        f"  uv run {spec.cli} serve",
    ]
    return "\n".join(lines)


def require_free_threading() -> None:
    """Exit with a clear message when the interpreter is not free-threaded."""
    problem = free_threading_problem()
    if problem is not None:
        print(problem, file=sys.stderr)
        raise SystemExit(2)
