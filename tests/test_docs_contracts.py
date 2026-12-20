"""Documentation contract tests exercise the installed command surface."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from furatena.cli.main import main, run_command


def check(tmp_path, content, *args):
    path = tmp_path / "guide.md"
    path.write_text(content, encoding="utf-8")
    result = run_command(["contracts", str(path), *args])
    assert result is not None
    return result


def test_inspection_and_probes_never_run_the_example(tmp_path, monkeypatch):
    target = tmp_path / "executed"
    code = f"""# Guide

```python
from collections import Counter
from collections import Counter as Counts
from other_example import Widget
open({str(target)!r}, 'w').close()
assert False
```
"""

    def unexpected(*a, **kw):
        pytest.fail("inspection launched a worker")

    with monkeypatch.context() as patch:
        patch.setattr("subprocess.Popen", unexpected)
        plan = check(tmp_path, code)
    assert plan.ok and plan.data["summary"]["pending"] == 4
    result = check(tmp_path, code, "--probe", "collections")
    assert result.ok and not target.exists()
    summary = result.data["summary"]
    assert summary["unique_imports"] == 2 and summary["probed_imports"] == 1
    assert summary["probed_occurrences"] == 2 and summary["pending"] == 2
    assert not check(tmp_path, code, "--strict").ok


def test_misplaced_binding_uses_the_parser_and_the_adjacent_sibling(tmp_path):
    text = """Use `let:name` on `{% call %}`:

```kida
{% call panel() %}
{% slot footer let:price %}{{ price }}{% end %}
{% end %}
```"""
    result = check(tmp_path, text)
    assert result.exit_code == 2 and "on slot" in result.diagnostics[0].message
    assert result.diagnostics[0].line == 1
    assert result.data["contracts"][0]["example_line"] == 3
    corrected = check(tmp_path, text.replace("on `{% call", "on `{% slot"))
    assert corrected.ok and corrected.data["summary"]["passed"] == 1
    assert not check(tmp_path, text.replace(":", ":\n\n## Elsewhere")).data["contracts"]


def test_wrong_export_is_distinct_from_missing_dependency(tmp_path):
    result = check(
        tmp_path,
        """---
title: Import
---

```python
from collections import (
    Counter,
    no_such_export,
)
import missing_docs_fixture
```
""",
        "--probe",
        "collections",
        "--probe",
        "missing_docs_fixture",
    )
    assert result.exit_code == 2
    assert [d.line for d in result.diagnostics] == [8, 10]
    assert [c["status"] for c in result.data["contracts"]] == [
        "passed",
        "passed",
        "failed",
        "blocked",
    ]
    assert "no_such_export" in result.diagnostics[0].message


def test_indentation_claim_compares_visible_column_membership(tmp_path):
    code = """The result highlights a line.
Put a mark with class `changed` around the second line, including its indentation.

```python
print('one\\n  <mark class="active changed"><b>two</b></mark>')
```"""
    result = check(tmp_path, code, "--run")
    assert result.diagnostics[0].line == 2
    assert not result.ok and "0 of 2" in result.diagnostics[0].message
    assert check(tmp_path, code.replace("including", "excluding"), "--run").ok
    assert check(tmp_path, code.replace("  <mark", "<mark").replace("><b>", ">  <b>"), "--run").ok


def test_tabs_are_scanned_and_literal_examples_are_ignored(tmp_path):
    text = """::::{tab-set}
:::{tab-item} Python

```python
assert 1 + 2 == 3
```
:::
::::

````markdown
```python
assert False
```
````

```python skip
assert False
```
"""
    result = check(tmp_path, text, "--run")
    assert result.ok and result.data["summary"]["examples"] == 1
    assert result.data["summary"]["skipped"] == 1


def test_execution_is_fresh_and_does_not_expose_environment_or_output(tmp_path, monkeypatch):
    monkeypatch.setenv("DOC_TEST_CREDENTIAL", "DO-NOT-ECHO")
    text = """```python contract
import os
assert 'DOC_TEST_CREDENTIAL' not in os.environ
open('marker','w').close()
```

```python
import os
assert not os.path.exists('marker')
print("DO-NOT-ECHO")
```
```output
expected
```
"""
    result = check(tmp_path, text, "--run", "--probe", "os", "--python", sys.executable)
    assert result.exit_code == 2 and result.data["summary"]["failed"] == 1
    assert "Printed output" in result.diagnostics[0].message
    assert "DO-NOT-ECHO" not in json.dumps(result.to_dict())
    assert check(
        tmp_path,
        text.replace('print("DO-NOT-ECHO")', 'print("expected")'),
        "--run",
        "--probe",
        "os",
        "--strict",
    ).ok


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ("assert False, 'private'", "assertion failed"),
        ("print(3)\n# Output: 5", "Printed output differs"),
        ("if :", "not valid standalone"),
        ("import os\nos._exit(0)", "exited before"),
        ("raise SystemExit(0)", "exited before"),
        ("import time\ntime.sleep(15)", "timed out"),
    ],
)
def test_declared_contract_fails_closed(tmp_path, body, reason):
    result = check(
        tmp_path,
        f"```python contract\n{body}\n```",
        "--run",
        "--timeout",
        "0.7" if "sleep" in body else "10",
    )
    assert result.exit_code == 2 and reason in result.diagnostics[0].message
    assert "private" not in result.diagnostics[0].message


def test_partial_examples_empty_selections_and_invalid_inputs(tmp_path):
    text = "```python\nassert response.ok\n```\n\n```python\nreturn 2\n```"
    result = check(tmp_path, text)
    assert result.ok and result.data["summary"]["needs_setup"] == 1
    assert result.data["summary"]["pending"] == 2
    assert check(tmp_path, text, "--run").exit_code == 2
    assert check(tmp_path, "# Plain", "--strict").exit_code == 2
    assert check(tmp_path, "# Plain", "--probe", "absent").exit_code == 2
    assert check(tmp_path, text, "--probe", "not;code").exit_code == 3
    assert check(tmp_path, text, "--timeout", "nan").exit_code == 3


def test_cli_json_is_parseable_from_a_standalone_directory(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    Path("example.md").write_text("```python\nprint('ok')\n# Output: ok\n```")
    Path(".hidden").mkdir()
    Path(".hidden/no.md").write_text("```python\nassert False\n```")
    main(["contracts", ".", "--run", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] and data["data"]["summary"]["files"] == 1
    assert data["data"]["summary"]["examples"] == 1
