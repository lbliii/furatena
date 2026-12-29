"""The default starter's editable lessons and the patterns they demonstrate."""

from __future__ import annotations

import json

from furatena.project.render import base_values, fill, template
from furatena.project.spec import DEFAULT_SPEC, ROOT_LAYOUT

COUNT_EXAMPLE = """```python
print(len(["write", "preview"]))
```

```output
2
```"""

_CARDS = """:::{cards}
:columns: 1-2

:::{card} Edit a guide
:link: /docs/get-started/
Add a step and find it in search.
:::{/card}

:::{card} Check a guide
:link: /docs/guides/check-a-guide/
Find a broken bookmark before you publish.
:::{/card}

:::{/cards}"""

_STEPS = """:::{steps}

:::{step} Open the guide
Open `content/docs/guides/write-a-guide.md` in your editor.
:::{/step}

:::{step} Add the section
Copy the Markdown below to the end of the file. Leave a blank line above the heading and save.
:::{/step}

:::{/steps}"""

_TIP = """:::{tip}
If the section already exists, change `reports` to `receipts` in both places instead.
Keep the heading so the bookmark still works.
:::"""

_WARNING = """:::{warning}
A successful build can still break a bookmark. Rebuild after each edit so the
check reads the latest HTML.
:::"""

_TABS = """::::{tabs}
:::{tab} Live preview
Run this in the project folder. Open the printed address and leave the server running.

```sh
@@SERVE@@
```
:::{/tab}
:::{tab} Static site
Open `http://127.0.0.1:8001/` after starting the server. After later edits, rebuild in a second terminal and refresh the browser.

```sh
@@BUILD@@
uv run python -m http.server 8001 --bind 127.0.0.1 --directory public
```
:::{/tab}
::::{/tabs}"""


def tutorial_pages(name: str) -> dict[str, str]:
    """Keep every copyable example identical to the block used in its lesson."""
    commands = base_values(DEFAULT_SPEC, ROOT_LAYOUT)
    title = (
        "Make your first edit with Furatena" if name == "Documentation" else f"Welcome to {name}"
    )
    values = {
        **commands,
        "PREVIEW_EVALS": DEFAULT_SPEC.run(
            "evals --questions questions.json --public-dir .docs-cache/preview/manual"
        ),
        "TITLE": json.dumps(title),
        "HEADING": title,
        "CARDS": _CARDS,
        "COUNT_EXAMPLE": COUNT_EXAMPLE,
        "STEPS": _STEPS,
        "TIP": _TIP,
        "WARNING": _WARNING,
        "TABS": fill(_TABS, commands),
    }
    pages = {
        "_index": "home",
        "docs/_index": "docs",
        "docs/get-started": "get-started",
        "docs/guides/_index": "guides",
        "docs/guides/check-a-guide": "check-a-guide",
        "docs/guides/make-it-yours": "make-it-yours",
        "docs/reference/_index": "reference",
        "docs/reference/examples": "examples",
    }
    return {
        f"content/{path}.md": fill(template(f"starter-{lesson}.md"), values)
        for path, lesson in pages.items()
    }
