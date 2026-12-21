"""AST round-trip checks for frozen Patitas sidecars."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

from patitas.serialization import to_dict

REPO = Path(__file__).resolve().parents[1]
APP_ROOT = REPO / "app"

sys.path.insert(0, str(REPO / "src"))

from dataclasses import replace

from furatena.catalog import ast_store
from furatena.catalog.ast_store import ast_roundtrip_error, document_to_json
from furatena.catalog.check import check_ast_roundtrip
from furatena.catalog.render import DocsRenderer


class TestAstRoundtrip:
    def test_valid_ast_roundtrips(self) -> None:
        renderer = DocsRenderer()
        document, _ = renderer.parse("# Hello\n\nBody.\n")
        assert ast_roundtrip_error(document_to_json(document)) is None

    def test_native_directive_json_matches_existing_sidecars(self) -> None:
        document, _ = DocsRenderer().parse(
            ":::{card} Install\n:link: ./install\n:icon: book\nGo 👀.\n:::{/card}\n"
        )
        expected = json.dumps(to_dict(document), sort_keys=True)
        assert '"_type": "DirectiveOptions"' in expected
        assert document_to_json(document) == expected
        assert ast_store.document_from_json(expected) == document
        for raw in (expected, expected + "\n"):
            with patch.object(
                ast_store, "document_from_json", wraps=ast_store.document_from_json
            ) as decode:
                assert ast_roundtrip_error(raw) is None
                decode.assert_called_once_with(raw)

    def test_normalized_sidecar_is_still_checked(self) -> None:
        document, _ = DocsRenderer().parse("# Before")
        indented = json.dumps(to_dict(document), indent=2)
        with patch.object(
            ast_store, "document_from_json", wraps=ast_store.document_from_json
        ) as decode:
            assert ast_roundtrip_error(indented) is None
            assert decode.call_count == 2
            decode.assert_called_with(document_to_json(document))
        with patch.object(ast_store, "to_json", return_value="{}"):
            assert ast_roundtrip_error(indented) is not None

    def test_invalid_ast_reports_error(self) -> None:
        broken = '{"_type":"Document","children":[{"_type":"Directive","name":"card","options":{"_type":"DirectiveOptions","class_":null}}]}'
        message = ast_roundtrip_error(broken)
        assert message is not None

    def test_check_warns_on_incompatible_frozen_ast(self, tmp_path: Path) -> None:
        from furatena.catalog.loader import DocCatalog

        content = tmp_path / "content"
        docs = content / "docs"
        docs.mkdir(parents=True)
        page = docs / "stale.md"
        page.write_text("---\ntitle: Stale\n---\n# Stale\n", encoding="utf-8")

        catalog = DocCatalog(content, autodoc=False, autodoc_config=None)
        node = catalog.get_by_slug("docs/stale")
        assert node is not None

        broken = '{"_type":"Document","children":[{"_type":"Directive","name":"card","options":{"_type":"DirectiveOptions","class_":null}}]}'
        stale_node = replace(node, ast_json=broken)

        class _StubCatalog:
            nodes = (stale_node,)

        warnings = check_ast_roundtrip(_StubCatalog())
        assert any("frozen AST incompatible" in warning for warning in warnings)


def test_live_ast_is_serialized_only_at_the_json_boundary(tmp_path: Path) -> None:
    from copy import deepcopy
    from dataclasses import asdict

    from furatena.catalog.export import catalog_graph
    from furatena.catalog.loader import DocCatalog
    from furatena.catalog.node_text import document_for_node

    (tmp_path / "guide.md").write_text("# Guide\n\n:::{note} Tip\nUse the guide.\n:::\n")
    with (
        patch.object(ast_store, "document_to_json", wraps=document_to_json) as encode,
        patch("furatena.catalog.sources.adapters.markdown.document_to_json") as eager,
    ):
        catalog = DocCatalog(tmp_path, autodoc=False, auto_reload=True)
        node = catalog.nodes[0]
        document = catalog.ast_documents()[node.node_id]
        assert node.has_ast and document_for_node(node) is document
        assert catalog_graph(catalog)["pages"][0]["ast_path"] == "guide.json"
        assert catalog.search("guide")
        eager.assert_not_called()
        encode.assert_not_called()
        raw = node.ast_json
        encode.assert_called_once_with(document)
        assert raw == document_to_json(document)
        assert document_for_node(node) is document

    assert deepcopy(node) == node
    assert asdict(node)["ast_json"] == raw
    assert replace(node, title="New").ast_json == raw
    assert replace(node, ast_json=raw + "\n").ast_json == raw + "\n"
    assert not replace(node, ast_json=None).has_ast
