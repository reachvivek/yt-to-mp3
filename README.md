# tunepull · yt-to-mp3

[![CI](https://github.com/reachvivek/yt-to-mp3/actions/workflows/ci.yml/badge.svg)](https://github.com/reachvivek/yt-to-mp3/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-black)
![License](https://img.shields.io/badge/license-MIT-black)

Paste a YouTube link, get an MP3. Ships as a **command-line tool** and a **mobile-first, black-and-white web UI**, both powered by [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [ffmpeg](https://ffmpeg.org/).

> **Use responsibly.** Only convert content you own, that is in the public domain or under a licence that allows it (for example Creative Commons), or that you have permission to download. Running a public instance may violate YouTube's Terms of Service and copyright law where you live. You are responsible for how you use this software.

## Features

- **CLI** (`yt2mp3.py`): one or many URLs, optional playlists, output folder, bitrate.
- **Web UI** (`webui.py`): paste button, custom file name, quality picker, in-browser player and download button. Responsive, works well on phones, light and dark mode in strict black and white.
- **Any quality**: 32-320 kbps CBR, or `best` (highest-quality VBR).
- **Custom file names**: choose the name you download as. Files on disk always get a unique ID, so concurrent users never overwrite each other.
- **ID3 tags** (title, artist) written automatically.
- **Production basics**: environment-based config, concurrency cap, per-IP rate limit, max video length, automatic file expiry, `/healthz`, security headers, graceful shutdown, structured logs.
- **Docker image** with ffmpeg and a JS runtime, non-root user, health check.
- **Tests and CI** on every push (GitHub Actions).

## Quick start

Requires Python 3.10+ and ffmpeg (`brew install ffmpeg` / `apt install ffmpeg`).

```bash
git clone https://github.com/reachvivek/yt-to-mp3.git && cd yt-to-mp3
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### Web UI

```bash
python webui.py                      # opens http://127.0.0.1:8765
python webui.py --port 9000 --no-open
python webui.py --host 0.0.0.0       # let others on your network use it
```

### Command line

```bash
python yt2mp3.py "https://www.youtube.com/watch?v=VIDEO_ID"
python yt2mp3.py URL1 URL2 -o ~/Music -q 320
python yt2mp3.py "https://www.youtube.com/playlist?list=ID" --playlist
python yt2mp3.py URL -q best
```

| Flag | Meaning |
| --- | --- |
| `-o, --output` | Output folder (default `./downloads`) |
| `-q, --quality` | `32`-`320` kbps or `best` (default `192`) |
| `-p, --playlist` | Download the whole playlist if the URL is one |

## Docker

```bash
docker build -t yt-to-mp3 .
docker run -p 8080:8080 -v tunepull-data:/data yt-to-mp3
# or
docker compose up --build
```

Open http://localhost:8080. The image runs as a non-root user and ships safe defaults for a shared instance (2 parallel jobs, 30 min max video length, files expire after 1 hour, 10 conversions per minute per IP). Override any of them with `-e VAR=value`.

## Configuration

All settings are environment variables. `HOST` and `PORT` can also be passed as flags.

| Variable | Default | Description |
| --- | --- | --- |
| `HOST` | `127.0.0.1` | Bind address. Any non-localhost value enables *shared mode* (host-header check off). |
| `PORT` | `8765` | Listen port. |
| `DOWNLOAD_DIR` | `downloads` | Where converted files are stored. |
| `MAX_CONCURRENT_JOBS` | `2` | Simultaneous conversions. Extra requests get `503` + `Retry-After`. |
| `MAX_DURATION_SECONDS` | `0` | Reject videos longer than this (`0` = no limit). |
| `FILE_TTL_SECONDS` | `0` | Delete generated files after this long (`0` = keep forever). Only files created by this app are touched. |
| `RATE_LIMIT_PER_MIN` | `0` | Max conversions per client IP per minute (`0` = unlimited). Extra requests get `429`. |
| `TRUST_PROXY` | unset | Set to `1` behind a reverse proxy you control so the client IP is read from `X-Forwarded-For`. |
| `LOG_LEVEL` | `INFO` | Python logging level. |

The Docker image sets `HOST=0.0.0.0 PORT=8080 DOWNLOAD_DIR=/data MAX_DURATION_SECONDS=1800 FILE_TTL_SECONDS=3600 RATE_LIMIT_PER_MIN=10`.

## HTTP API

| Method & path | Description |
| --- | --- |
| `POST /api/convert` | Body: `{"url": "...", "quality": "192", "name": "optional"}`. Returns `{"title","channel","file","size","quality"}`. Errors: `400` invalid input, `429` rate limited, `503` busy, `500` unexpected. All errors are `{"error": "..."}`. |
| `GET /files/<file>` | Streams the MP3 (supports `Range`). Add `?dl=1` to force a download with the clean, custom name. |
| `GET /healthz` | Liveness probe, returns `{"status":"ok"}`. |

```bash
curl -s localhost:8765/api/convert -H 'Content-Type: application/json' \
  -d '{"url":"https://www.youtube.com/watch?v=VIDEO_ID","quality":"best","name":"my track"}'
```

## How it works

```mermaid
flowchart LR
  B[Browser] -- POST /api/convert --> S[webui.py]
  S --> Y[yt-dlp] --> F[ffmpeg] --> D[(DOWNLOAD_DIR)]
  B -- GET /files/... --> S
  S --> D
  J[janitor thread] -. expires old files .-> D
```

- `yt2mp3.py` holds the shared download logic (`build_opts`, `parse_quality`).
- `webui.py` is a small threaded HTTP server using only the standard library plus yt-dlp. The page lives in `static/index.html`.
- A bounded semaphore caps concurrent conversions, a sliding-window limiter caps requests per IP, and a background thread deletes expired files.

### Scaling notes

- **One instance** handles roughly `MAX_CONCURRENT_JOBS` conversions at a time. Conversion is CPU-bound (ffmpeg) and network-bound (yt-dlp), so size the container's CPU accordingly and raise `MAX_CONCURRENT_JOBS` with the core count.
- **Several instances**: the converted file lives on the instance that made it, so either use sticky routing (route by client or cookie) or mount a shared volume at `DOWNLOAD_DIR`. For larger deployments the next step is object storage (S3/R2) with signed URLs and a job queue; the API is shaped so that change stays local to `convert()` and `/files`.
- **Reverse proxy**: put it behind nginx/Caddy/a load balancer for TLS, set `TRUST_PROXY=1`, and use a proxy read timeout of at least 120 s since conversion happens inside the request.
- **YouTube blocking**: YouTube often blocks traffic from cloud and datacenter IP ranges. Hosting at home or behind a residential-IP tunnel is the most reliable option. Keep yt-dlp current (`pip install -U yt-dlp`), since YouTube changes often.

### Why not Vercel / serverless?

Function response bodies are capped at roughly 4.5 MB (many MP3s are larger), ffmpeg is not available by default, execution time is short, and local disk is ephemeral and per-instance. A container host (Render, Fly.io, Railway, a VPS) is a much better fit.

## Security

- Only YouTube hostnames are accepted; playlist URLs are rejected in the web UI.
- File names are sanitised and served only from `DOWNLOAD_DIR` (path traversal is blocked and tested).
- Localhost mode checks the `Host` header to stop DNS-rebinding attacks.
- Responses carry `Content-Security-Policy`, `X-Content-Type-Options` and `Referrer-Policy`; request bodies are capped at 4 KB.
- No secrets, accounts or databases involved.

## Development

```bash
pip install -r requirements.txt pytest
pytest -q
```

Tests cover quality parsing, file-name handling, option building, headers, range requests, traversal, rate limiting and busy handling. They need no network.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `ffmpeg not found` | Install ffmpeg and make sure it is on your `PATH`. |
| `HTTP Error 403` or "Sign in to confirm you're not a bot" | Update yt-dlp, retry, or run from a different network. Cloud IPs are often blocked. |
| Warning about a JavaScript runtime | Install [Deno](https://deno.com) (`brew install deno`). The Docker image already includes it. |
| Port already in use | `python webui.py --port 9000`. |

## Project layout

```
yt2mp3.py            CLI + shared download helpers
webui.py             web server and API
static/index.html    single-page UI
tests/               pytest suite
Dockerfile           container image
docker-compose.yml   one-command local run
.github/workflows/   CI
```

## License

[MIT](LICENSE)
