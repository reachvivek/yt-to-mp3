#!/usr/bin/env python3
"""tunepull web UI: a small, dependency-light HTTP server around yt-dlp + ffmpeg.

Configuration comes from environment variables (see README) or CLI flags.
"""
import argparse
import collections
import json
import logging
import os
import re
import signal
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

import yt_dlp

from yt2mp3 import build_opts, check_ffmpeg, parse_quality

log = logging.getLogger("tunepull")


def _env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


OUT = Path(os.environ.get("DOWNLOAD_DIR", "downloads")).resolve()
MAX_JOBS = max(1, _env_int("MAX_CONCURRENT_JOBS", 2))
MAX_DURATION = _env_int("MAX_DURATION_SECONDS", 0)  # 0 = unlimited
FILE_TTL = _env_int("FILE_TTL_SECONDS", 0)  # 0 = keep files forever
RATE_PER_MIN = _env_int("RATE_LIMIT_PER_MIN", 0)  # per client IP, 0 = unlimited
TRUST_PROXY = os.environ.get("TRUST_PROXY", "") == "1"

YT_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
LOCAL_HOSTS = {"127.0.0.1", "localhost"}
INDEX = (Path(__file__).parent / "static" / "index.html").read_bytes()
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
       "connect-src 'self'; media-src 'self'; base-uri 'none'; form-action 'none'")
UNIQUE = re.compile(r" \[[0-9a-f]{8}\]\.")  # marks files created by this app

_jobs = threading.BoundedSemaphore(MAX_JOBS)
_hits = collections.defaultdict(collections.deque)
_hits_lock = threading.Lock()


class Busy(Exception):
    """All conversion slots are in use."""


class RateLimited(Exception):
    """Client exceeded RATE_LIMIT_PER_MIN."""


def rate_check(ip):
    if not RATE_PER_MIN:
        return
    now = time.monotonic()
    with _hits_lock:
        q = _hits[ip]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= RATE_PER_MIN:
            raise RateLimited
        q.append(now)


def clean_name(n):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", n or "").strip(" .")[:80]


def convert(url, quality, name=""):
    host = (urlparse(url).hostname or "").lower()
    if host not in YT_HOSTS:
        raise ValueError("Please enter a valid YouTube link.")
    try:
        quality = parse_quality(quality)
    except argparse.ArgumentTypeError as e:
        raise ValueError(str(e))
    if not _jobs.acquire(blocking=False):
        raise Busy
    try:
        suffix = f" [{uuid.uuid4().hex[:8]}]"
        opts = build_opts(OUT, quality, playlist=False, quiet=True, suffix=suffix, name=clean_name(name))
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if info.get("_type") == "playlist":
                raise ValueError("Please paste a single video link, not a playlist.")
            if MAX_DURATION and (info.get("duration") or 0) > MAX_DURATION:
                raise ValueError(f"Video is too long (limit {MAX_DURATION // 60} min).")
            info = ydl.process_ie_result(info, download=True)
            path = Path(ydl.prepare_filename(info)).with_suffix(".mp3")
    finally:
        _jobs.release()
    return {"title": clean_name(name) or info.get("title"), "channel": info.get("channel"),
            "file": path.name, "size": path.stat().st_size,
            "quality": "Best (VBR)" if quality == "0" else f"{quality} kbps"}


def janitor():
    """Delete files created by this app once they are older than FILE_TTL."""
    while True:
        cutoff = time.time() - FILE_TTL
        for f in OUT.iterdir():
            try:
                if UNIQUE.search(f.name) and f.is_file() and f.stat().st_mtime < cutoff:
                    f.unlink()
                    log.info("expired %s", f.name)
            except OSError:
                pass
        time.sleep(min(300, max(FILE_TTL // 2, 30)))


class Handler(BaseHTTPRequestHandler):
    local_only = True
    server_version = "tunepull"
    sys_version = ""

    def log_message(self, fmt, *args):
        log.info("%s %s", self.address_string(), fmt % args)

    def _begin(self, status, ctype, length, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def _send(self, status, body, ctype="application/json", extra=None):
        self._begin(status, ctype, len(body), extra)
        self.wfile.write(body)

    def _json(self, status, obj, extra=None):
        self._send(status, json.dumps(obj).encode(), extra=extra)

    def _host_ok(self):
        # Blocks DNS rebinding when bound to localhost; skipped in shared mode.
        return not self.local_only or self.headers.get("Host", "").rsplit(":", 1)[0] in LOCAL_HOSTS

    def _client_ip(self):
        if TRUST_PROXY:
            xff = self.headers.get("X-Forwarded-For", "")
            if xff:
                return xff.split(",")[-1].strip()  # entry appended by our trusted proxy
        return self.client_address[0]

    def do_GET(self):
        if not self._host_ok():
            return self._json(403, {"error": "forbidden"})
        parsed = urlparse(self.path)
        if parsed.path == "/":
            return self._send(200, INDEX, "text/html; charset=utf-8",
                              {"Content-Security-Policy": CSP, "Cache-Control": "no-cache"})
        if parsed.path == "/healthz":
            return self._json(200, {"status": "ok"})
        if parsed.path.startswith("/files/"):
            return self._file(parsed)
        self._json(404, {"error": "not found"})

    def _file(self, parsed):
        p = OUT / Path(unquote(parsed.path[len("/files/"):])).name
        if p.suffix != ".mp3" or not p.is_file():
            return self._json(404, {"error": "not found"})
        total = p.stat().st_size
        start, end, status = 0, total - 1, 200
        extra = {"Accept-Ranges": "bytes"}
        m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", ""))
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)), total - 1) if m.group(2) else total - 1
            else:
                start = max(total - int(m.group(2)), 0)
            if start > end or start >= total:
                return self._send(416, b"", "text/plain", {"Content-Range": f"bytes */{total}"})
            status = 206
            extra["Content-Range"] = f"bytes {start}-{end}/{total}"
        if "dl=1" in (parsed.query or ""):
            dl_name = re.sub(r" \[[0-9a-f]{8}\](?=\.mp3$)", "", p.name)
            extra["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(dl_name)}"
        self._begin(status, "audio/mpeg", end - start + 1, extra)
        try:
            with p.open("rb") as f:
                f.seek(start)
                remaining = end - start + 1
                while remaining > 0:
                    chunk = f.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        if not self._host_ok() or self.path != "/api/convert":
            return self._json(403, {"error": "forbidden"})
        ip = self._client_ip()
        try:
            rate_check(ip)
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 4096:
                raise ValueError("Bad request size.")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("Bad request.")
            result = convert(str(body.get("url", "")), str(body.get("quality", "192")), str(body.get("name", "")))
            log.info("converted %r for %s", result["file"], ip)
            self._json(200, result)
        except RateLimited:
            self._json(429, {"error": "Too many requests. Please wait a minute."}, {"Retry-After": "60"})
        except Busy:
            self._json(503, {"error": "Server is busy. Try again in a moment."}, {"Retry-After": "5"})
        except ValueError as e:  # includes JSON decode errors
            self._json(400, {"error": str(e) or "Bad request"})
        except yt_dlp.utils.DownloadError as e:
            self._json(400, {"error": re.sub(r"\x1b\[[0-9;]*m", "", str(e))[:300]})
        except Exception:
            log.exception("unexpected error")
            self._json(500, {"error": "Unexpected server error."})


class Server(ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = True


def main():
    ap = argparse.ArgumentParser(description="tunepull web UI")
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"),
                    help="bind address; 0.0.0.0 lets others on your network use it (default: localhost only)")
    ap.add_argument("--port", type=int, default=_env_int("PORT", 8765))
    ap.add_argument("--no-open", action="store_true", help="don't open the browser")
    args = ap.parse_args()
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
    check_ffmpeg()
    OUT.mkdir(parents=True, exist_ok=True)
    Handler.local_only = args.host in LOCAL_HOSTS
    server = Server((args.host, args.port), Handler)
    if FILE_TTL:
        threading.Thread(target=janitor, daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown, daemon=True).start())
    url = f"http://127.0.0.1:{args.port}"
    log.info("tunepull listening on %s:%s (jobs=%s, ttl=%ss)", args.host, args.port, MAX_JOBS, FILE_TTL)
    if not Handler.local_only:
        log.warning("shared mode: anyone who can reach this address can convert and download")
    if not args.no_open:
        threading.Timer(0.5, webbrowser.open, args=[url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
