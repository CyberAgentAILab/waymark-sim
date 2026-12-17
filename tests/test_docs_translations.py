# SPDX-License-Identifier: Apache-2.0
"""Contracts for translation freshness and same-page language links."""

import hashlib
import re
import runpy
from pathlib import Path
from urllib.parse import urljoin

import pytest

pytestmark = pytest.mark.docs

ROOT = Path(__file__).resolve().parents[1]
CHECKER = runpy.run_path(str(ROOT / "scripts/check_translations.py"))
BUILDER = runpy.run_path(str(ROOT / "scripts/docs_site.py"))


def test_translation_freshness_detects_uncommitted_source_edits(tmp_path):
    source = tmp_path / "index.md"
    translated = tmp_path / "ja.md"
    source.write_text("English source\n")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    translated.write_text(
        f"<!-- translation-source: {'a' * 40} -->\n"
        f"<!-- translation-source-sha256: {digest} -->\n\n# 日本語\n"
    )
    assert CHECKER["translation_warnings"](source, translated, tmp_path) == []
    source.write_text("Updated source\n")
    assert CHECKER["translation_warnings"](source, translated, tmp_path) == [
        "Stale translation: ja.md (source: index.md)"
    ]


def test_translation_metadata_examples_do_not_hide_stale_header(tmp_path):
    source = tmp_path / "index.md"
    source.write_text("Changed source\n")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    translated = tmp_path / "ja.md"
    translated.write_text(
        f"<!-- translation-source: {'a' * 40} -->\n\n# 日本語\n"
        f"```html\n<!-- translation-source-sha256: {digest} -->\n```\n"
    )
    assert CHECKER["translation_warnings"](source, translated, tmp_path) == [
        "Stale translation: ja.md (source: index.md)"
    ]


def test_translation_freshness_tracks_included_contributing_text(tmp_path):
    source = tmp_path / "index.md"
    included = tmp_path / "CONTRIBUTING.md"
    translated = tmp_path / "ja.md"
    source.write_text("snippet source\n")
    included.write_text("Original contributor guide\n")
    _write_include_translation(source, included, translated)
    assert CHECKER["translation_warnings"](source, translated, tmp_path) == []
    included.unlink()
    assert CHECKER["translation_warnings"](source, translated, tmp_path) == [
        "Stale translation: ja.md (include: CONTRIBUTING.md)"
    ]


def _write_include_translation(source: Path, included: Path, translated: Path) -> None:
    source_digest = hashlib.sha256(source.read_bytes()).hexdigest()
    include_digest = hashlib.sha256(included.read_bytes()).hexdigest()
    translated.write_text(
        f"<!-- translation-source: {'a' * 40} -->\n"
        f"<!-- translation-source-sha256: {source_digest} -->\n"
        f"<!-- translation-include-sha256: CONTRIBUTING.md {include_digest} -->\n\n# 日本語\n"
    )


@pytest.mark.parametrize("language", ["en", "ja"])
@pytest.mark.parametrize("prefix", ["/", "/waymark-sim/"])
@pytest.mark.parametrize(
    "route", ["index.html", "results/index.html", "development/tasks/index.html"]
)
def test_alternate_links_preserve_page_under_pages_prefix(tmp_path, language, prefix, route):
    site = tmp_path / "waymark-sim"
    page = site / route
    if language == "ja":
        page = site / "ja" / route
    page.parent.mkdir(parents=True)
    page.write_text(
        '<link rel="alternate" href="/" hreflang="en">'
        '<link rel="alternate" href="/ja/" hreflang="ja">'
        '<a href="/" hreflang="en">English</a>'
        '<a href="/ja/" hreflang="ja">日本語</a>'
    )
    BUILDER["link_translations"](site)
    linked_text = page.read_text()
    BUILDER["link_translations"](site)
    assert page.read_text() == linked_text
    assert page.read_text().count('<a target="_self" ') == 2

    page_url = "https://docs.example" + prefix
    if language == "ja":
        page_url += "ja/"
    page_url += route.removesuffix("index.html")
    links = re.findall(
        r'<(a|link)\b[^>]*href="([^"]*)" hreflang="([^"]*)"',
        page.read_text(),
    )
    assert len(links) == 4
    for tag, link, target_language in links:
        root_url = "https://docs.example" + prefix
        if target_language == "ja":
            root_url += "ja/"
        if tag == "link":
            assert urljoin(urljoin(page_url, link), "sitemap.xml") == (root_url + "sitemap.xml")
        else:
            assert urljoin(page_url, link) == (root_url + route.removesuffix("index.html"))


def test_every_english_page_has_a_current_translation():
    assert CHECKER["check_translations"](ROOT) == []
