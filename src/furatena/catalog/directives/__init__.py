"""Shared checks for Furatena's native directive handlers."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from patitas.nodes import Block


def require_group_items(name: str, children: Sequence[Block]) -> None:
    """Reject unconverted shorthand on Patitas versions without compact groups."""
    from patitas.errors import DirectiveContractError
    from patitas.nodes import Heading, List

    for child in children:
        if isinstance(child, (Heading, List)):
            raise DirectiveContractError(
                name,
                "This syntax needs compact group support. Install a compatible Patitas build "
                "or use explicit child directives.",
                child.location.lineno,
            )
