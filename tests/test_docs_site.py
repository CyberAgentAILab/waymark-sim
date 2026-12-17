# SPDX-License-Identifier: Apache-2.0
"""Documentation preview shutdown and rebuild contracts."""

import http.server
import runpy
import select
import signal
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/docs_site.py"
pytestmark = pytest.mark.docs

PROCESS_TIMEOUT = 30
MAX_SHUTDOWN_MESSAGE_LENGTH = 80
PREVIEW_COMMAND = """
import runpy
import sys
namespace = runpy.run_path(sys.argv[1])
namespace['main'].__globals__['build_site'] = lambda: None
sys.argv = [sys.argv[1], '--serve', '--dev-addr', sys.argv[2]]
namespace['main']()
"""


@pytest.fixture
def preview_process():
    command = [sys.executable, "-c", PREVIEW_COMMAND, str(SCRIPT), "127.0.0.1:0"]
    with subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    ) as child:
        try:
            yield child, _preview_address(child)
        finally:
            if child.poll() is None:
                child.kill()
            child.communicate(timeout=PROCESS_TIMEOUT)


def _preview_address(child):
    assert child.stdout is not None
    assert select.select([child.stdout], [], [], PROCESS_TIMEOUT)[0]
    prefix = "Serving English and Japanese at "
    line = child.stdout.readline()
    assert line.startswith(prefix), line
    url = urlsplit(line.removeprefix(prefix).split()[0])
    assert url.hostname == "127.0.0.1"
    assert url.port is not None and url.port > 0
    return url.hostname, url.port


@pytest.mark.skipif(sys.platform == "win32", reason="requires POSIX SIGINT and select")
def test_sigint_closes_preview_cleanly(preview_process):
    child, address = preview_process
    child.send_signal(signal.SIGINT)
    output, errors = child.communicate(timeout=PROCESS_TIMEOUT)
    assert child.returncode == 130
    assert len(output.splitlines()) == 1
    assert 0 < len(output.strip()) < MAX_SHUTDOWN_MESSAGE_LENGTH
    assert "Traceback" not in errors
    assert "KeyboardInterrupt" not in errors
    with http.server.ThreadingHTTPServer(address, http.server.SimpleHTTPRequestHandler):
        pass


@pytest.mark.parametrize("failure", [OSError("server failed"), RuntimeError("watcher failed")])
def test_preview_preserves_unexpected_errors(monkeypatch, capsys, failure):
    namespace = runpy.run_path(str(SCRIPT))
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--serve"])
    monkeypatch.setitem(namespace["main"].__globals__, "build_site", Mock())
    monkeypatch.setitem(namespace["main"].__globals__, "serve_site", Mock(side_effect=failure))
    with pytest.raises(type(failure), match=str(failure)):
        namespace["main"]()
    assert capsys.readouterr().out == ""


def test_initial_build_interrupt_is_not_treated_as_preview_shutdown(monkeypatch, capsys):
    namespace = runpy.run_path(str(SCRIPT))
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--serve"])
    monkeypatch.setitem(
        namespace["main"].__globals__, "build_site", Mock(side_effect=KeyboardInterrupt)
    )
    with pytest.raises(KeyboardInterrupt):
        namespace["main"]()
    assert capsys.readouterr().out == ""


def test_rebuild_recovers_after_visible_failure(monkeypatch, capsys):
    namespace = runpy.run_path(str(SCRIPT))
    signature = Mock(side_effect=[("original",), ("broken",), ("fixed",)])
    rebuild = Mock(side_effect=[subprocess.CalledProcessError(1, "zensical"), None])
    server = Mock(handle_request=Mock(side_effect=[None, None, KeyboardInterrupt]))
    monkeypatch.setitem(namespace["_serve_requests"].__globals__, "source_signature", signature)
    monkeypatch.setitem(namespace["_serve_requests"].__globals__, "build_site", rebuild)
    with pytest.raises(KeyboardInterrupt):
        namespace["_serve_requests"](server)
    assert rebuild.call_count == 2
    assert capsys.readouterr().out.count("Build failed") == 1
