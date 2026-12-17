#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build both documentation languages and optionally serve the complete site."""

from __future__ import annotations

import argparse
import functools
import http.server
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALTERNATE = re.compile(
    r'(?P<opening><(?P<tag>a|link)\b[^>]*href=")[^"]*'
    r'(?P<closing>"[^>]*hreflang="(?P<language>en|ja)")'
)
LANGUAGES = ("en", "ja")


def stage_documents(destination: Path, language: str) -> None:
    source = ROOT / "docs"
    if language == "ja":
        source = source / "ja"
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns("ja"))
    if language == "ja":
        for directory in ("img", "stylesheets", "results", "schema"):
            shutil.copytree(ROOT / "docs" / directory, destination / directory)
        for page in destination.rglob("*.md"):
            text = page.read_text(encoding="utf-8")
            text = re.sub(r"(?<=[(\"])\.\./(img|results|schema)/", r"\1/", text)
            page.write_text(text, encoding="utf-8")


def stage_configuration(destination: Path, documents: Path, language: str) -> None:
    filename = "zensical.toml"
    if language == "ja":
        filename = "zensical.ja.toml"
    text = (ROOT / filename).read_text(encoding="utf-8")
    text = re.sub(
        r"^docs_dir = .*$",
        f'docs_dir = "{documents.relative_to(ROOT).as_posix()}"',
        text,
        flags=re.M,
    )
    destination.write_text(text, encoding="utf-8")


def alternate_link(
    match: re.Match[str], targets: dict[str, Path], roots: dict[str, Path], parent: Path
) -> str:
    destination = targets[match["language"]]
    # Zensical resolves sitemap.xml against head links, not page destinations.
    if match["tag"] == "link":
        destination = roots[match["language"]]
    target = os.path.relpath(destination, parent).replace("index.html", "")
    opening = match["opening"]
    if match["tag"] == "a" and 'target="_self"' not in opening:
        # Bypass theme sitemap-based navigation: our href already names the page.
        opening = opening.replace("<a ", '<a target="_self" ', 1)
    return opening + target + match["closing"]


def link_translations(site: Path) -> None:
    roots = {"en": site / "index.html", "ja": site / "ja" / "index.html"}
    for page in site.rglob("*.html"):
        relative = page.relative_to(site)
        route = relative
        if relative.parts[0] == "ja":
            route = Path(*relative.parts[1:])
        targets = {"en": site / route, "ja": site / "ja" / route}
        text = page.read_text(encoding="utf-8")
        text = ALTERNATE.sub(
            functools.partial(alternate_link, targets=targets, roots=roots, parent=page.parent),
            text,
        )
        page.write_text(text, encoding="utf-8")


def build_site() -> None:
    with tempfile.TemporaryDirectory(prefix=".docs-build-", dir=ROOT) as staging:
        for language in LANGUAGES:
            documents = Path(staging) / language
            stage_documents(documents, language)
            _build_language(documents, language)
    link_translations(ROOT / "site")


def _build_language(documents: Path, language: str) -> None:
    with tempfile.NamedTemporaryFile(
        prefix=".docs-build-", suffix=".toml", dir=ROOT
    ) as configuration:
        configuration_path = Path(configuration.name)
        stage_configuration(configuration_path, documents, language)
        subprocess.run(
            ["zensical", "build", "--clean", "--strict", "-f", str(configuration_path)],
            cwd=ROOT,
            check=True,
        )


def source_signature() -> tuple[tuple[str, int, int], ...]:
    paths = list((ROOT / "docs").rglob("*"))
    paths.extend((ROOT / "overrides").rglob("*"))
    paths.extend(ROOT / name for name in ("zensical.toml", "zensical.ja.toml", "CONTRIBUTING.md"))
    return tuple(
        (str(path), path.stat().st_mtime_ns, path.stat().st_size)
        for path in sorted(paths)
        if path.is_file()
    )


def serve_site(address: str) -> None:
    host, port = address.rsplit(":", 1)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "site"))
    with http.server.ThreadingHTTPServer((host, int(port)), handler) as server:
        server.timeout = 0.5
        bound_port = server.server_port
        print(
            f"Serving English and Japanese at http://{host}:{bound_port}/ (Ctrl+C to stop)",
            flush=True,
        )
        _serve_requests(server)


def _serve_requests(server: http.server.ThreadingHTTPServer) -> None:
    signature = source_signature()
    while True:
        server.handle_request()
        current_signature = source_signature()
        if current_signature == signature:
            continue
        try:
            build_site()
        except subprocess.CalledProcessError:
            print("Build failed; fix the source to rebuild.", flush=True)
        signature = current_signature


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--strict", action="store_true", help="Accepted for compatibility; always strict"
    )
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--dev-addr", default="127.0.0.1:8000")
    arguments = parser.parse_args()
    build_site()
    if arguments.serve:
        try:
            serve_site(arguments.dev_addr)
        except KeyboardInterrupt:
            print("Documentation server stopped.", flush=True)
            raise SystemExit(130) from None


if __name__ == "__main__":
    main()
