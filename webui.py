#!/usr/bin/env python3
"""Local web UI for yt2mp3. Run: python webui.py  ->  http://127.0.0.1:8765"""
import argparse
import json
import re
import threading
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

import yt_dlp

from yt2mp3 import build_opts, check_ffmpeg, parse_quality

OUT = Path("downloads").resolve()
YT_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
LOCAL_HOSTS = {"127.0.0.1", "localhost"}

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#4f46e5">
<title>yt2mp3</title>
<style>
:root{color-scheme:light dark;--bg:#f5f6fa;--card:#fff;--line:#e4e6ee;--fg:#14161c;--mute:#6b7280;--acc:#4f46e5;--acc-fg:#fff;--soft:#eceeff;--err:#c62828}
@media(prefers-color-scheme:dark){:root{--bg:#0d0f14;--card:#161922;--line:#262a36;--fg:#eceef4;--mute:#9aa1b2;--acc:#7c83ff;--acc-fg:#0d0f14;--soft:#1f2340;--err:#ff8a80}}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
[hidden]{display:none!important}
body{margin:0;min-height:100dvh;background:var(--bg);color:var(--fg);font:16px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;padding:max(20px,env(safe-area-inset-top)) max(16px,env(safe-area-inset-right)) max(24px,env(safe-area-inset-bottom)) max(16px,env(safe-area-inset-left))}
main{width:100%;max-width:520px;margin:0 auto}
header{display:flex;align-items:center;gap:12px;margin:8px 0 22px}
.logo{width:44px;height:44px;border-radius:14px;background:var(--acc);color:var(--acc-fg);display:grid;place-items:center;font-size:22px}
h1{margin:0;font-size:22px;letter-spacing:-.02em;line-height:1.1}
header p{margin:2px 0 0;color:var(--mute);font-size:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:20px;padding:16px}
.field{position:relative}
input[type=url]{width:100%;height:54px;border-radius:14px;border:1px solid var(--line);background:var(--bg);color:var(--fg);font:inherit;padding:0 84px 0 16px}
input[type=url]:focus{outline:2px solid var(--acc);outline-offset:1px}
#paste{position:absolute;right:6px;top:6px;height:42px;padding:0 14px;border:0;border-radius:10px;background:var(--soft);color:var(--acc);font:inherit;font-weight:600;font-size:15px;cursor:pointer}
.lbl{margin:16px 2px 8px;color:var(--mute);font-size:13px;font-weight:600;letter-spacing:.04em;text-transform:uppercase}
.seg{display:grid;grid-template-columns:repeat(5,1fr);gap:6px;background:var(--bg);border-radius:14px;padding:4px;border:1px solid var(--line)}
.seg input{position:absolute;opacity:0;pointer-events:none}
.seg label{display:grid;place-items:center;height:44px;border-radius:10px;font-weight:600;font-size:15px;color:var(--mute);cursor:pointer}
.seg input:checked+label{background:var(--card);color:var(--fg);box-shadow:0 1px 3px rgba(0,0,0,.18)}
.seg input:focus-visible+label{outline:2px solid var(--acc)}
#go{width:100%;height:56px;margin-top:18px;border:0;border-radius:16px;background:var(--acc);color:var(--acc-fg);font:inherit;font-weight:700;font-size:17px;cursor:pointer;display:flex;align-items:center;justify-content:center;gap:10px}
#go:active{transform:scale(.99)}
#go:disabled{opacity:.7;cursor:wait}
.spin{width:18px;height:18px;border:3px solid currentColor;border-right-color:transparent;border-radius:50%;animation:r .7s linear infinite}
@keyframes r{to{transform:rotate(360deg)}}
.msg{min-height:22px;margin:12px 4px 0;font-size:14px;color:var(--mute);text-align:center}
.msg.err{color:var(--err)}
#list{list-style:none;margin:18px 0 0;padding:0;display:grid;gap:12px}
.row{display:flex;gap:12px;align-items:center}
.art{flex:none;width:48px;height:48px;border-radius:12px;background:var(--soft);color:var(--acc);display:grid;place-items:center;font-size:22px}
.t{font-weight:650;line-height:1.3;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.m{color:var(--mute);font-size:13px;margin-top:2px}
audio{width:100%;height:44px;margin-top:12px}
a.dl{display:flex;align-items:center;justify-content:center;height:48px;margin-top:10px;border-radius:12px;background:var(--soft);color:var(--acc);text-decoration:none;font-weight:700}
.empty{text-align:center;color:var(--mute);font-size:14px;margin-top:22px}
footer{margin-top:28px;text-align:center;color:var(--mute);font-size:12px}
</style></head><body><main>
<header><div class="logo">♪</div><div><h1>yt2mp3</h1><p>YouTube link in, MP3 out.</p></div></header>
<form id="f" class="card" autocomplete="off">
  <div class="field">
    <input id="url" type="url" inputmode="url" enterkeyhint="go" autocapitalize="off" spellcheck="false" required placeholder="Paste YouTube link" aria-label="YouTube link">
    <button id="paste" type="button">Paste</button>
  </div>
  <div class="lbl">Quality</div>
  <div class="seg" role="radiogroup" aria-label="Quality">
    <input type="radio" name="q" id="q128" value="128"><label for="q128">128</label>
    <input type="radio" name="q" id="q192" value="192" checked><label for="q192">192</label>
    <input type="radio" name="q" id="q256" value="256"><label for="q256">256</label>
    <input type="radio" name="q" id="q320" value="320"><label for="q320">320</label>
    <input type="radio" name="q" id="qbest" value="best"><label for="qbest">Best</label>
  </div>
  <button id="go" type="submit">Convert to MP3</button>
  <div id="msg" class="msg" role="status" aria-live="polite"></div>
</form>
<ul id="list"></ul>
<p id="empty" class="empty">Your converted files will show up here.</p>
<footer>Single videos only. Convert content you own or have permission to download.</footer>
</main>
<script>
const $=s=>document.querySelector(s);
const form=$('#f'),url=$('#url'),btn=$('#go'),msg=$('#msg'),list=$('#list'),paste=$('#paste'),empty=$('#empty');
const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e};
const say=(t,err)=>{msg.textContent=t;msg.className='msg'+(err?' err':'')};
if(!(navigator.clipboard&&navigator.clipboard.readText))paste.hidden=true;
paste.onclick=async()=>{try{url.value=(await navigator.clipboard.readText()).trim()}catch(e){}url.focus()};
function add(d){
  const href='/files/'+encodeURIComponent(d.file),li=el('li','card'),row=el('div','row'),txt=el('div');
  txt.append(el('div','t',d.title),el('div','m',(d.channel?d.channel+' · ':'')+(d.size/1048576).toFixed(1)+' MB · '+d.quality));
  row.append(el('div','art','♪'),txt);
  const a=el('audio');a.controls=true;a.preload='none';a.src=href;
  const dl=el('a','dl','Download MP3');dl.href=href+'?dl=1';
  li.append(row,a,dl);list.prepend(li);empty.hidden=true;
}
form.onsubmit=async e=>{
  e.preventDefault();btn.disabled=true;btn.replaceChildren(el('span','spin'),document.createTextNode('Converting…'));say('');
  try{
    const r=await fetch('/api/convert',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url:url.value.trim(),quality:form.q.value})});
    const d=await r.json();
    if(!r.ok)throw new Error(d.error||'Conversion failed');
    add(d);url.value='';say('Done ✓');
  }catch(err){say(err.message,true)}
  btn.disabled=false;btn.textContent='Convert to MP3';
};
</script></body></html>"""


def convert(url, quality):
    host = (urlparse(url).hostname or "").lower()
    if host not in YT_HOSTS:
        raise ValueError("Please enter a valid YouTube link.")
    try:
        quality = parse_quality(quality)
    except argparse.ArgumentTypeError as e:
        raise ValueError(str(e))
    with yt_dlp.YoutubeDL(build_opts(OUT, quality, playlist=False, quiet=True, suffix=f" [{uuid.uuid4().hex[:8]}]")) as ydl:
        info = ydl.extract_info(url, download=True)
        path = Path(ydl.prepare_filename(info)).with_suffix(".mp3")
    return {"title": info.get("title"), "channel": info.get("channel"), "file": path.name,
            "size": path.stat().st_size,
            "quality": "Best (VBR)" if quality == "0" else f"{quality} kbps"}


class Handler(BaseHTTPRequestHandler):
    local_only = True

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, body, ctype="application/json", headers=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, obj):
        self._send(status, json.dumps(obj).encode())

    def _host_ok(self):
        # blocks DNS-rebinding: only answer requests addressed to localhost
        return not self.local_only or self.headers.get("Host", "").rsplit(":", 1)[0] in LOCAL_HOSTS

    def do_GET(self):
        if not self._host_ok():
            return self._json(403, {"error": "forbidden"})
        parsed = urlparse(self.path)
        if parsed.path == "/":
            return self._send(200, PAGE.encode(), "text/html; charset=utf-8")
        if parsed.path.startswith("/files/"):
            return self._file(parsed)
        self._json(404, {"error": "not found"})

    def _file(self, parsed):
        p = OUT / Path(unquote(parsed.path[len("/files/"):])).name
        if p.suffix != ".mp3" or not p.is_file():
            return self._json(404, {"error": "not found"})
        data = p.read_bytes()
        total, status = len(data), 200
        headers = {"Accept-Ranges": "bytes"}
        m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", ""))
        if m and (m.group(1) or m.group(2)):
            start = int(m.group(1)) if m.group(1) else max(total - int(m.group(2)), 0)
            end = int(m.group(2)) if m.group(1) and m.group(2) else total - 1
            end = min(end, total - 1)
            if start > end:
                return self._send(416, b"", "text/plain", {"Content-Range": f"bytes */{total}"})
            data, status = data[start:end + 1], 206
            headers["Content-Range"] = f"bytes {start}-{end}/{total}"
        if "dl=1" in (parsed.query or ""):
            headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(p.name)}"
        self._send(status, data, "audio/mpeg", headers)

    def do_POST(self):
        if not self._host_ok() or self.path != "/api/convert":
            return self._json(403, {"error": "forbidden"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            self._json(200, convert(str(body.get("url", "")), str(body.get("quality", "192"))))
        except (ValueError, json.JSONDecodeError) as e:
            self._json(400, {"error": str(e) or "Bad request"})
        except yt_dlp.utils.DownloadError as e:
            self._json(400, {"error": re.sub(r"\x1b\[[0-9;]*m", "", str(e))[:300]})
        except Exception as e:  # keep the server alive on unexpected failures
            self._json(500, {"error": f"Unexpected error: {e}"})


def main():
    ap = argparse.ArgumentParser(description="yt2mp3 web UI")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1",
                    help="bind address; use 0.0.0.0 to let others on your network use it (default: localhost only)")
    ap.add_argument("--no-open", action="store_true", help="don't open the browser")
    args = ap.parse_args()
    check_ffmpeg()
    OUT.mkdir(exist_ok=True)
    Handler.local_only = args.host in LOCAL_HOSTS
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f"http://127.0.0.1:{args.port}"
    if not Handler.local_only:
        print(f"Shared mode: anyone who can reach {args.host}:{args.port} can convert and download.", flush=True)
    print(f"yt2mp3 web UI running at {url}  (Ctrl+C to stop)", flush=True)
    if not args.no_open:
        threading.Timer(0.5, webbrowser.open, args=[url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
