"""Console entry point for ``fura``: check the runtime, then dispatch."""

from __future__ import annotations


def main(argv: list[str] | None = None) -> None:
    from furatena.project.runtime import require_free_threading

    require_free_threading()
    from furatena.cli.main import main as dispatch

    dispatch(argv)


if __name__ == "__main__":
    main()
