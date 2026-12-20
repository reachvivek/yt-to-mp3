FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    HOST=0.0.0.0 PORT=8080 DOWNLOAD_DIR=/data \
    MAX_CONCURRENT_JOBS=2 MAX_DURATION_SECONDS=1800 FILE_TTL_SECONDS=3600 RATE_LIMIT_PER_MIN=10

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*
# JavaScript runtime used by yt-dlp for YouTube extraction
COPY --from=denoland/deno:bin /deno /usr/local/bin/deno

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY yt2mp3.py webui.py ./
COPY static ./static

RUN useradd --system --create-home --uid 10001 app && mkdir /data && chown app /data
USER app
VOLUME /data
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD python -c "import os,urllib.request as u;u.urlopen('http://127.0.0.1:%s/healthz' % os.environ['PORT'], timeout=2)"
CMD ["python", "webui.py", "--no-open"]
