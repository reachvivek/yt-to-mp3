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
<meta name="theme-color" content="#000000">
<title>tunepull</title>
<style>
:root{color-scheme:light dark;--bg:#fff;--fg:#000;--mute:#595959}
@media(prefers-color-scheme:dark){:root{--bg:#000;--fg:#fff;--mute:#a6a6a6}}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
[hidden]{display:none!important}
body{margin:0;min-height:100dvh;background:var(--bg);color:var(--fg);font:16px/1.45 ui-monospace,"SF Mono",Menlo,Consolas,monospace;padding:max(20px,env(safe-area-inset-top)) max(16px,env(safe-area-inset-right)) max(28px,env(safe-area-inset-bottom)) max(16px,env(safe-area-inset-left))}
main{width:100%;max-width:560px;margin:0 auto}
header{margin:10px 0 28px}
h1{margin:0;font:900 clamp(48px,17vw,88px)/.85 -apple-system,"Helvetica Neue",Arial,sans-serif;letter-spacing:-.06em}
h1 span{display:inline-block;background:var(--fg);color:var(--bg);padding:0 .08em;margin-left:.04em}
header p{margin:14px 0 0;color:var(--mute);font-size:12px;letter-spacing:.1em;text-transform:uppercase}
.card{border:2px solid var(--fg);background:var(--bg);padding:16px;box-shadow:6px 6px 0 var(--fg)}
.lbl{display:block;margin:18px 0 6px;font-size:12px;font-weight:700;letter-spacing:.1em;text-transform:uppercase}
.lbl:first-child{margin-top:0}
.lbl i{font-style:normal;color:var(--mute);font-weight:400}
.field{position:relative}
input[type=url],input[type=text]{width:100%;height:54px;border:2px solid var(--fg);border-radius:0;background:var(--bg);color:var(--fg);font:inherit;padding:0 14px}
#url{padding-right:96px}
input:focus{outline:3px solid var(--fg);outline-offset:2px}
#paste{position:absolute;right:6px;top:6px;height:42px;padding:0 12px;border:0;border-radius:0;background:var(--fg);color:var(--bg);font:inherit;font-weight:700;font-size:13px;letter-spacing:.06em;text-transform:uppercase;cursor:pointer}
.seg{display:grid;grid-template-columns:repeat(5,1fr);border:2px solid var(--fg)}
.seg input{position:absolute;opacity:0;pointer-events:none}
.seg label{display:grid;place-items:center;height:46px;font-weight:700;font-size:14px;cursor:pointer;border-left:2px solid var(--fg)}
.seg label:first-of-type{border-left:0}
.seg input:checked+label{background:var(--fg);color:var(--bg)}
.seg input:focus-visible+label{text-decoration:underline}
#go{width:100%;height:60px;margin-top:22px;border:2px solid var(--fg);border-radius:0;background:var(--fg);color:var(--bg);font:inherit;font-weight:800;font-size:16px;letter-spacing:.1em;text-transform:uppercase;cursor:pointer;display:flex;align-items:center;justify-content:center;gap:10px}
#go:active{transform:translate(3px,3px)}
#go:disabled{cursor:wait;background:var(--bg);color:var(--fg)}
.spin{width:18px;height:18px;border:3px solid currentColor;border-right-color:transparent;border-radius:50%;animation:r .7s linear infinite}
@keyframes r{to{transform:rotate(360deg)}}
.msg{min-height:22px;margin:14px 0 0;font-size:13px;text-align:center;color:var(--mute)}
.msg.err{color:var(--fg);font-weight:700}
.msg.err::before{content:"✕ "}
#list{list-style:none;margin:26px 0 0;padding:0;display:grid;gap:20px}
#list .card{box-shadow:4px 4px 0 var(--fg)}
.row{display:flex;gap:12px;align-items:flex-start}
.art{flex:none;width:44px;height:44px;background:var(--fg);color:var(--bg);display:grid;place-items:center;font-size:20px}
.t{font-family:-apple-system,"Helvetica Neue",Arial,sans-serif;font-weight:800;font-size:17px;line-height:1.25;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.m{color:var(--mute);font-size:12px;margin-top:3px}
audio{width:100%;height:44px;margin-top:14px;filter:grayscale(1)}
a.dl{display:flex;align-items:center;justify-content:center;height:48px;margin-top:12px;border:2px solid var(--fg);color:var(--fg);text-decoration:none;font-weight:800;font-size:14px;letter-spacing:.08em;text-transform:uppercase}
a.dl:active{background:var(--fg);color:var(--bg)}
.empty{text-align:center;color:var(--mute);font-size:13px;margin-top:30px}
footer{margin-top:30px;text-align:center;color:var(--mute);font-size:11px;letter-spacing:.04em}
@media(min-width:640px){body{padding-top:48px}.card{padding:22px}}
</style></head><body><main>
<header><h1>tune<span>pull</span></h1><p>YouTube link in. MP3 out.</p></header>
<form id="f" class="card" autocomplete="off">
  <label class="lbl" for="url">YouTube link</label>
  <div class="field">
    <input id="url" type="url" inputmode="url" enterkeyhint="next" autocapitalize="off" spellcheck="false" required placeholder="https://youtu.be/...">
    <button id="paste" type="button">Paste</button>
  </div>
  <label class="lbl" for="name">Save as <i>(optional)</i></label>
  <input id="name" type="text" maxlength="80" enterkeyhint="go" autocapitalize="off" spellcheck="false" placeholder="Custom file name">
  <span class="lbl">Quality (kbps)</span>
  <div class="seg" role="radiogroup" aria-label="Quality">
    <input type="radio" name="q" id="q128" value="128"><label for="q128">128</label>
    <input type="radio" name="q" id="q192" value="192" checked><label for="q192">192</label>
    <input type="radio" name="q" id="q256" value="256"><label for="q256">256</label>
    <input type="radio" name="q" id="q320" value="320"><label for="q320">320</label>
    <input type="radio" name="q" id="qbest" value="best"><label for="qbest">Best</label>
  </div>
  <button id="go" type="submit">Pull MP3</button>
  <div id="msg" class="msg" role="status" aria-live="polite"></div>
</form>
<ul id="list"></ul>
<p id="empty" class="empty">Nothing pulled yet.</p>
<footer>Single videos only. Convert content you own or have permission to download.</footer>
</main>
<script>
const $=s=>document.querySelector(s);
const form=$('#f'),url=$('#url'),nm=$('#name'),btn=$('#go'),msg=$('#msg'),list=$('#list'),paste=$('#paste'),empty=$('#empty');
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
  e.preventDefault();btn.disabled=true;btn.replaceChildren(el('span','spin'),document.createTextNode('Pulling…'));say('');
  try{
    const r=await fetch('/api/convert',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url:url.value.trim(),quality:form.q.value,name:nm.value.trim()})});
    const d=await r.json();
    if(!r.ok)throw new Error(d.error||'Conversion failed');
    add(d);url.value='';nm.value='';say('Done.');
  }catch(err){say(err.message,true)}
  btn.disabled=false;btn.textContent='Pull MP3';
};
</script></body></html>"""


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
    with yt_dlp.YoutubeDL(build_opts(OUT, quality, playlist=False, quiet=True, suffix=f" [{uuid.uuid4().hex[:8]}]", name=clean_name(name))) as ydl:
        info = ydl.extract_info(url, download=True)
        path = Path(ydl.prepare_filename(info)).with_suffix(".mp3")
    return {"title": clean_name(name) or info.get("title"), "channel": info.get("channel"), "file": path.name,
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
            dl_name = re.sub(r" \[[0-9a-f]{8}\](?=\.mp3$)", "", p.name)
            headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(dl_name)}"
        self._send(status, data, "audio/mpeg", headers)

    def do_POST(self):
        if not self._host_ok() or self.path != "/api/convert":
            return self._json(403, {"error": "forbidden"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            self._json(200, convert(str(body.get("url", "")), str(body.get("quality", "192")), str(body.get("name", ""))))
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
