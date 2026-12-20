#!/usr/bin/env python3
"""Download the audio of YouTube videos/playlists as MP3 files (yt-dlp + ffmpeg)."""
import argparse
import shutil
import sys
from pathlib import Path

try:
    import yt_dlp
except ImportError:
    sys.exit("Missing dependency. Run: pip install -r requirements.txt")


def check_ffmpeg():
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found. Install it (macOS: brew install ffmpeg, Debian: apt install ffmpeg).")


def build_opts(out_dir, quality="192", playlist=False, quiet=False, suffix="", name=None):
    out_dir = Path(out_dir).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    return {
        "format": "bestaudio/best",
        "outtmpl": str(out_dir / ((name.replace("%", "%%") if name else "%(title).80s") + suffix + ".%(ext)s")),
        "noplaylist": not playlist,
        "postprocessors": [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": quality},
            {"key": "FFmpegMetadata"},
        ],
        "quiet": quiet,
        "no_warnings": True,
    }


def parse_quality(v):
    """Any bitrate from 32 to 320 kbps, or 'best' (variable bitrate, highest quality)."""
    if str(v).strip().lower() == "best":
        return "0"
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError("use a number from 32 to 320, or 'best'")
    if not 32 <= n <= 320:
        raise argparse.ArgumentTypeError("bitrate must be between 32 and 320 kbps")
    return str(n)


def download(urls, out_dir, quality, playlist):
    check_ffmpeg()
    with yt_dlp.YoutubeDL(build_opts(out_dir, quality, playlist)) as ydl:
        return ydl.download(urls)


def main():
    p = argparse.ArgumentParser(description="Download YouTube audio as MP3.")
    p.add_argument("urls", nargs="+", help="YouTube video or playlist URL(s)")
    p.add_argument("-o", "--output", default="downloads", help="output folder (default: ./downloads)")
    p.add_argument("-q", "--quality", default="192", type=parse_quality,
                   help="MP3 bitrate in kbps, 32-320, or 'best' (default: 192)")
    p.add_argument("-p", "--playlist", action="store_true",
                   help="download the whole playlist when the URL points to one")
    args = p.parse_args()

    try:
        code = download(args.urls, args.output, args.quality, args.playlist)
    except yt_dlp.utils.DownloadError as e:
        sys.exit(f"Download failed: {e}")
    sys.exit(code or 0)


if __name__ == "__main__":
    main()
