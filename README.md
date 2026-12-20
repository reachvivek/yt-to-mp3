# yt-to-mp3

Small Python CLI that downloads YouTube audio as MP3 using [yt-dlp](https://github.com/yt-dlp/yt-dlp) and ffmpeg.

## Setup
```bash
brew install ffmpeg          # or: apt install ffmpeg
pip install -r requirements.txt
```

## Usage
```bash
python yt2mp3.py "https://www.youtube.com/watch?v=VIDEO_ID"
python yt2mp3.py URL1 URL2 -o ~/Music -q 320
python yt2mp3.py "https://www.youtube.com/playlist?list=ID" --playlist
```

Options: `-o/--output` folder (default `downloads`), `-q/--quality` any 32-320 kbps or `best`, `-p/--playlist` download full playlists.

## Note
Only download content you own or have permission to download. You are responsible for complying with YouTube's Terms of Service and applicable copyright law.

## Web UI
```bash
python webui.py            # opens http://127.0.0.1:8765
python webui.py --port 9000 --no-open
python webui.py --host 0.0.0.0   # let others on your network use it
```
Paste a link, pick a bitrate, convert, then play or download the MP3 in the browser. It listens on localhost only. Files are saved to `./downloads`.
