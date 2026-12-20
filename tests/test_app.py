import argparse
import http.client
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import webui  # noqa: E402
import yt2mp3  # noqa: E402


@pytest.fixture(scope="module")
def port(tmp_path_factory):
    webui.OUT = tmp_path_factory.mktemp("dl")
    (webui.OUT / "Song [abcd1234].mp3").write_bytes(bytes(range(100)) * 10)
    srv = webui.Server(("127.0.0.1", 0), webui.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()
    srv.server_close()


def req(port, method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request(method, path, body=body, headers=headers or {})
    r = c.getresponse()
    data = r.read()
    c.close()
    return r, data


def post(port, payload):
    return req(port, "POST", "/api/convert", json.dumps(payload).encode(), {"Content-Type": "application/json"})


@pytest.mark.parametrize("v,exp", [("best", "0"), ("192", "192"), ("32", "32"), ("320", "320")])
def test_parse_quality_ok(v, exp):
    assert yt2mp3.parse_quality(v) == exp


@pytest.mark.parametrize("v", ["31", "321", "abc", ""])
def test_parse_quality_bad(v):
    with pytest.raises(argparse.ArgumentTypeError):
        yt2mp3.parse_quality(v)


def test_clean_name():
    assert webui.clean_name('my cool/track:*?') == "my cooltrack"
    assert webui.clean_name("  ..x.. ") == "x"
    assert len(webui.clean_name("a" * 500)) == 80
    assert webui.clean_name(None) == ""


def test_build_opts_escapes_template(tmp_path):
    o = yt2mp3.build_opts(tmp_path, name="100% mine", suffix=" [ab]")
    assert o["outtmpl"].endswith("100%% mine [ab].%(ext)s")
    assert "%(title)" in yt2mp3.build_opts(tmp_path)["outtmpl"]


def test_index_and_security_headers(port):
    r, body = req(port, "GET", "/")
    assert r.status == 200 and b"tunepull" in body
    assert "default-src 'none'" in r.getheader("Content-Security-Policy")
    assert r.getheader("X-Content-Type-Options") == "nosniff"


def test_healthz(port):
    r, body = req(port, "GET", "/healthz")
    assert r.status == 200 and json.loads(body) == {"status": "ok"}


def test_rejects_non_youtube_and_bad_quality(port):
    assert post(port, {"url": "https://example.com/x"})[0].status == 400
    assert post(port, {"url": "https://youtu.be/x", "quality": "9999"})[0].status == 400


def test_rejects_bad_host_header(port):
    assert req(port, "GET", "/", headers={"Host": "evil.example"})[0].status == 403


def test_range_and_download_name(port):
    r, body = req(port, "GET", "/files/Song%20%5Babcd1234%5D.mp3", headers={"Range": "bytes=0-9"})
    assert r.status == 206 and len(body) == 10 and r.getheader("Content-Range") == "bytes 0-9/1000"
    r, body = req(port, "GET", "/files/Song%20%5Babcd1234%5D.mp3?dl=1")
    assert r.status == 200 and len(body) == 1000
    assert r.getheader("Content-Disposition").endswith("Song.mp3")
    assert req(port, "GET", "/files/Song%20%5Babcd1234%5D.mp3", headers={"Range": "bytes=5000-"})[0].status == 416


def test_path_traversal_blocked(port):
    assert req(port, "GET", "/files/..%2f..%2fwebui.py")[0].status == 404


def test_rate_limit(port, monkeypatch):
    monkeypatch.setattr(webui, "RATE_PER_MIN", 2)
    webui._hits.clear()
    assert post(port, {"url": "https://example.com"})[0].status == 400
    assert post(port, {"url": "https://example.com"})[0].status == 400
    r, _ = post(port, {"url": "https://example.com"})
    assert r.status == 429 and r.getheader("Retry-After") == "60"


def test_busy_returns_503(port, monkeypatch):
    sem = threading.BoundedSemaphore(1)
    sem.acquire()
    monkeypatch.setattr(webui, "_jobs", sem)
    r, _ = post(port, {"url": "https://youtu.be/abc"})
    assert r.status == 503 and r.getheader("Retry-After") == "5"
