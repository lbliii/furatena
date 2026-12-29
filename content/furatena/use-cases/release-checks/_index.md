---
title: Catch a search regression before release.
description: A guide can still build after an edit moves the answer. Check that the first search result opens the section your reader needs.
layout: marketing_page
type: doc
weight: 25
draft: false
lang: en
category: product
---

## Does the link still land on the answer?

In [your first guide](/docs/get-started/one-edit/), you added a checkpoint to show how to tell if a command worked. Keep that site running on port 8001. Search for `checkpoint` and open the first result.

::::{tabs}
:::{tab} Expected
Write a guide / Add a checkpoint

**The reader sees how to check**

The link opens at “Add a checkpoint.” After `mkdir reports`, run `ls` and look for `reports`.

```text
/docs/guides/write-a-guide/#add-a-checkpoint
```
:::{/tab}
:::{tab} Changed
Write a guide / Verify the checkpoint

**The heading moves**

Rename the heading to “Verify the checkpoint” and rebuild. The original fragment no longer points to a heading. Even if search still finds the page, the check below fails.
:::{/tab}
:::{tab} Review
Before publishing

**Decide which link to keep**

Restore “Add a checkpoint” to preserve existing links. If the move was intentional, verify the new destination and update the test and any links you maintain.
:::{/tab}
::::{/tabs}

1. **Record the first link** Run the check below before editing. It opens site search in Chromium and follows the first result.
2. **Try the rename** Change the heading in `content/docs/guides/write-a-guide.md`. Run `uv run fura build` and repeat the check.
3. **Verify the fix** Restore the heading and rebuild. Run the check again, then read the passage to confirm the commands still work.

## Check the link without a browser

[Break and repair a guide in a disposable preview](/docs/operations/check-and-lint/#try-a-broken-guide).
The built-in check verifies the destination before Pages uploads the site.
Use the browser check below to verify which result search returns first.

## Run the browser check

Save this as `check_search.py` in `my-docs`. It uses Furatena’s default static search page. If you customize the result links, adapt the selector to your theme.

```python
from playwright.sync_api import sync_playwright

site = "http://127.0.0.1:8001"
expected = site + "/docs/guides/write-a-guide/#add-a-checkpoint"

with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    page = browser.new_page()
    page.goto(site + "/search/?q=checkpoint")
    first = page.locator("#search-results-panel .search-page__result-link").first
    first.click(timeout=10000)
    if page.url != expected:
        raise SystemExit(f"Expected {expected}, got {page.url}")
    page.locator("#add-a-checkpoint").wait_for(timeout=10000)
    print("Found", page.url)
    browser.close()
```

In a second terminal, open `my-docs`. Install Chromium once, then run the script.

```sh
uv run --no-project --with playwright==1.61.0 playwright install chromium
uv run --no-project --with playwright==1.61.0 python check_search.py
```

A passing run prints `Found http://127.0.0.1:8001/docs/guides/write-a-guide/#add-a-checkpoint`. A missing result, a different address or a missing heading makes the script exit with an error.

## Run it before each release

Commit the script with your guide. In CI, build and serve the proposed site, wait for the server to respond and run the same check. For a [live preview](/platform/governed-pr-previews/), check the results separately. The server renders different links and may send you to the top of the guide.

This script tests one question you chose. Furatena’s own [retrieval evaluation](/docs/operations/check-and-lint/#retrieval-regression-gate) runs a separate set of questions against MCP search.

[Compare eight searches](/proof/) · [Test your docs](/product/testing/)
