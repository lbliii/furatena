"""Grouped help formatter for the top-level Fura CLI."""

from __future__ import annotations

import argparse
from collections import defaultdict

from furatena.cli.commands import COMMANDS
from furatena.cli.commands._shared import CommandCategory


class GroupedHelpFormatter(argparse.HelpFormatter):
    """Render top-level subcommands grouped by their registered CommandCategory."""

    def _format_action(self, action: argparse.Action) -> str:
        if not isinstance(action, argparse._SubParsersAction):
            return super()._format_action(action)

        summaries = {choice.dest: (choice.help or "") for choice in action._choices_actions}
        grouped: dict[CommandCategory, list[tuple[str, str]]] = defaultdict(list)
        for command in COMMANDS:
            if command.name in summaries:
                grouped[command.category].append((command.name, summaries[command.name]))

        width = max(
            (len(name) for items in grouped.values() for name, _ in items),
            default=12,
        )
        col = min(max(width + 4, 20), self._max_help_position)
        parts: list[str] = []
        for category in CommandCategory:
            items = grouped.get(category)
            if not items:
                continue
            parts.append(f"{category.value}:\n")
            for name, summary in items:
                prefix = f"  {name}"
                if summary:
                    pad = " " * max(2, col - len(prefix))
                    parts.append(f"{prefix}{pad}{summary}\n")
                else:
                    parts.append(f"{prefix}\n")
            parts.append("\n")
        return "".join(parts).rstrip("\n") + "\n"
