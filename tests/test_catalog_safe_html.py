"""The catalog HTML boundary must preserve standard parser semantics."""

import re
from unittest.mock import patch

import pytest
from kida.template import Markup

from furatena.catalog import safe_html


def test_highlighted_code_is_batched_without_trusting_neighboring_markup() -> None:
    code = '<pre><code><span class="syntax-keyword">if</span> x &lt; y</code></pre>'
    unsafe = (
        '<script>hidden</script><span class="syntax-value" oNclick="bad()">ok</span>'
        '<a href="java&#x73;cript:bad()">no</a><p style="color:red">end</p>'
    )
    result = safe_html.sanitize_rendered_html(code + unsafe + code)
    assert isinstance(result, Markup)
    assert result == code + '<span class="syntax-value">ok</span><a>no</a><p>end</p>' + code

    with patch.object(safe_html._RenderedHTMLSanitizer, "handle_data") as data:
        safe_html.sanitize_rendered_html(code + "<mark>link</mark>" + code)
    assert [call.args[0] for call in data.call_args_list] == [code, "link", code]


@pytest.mark.parametrize(
    "fragment",
    [
        '<span class="x"onmouseover=evil()>ok</span>',
        '<span class="x&amp;y">a&amp;b</span><p id="x">id</p>',
        '<DIV CLASS="t"><br/><img src="x" onerror="bad()"></DIV>',
        '<a href="&#x6a;ava&Tab;script:confirm(1)">link</a>',
        '<a href="https://example.org/?q=&amp;x">ok</a>',
        "<!-- <p>comment</p> --><!doctype html><?ignored?>",
        "<object><p>hidden</p><iframe>nested</iframe></object>",
        '<template><span class="syntax-comment">hidden</span></template>',
        '<script>let x = "<p> &amp;";</script><style>p { color: red }</style>',
        "<textarea><p>text</p>&lt;</textarea><title>&amp;</title>",
        "<p>&amp &lt &bad_ref &#x27 &#34; &nbsp; &#x</p>",
        '<span class="unclosed><script>text</script>',
        "<p>odd < and <<p></><br />&</p>",
        "<script>unfinished<p>still hidden",
    ],
)
def test_catalog_markup_matches_unbatched_html_parser(fragment: str) -> None:
    code = '<div class="rosettes"><span class="syntax-str">x &quot; &lt;</span></div>'
    source = code + fragment + code
    # HTMLParser's normal-text event boundaries with convert_charrefs=False.
    with patch.object(safe_html, "_MARKUP_EVENTS", re.compile("[<&]")):
        expected = safe_html.sanitize_rendered_html(source)
    assert safe_html.sanitize_rendered_html(source) == expected
