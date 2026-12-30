---
title: Test the examples in a guide
description: Find imports that moved, run reviewed examples and tell a missing fixture from a broken promise.
weight: 46
type: doc
lang: en
category: operations
tags: [documentation, examples, ci]
owner: docs-product
reviewed_at: "2026-12-20"
---

# Test the examples in a guide

A reader copies a working example. The next release moves one import. The guide
still builds, but the reader gets an error on the first line.

Run `fura contracts` on a Markdown file or directory. You can use it outside a
Furatena project. Start with a local copy of the guide, before you run any of its code.

Check for the command with `fura contracts --help`. If your installed version lacks it, run `uv run fura contracts` from a current Furatena source checkout and pass the absolute path to your guide.

## Try it in one file

Choose **Run** to count the window seats in the browser. Change the middle
seat to `"window"` and run it again. The count changes from 2 to 3.

```python
seats = ["window", "aisle", "window"]
print(seats.count("window"))
```

## Check the same count locally

Save this example as `guide.md`, including both fences.

````markdown
# Count the seats

```python
from collections import Counter

seats = Counter(["window", "aisle", "window"])
assert seats["aisle"] == 1
print(seats["window"])
```

```output
2
```
````

```sh
fura contracts guide.md
```

Furatena checks Python syntax and shows two pending checks. One checks that
Python exports `Counter`. The other runs the example and compares what it prints
with the output block.

## Check a package

```sh
fura contracts guide.md --probe collections
```

The import check loads the installed package and the submodules named in the guide.
Use it with packages you trust. It skips the rest of the example. Change `Counter`
to `Countre` and run the command again. The report points to the import line.

For a release check, install the wheel in a separate environment. Pass the path
to its Python executable with `--python`. Use the import name after `--probe`,
even when the distribution has a different name. Repeat the flag for another package.

## Verify the result

Restore `Counter`. Review the Python code, then run it.

```sh
fura contracts guide.md --probe collections --run --strict
```

Change the expected output from `2` to `3`. The command now fails even though
the example still runs. Restore the correct value before publishing.

**Run only code you trust.** Each example gets a fresh Python process in a
temporary directory. It can still read files, use the network and start programs.
Keep execution off unreviewed contributions. A normal build never runs examples.

## What Furatena infers

| Evidence in the guide | What gets checked |
| --- | --- |
| A Python or `py` fence | Whether it compiles on the Python running Furatena |
| A top-level import from a selected package | Whether the selected interpreter can load the module and import the name |
| A top-level `assert` | Whether the example completes with its assertions intact |
| A following `output` fence or a final `print` followed by `# Output: …` | Printed text, ignoring one final newline |
| A Kida binding described as `let:name` on a tag | Whether the demonstrated placement agrees with the prose, using Furatena’s Kida parser |
| A line described as wrapped by a tag and class, including or excluding indentation | Whether the leading spaces appear inside that element in the printed HTML |

The last two checks recognize narrow wording patterns in the paragraph before
the example. They cannot infer an arbitrary promise from a paragraph.
Furatena keeps examples in directive tabs separate. A local variable in one
fence does not carry over to the next.

## Write a contract when the result matters

If the example has no visible assertion or expected output, use a
`python contract` fence to require successful execution. For a stronger
check, express the reader's intended result as an assertion. Give the example
its own inputs. For example, this checks the visible heading text a reader
expects from a Markdown outline.

```python contract
from patitas import Heading, extract_text, parse

heading = parse("## Read **this** first").children[0]
assert isinstance(heading, Heading)
assert extract_text(heading) == "Read this first"
```

Use `python skip` for an intentional counterexample. The report counts skipped
fences separately. A fence with missing setup can stay pending. For example,
`assert response.ok` needs the code that creates `response`.

## Use the report in CI

```sh
fura contracts guide.md --probe collections --run --strict --json
```

Look in `data.contracts` for the file, line, check, status and reason. A
failed assertion calls for reviewing the code or the claim. A blocked check
needs a dependency, file or executable first. Both stop the command.
Without `--strict`, pending checks are informational. Strict mode also
rejects pending checks and an empty inventory. Asking to run examples when
there are none, or probing a package with no matching imports, fails.

If you see `fura.contracts.input`, check the Markdown path, interpreter and timeout.
The timeout applies to each example and to the import batch.

Start with one guide, then add others as their examples become self-contained.
Use [the documentation quality check](/docs/operations/docs-quality/) for missing
pages and navigation gaps.
