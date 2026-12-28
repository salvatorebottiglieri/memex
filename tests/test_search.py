"""CLI subprocess tests for the L0-metadata pass of `memex search`.

The metadata pass reads the `source` row of every URL node and reports which
column matched. The label it reports (`url`, `canonical_key`) is not always the
name of the column the row carries (`source_url`), so a match that only one
column can explain must still return its row instead of a traceback (issue
#162).
"""
from __future__ import annotations

import json

from tests.conftest import _q, _run_memex, register_node


def _memex(store: dict, *args: str):
    return _run_memex(
        [*args, "--db", str(store["db"]), "--vault", str(store["vault"])]
    )


def _registered_node(store: dict) -> dict:
    result = register_node(
        store, store["vault"], "article.md", "https://example.com/article"
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _search(store: dict, query: str):
    result = _memex(store, "search", query)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_search_matches_canonical_key_only(store):
    """A token that lives only in `source.canonical_key` is a match (issue #162)."""
    node = _registered_node(store)
    url_id = node["url_node_id"]
    # The token is in the source row and nowhere else: not in the markdown, not
    # in the title, not in the source URL — only the metadata pass can match it.
    _q(store, "UPDATE source SET canonical_key = ? WHERE node_id = ?",
       ("zz-canonical-key-only", url_id))

    results = _search(store, "zz-canonical-key-only")

    assert [r["l0_node_id"] for r in results] == [url_id]
    assert results[0]["match_type"] == "canonical_key"
    assert results[0]["snippet"] == "zz-canonical-key-only"
    assert results[0]["canonical_key"] == "zz-canonical-key-only"


def test_search_matches_source_url_only(store):
    """A token that lives only in `source.source_url` is a match too."""
    node = _registered_node(store)
    url_id = node["url_node_id"]
    _q(store, "UPDATE source SET source_url = ? WHERE node_id = ?",
       ("https://zz-url-only.example/thing", url_id))

    results = _search(store, "zz-url-only")

    assert [r["l0_node_id"] for r in results] == [url_id]
    assert results[0]["match_type"] == "url"
    assert results[0]["snippet"] == "https://zz-url-only.example/thing"


def test_search_matches_title_only(store):
    """A token that lives only in `source.title` is a match too."""
    node = _registered_node(store)
    url_id = node["url_node_id"]
    _q(store, "UPDATE source SET title = ? WHERE node_id = ?",
       ("zz-title-only", url_id))

    results = _search(store, "zz-title-only")

    assert [r["l0_node_id"] for r in results] == [url_id]
    assert results[0]["match_type"] == "title"
    assert results[0]["snippet"] == "zz-title-only"
