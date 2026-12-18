#!/usr/bin/env python3
"""
Swarify - download MP3s for Spotify tracks/playlists/albums.

How it works (the whole idea, in 3 steps):
    1. Read the track list from Spotify (name + artist + length).
    2. Find the matching song on YouTube.
    3. Download the audio and convert it to MP3 with FFmpeg.

It also works without Spotify: paste a YouTube link, or just type
a song name like "shape of you ed sheeran".

Easy ways to run it:
    python swarify.py                       # asks you what to download
    python swarify.py <spotify-or-youtube-url>
    python swarify.py "song name artist"
    python swarify.py --web                 # open http://127.0.0.1:5000

Only download content you have the right to download.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

DEFAULT_OUTPUT = Path("downloads")
QUALITIES = ("128", "192", "320")


@dataclass
class Track:
    """One song we want to download."""

    title: str
    artist: str = ""
    duration_seconds: int | None = None  # from Spotify, used to pick the right video
    album: str = ""

    @property
    def label(self) -> str:
        return f"{self.artist} - {self.title}" if self.artist else self.title

    @property
    def search_query(self) -> str:
        return f"{self.artist} {self.title} official audio".strip()


@dataclass
class Result:
    """What happened to one track."""

    track: str
    status: str  # "downloaded" | "skipped" | "found" (dry-run) | "failed"
    file: str = ""
    youtube_url: str = ""
    error: str = ""


def clean_filename(name: str) -> str:
    """Make a string safe to use as a file name on Windows/Mac/Linux."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:150] or "untitled"


def load_env() -> None:
    """Load .env if python-dotenv is installed (it is in requirements.txt)."""
    try:
        from dotenv import load_dotenv

        load_dotenv(Path(__file__).with_name(".env"))
        load_dotenv()  # also look in the current folder
    except ImportError:
        pass


def env(*names: str) -> str:
    """First non-empty environment variable among `names`."""
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    return ""


def check_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None:
        raise RuntimeError(
            "FFmpeg is not installed, and Swarify needs it to make MP3s.\n"
            "  Windows:  winget install ffmpeg\n"
            "  Mac:      brew install ffmpeg\n"
            "  Linux:    sudo apt install ffmpeg\n"
            "Then close and reopen your terminal and try again."
        )


# ---------------------------------------------------------------------------
# Spotify: turn a URL into a list of Tracks
# ---------------------------------------------------------------------------

_SPOTIFY_RE = re.compile(
    r"(?:open\.spotify\.com/(?:intl-[a-z]{2}/)?|spotify:)"
    r"(track|playlist|album)[/:]([A-Za-z0-9]+)"
)


def parse_spotify_url(text: str) -> tuple[str, str] | None:
    """Return (kind, id) for a Spotify track/playlist/album URL, else None.

    Works with normal links, links with ?si=... junk, intl-xx links,
    and spotify:track:... URIs.
    """
    match = _SPOTIFY_RE.search(text.strip())
    if not match:
        return None
    return match.group(1), match.group(2)


def spotify_client(use_oauth: bool = False):
    """Log in to Spotify.

    Default (easy): "client credentials" - no login popup, works for
    public playlists/albums/tracks, and works on a server/Docker.
    With use_oauth=True: logs in as you in the browser, which is the
    only way to read your *private* playlists.
    """
    load_env()
    client_id = env("SPOTIPY_CLIENT_ID", "CLIENT_ID")
    client_secret = env("SPOTIPY_CLIENT_SECRET", "CLIENT_SECRET")
    if not client_id or not client_secret:
        raise RuntimeError(
            "Spotify keys are missing. Copy .env.example to .env and fill in:\n"
            "  SPOTIPY_CLIENT_ID=...\n"
            "  SPOTIPY_CLIENT_SECRET=...\n"
            "Get free keys at https://developer.spotify.com/dashboard "
            "(see README, step 2).\n"
            "Tip: YouTube links and plain song names work without Spotify keys."
        )

    import spotipy
    from spotipy.oauth2 import SpotifyClientCredentials, SpotifyOAuth

    if use_oauth:
        redirect_uri = env("SPOTIPY_REDIRECT_URI", "REDIRECT_URI") or "http://127.0.0.1:8888/callback"
        auth = SpotifyOAuth(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            scope="playlist-read-private user-library-read",
            cache_path=str(Path(__file__).with_name(".spotify-cache")),
        )
    else:
        auth = SpotifyClientCredentials(client_id=client_id, client_secret=client_secret)
    return spotipy.Spotify(auth_manager=auth, requests_timeout=20)


def _track_from_spotify(item: dict | None, album: str = "") -> Track | None:
    """Convert one Spotify track object to a Track (None = skip it)."""
    if not item or not item.get("name"):
        return None  # removed / local file in a playlist
    artists = ", ".join(a["name"] for a in item.get("artists", []) if a.get("name"))
    duration_ms = item.get("duration_ms")
    return Track(
        title=item["name"],
        artist=artists,
        duration_seconds=round(duration_ms / 1000) if duration_ms else None,
        album=album or (item.get("album") or {}).get("name", ""),
    )


def get_spotify_tracks(kind: str, spotify_id: str, sp=None, use_oauth: bool = False) -> list[Track]:
    """All tracks for a Spotify track / playlist / album (handles paging)."""
    sp = sp or spotify_client(use_oauth=use_oauth)
    tracks: list[Track] = []

    if kind == "track":
        track = _track_from_spotify(sp.track(spotify_id))
        return [track] if track else []

    if kind == "playlist":
        page = sp.playlist_tracks(spotify_id, limit=100)
        while page:
            for item in page.get("items", []):
                track = _track_from_spotify((item or {}).get("track"))
                if track:
                    tracks.append(track)
            page = sp.next(page) if page.get("next") else None
        return tracks

    if kind == "album":
        album = sp.album(spotify_id)
        page = album.get("tracks") or {}
        while page:
            for item in page.get("items", []):
                track = _track_from_spotify(item, album=album.get("name", ""))
                if track:
                    tracks.append(track)
            page = sp.next(page) if page.get("next") else None
        return tracks

    raise ValueError(f"Unsupported Spotify link type: {kind}")


# ---------------------------------------------------------------------------
# YouTube: find the right video, then download its audio as MP3
# ---------------------------------------------------------------------------

_BAD_WORDS = ("live", "cover", "karaoke", "remix", "sped up", "slowed", "nightcore", "8d audio", "reaction")


def score_candidate(track: Track, video: dict) -> float:
    """Higher = better match. Prefers the right length and 'official audio'."""
    title = (video.get("title") or "").lower()
    channel = (video.get("channel") or video.get("uploader") or "").lower()
    score = 0.0

    for word in re.findall(r"[a-z0-9]+", track.title.lower()):
        if len(word) > 2 and word in title:
            score += 2
    for word in re.findall(r"[a-z0-9]+", track.artist.lower()):
        if len(word) > 2 and (word in title or word in channel):
            score += 2

    if "official audio" in title or channel.endswith("- topic"):
        score += 6
    elif "official" in title:
        score += 3
    if "lyric" in title:
        score -= 1  # lyric videos are fine, just not first choice

    wanted = track.title.lower()
    for bad in _BAD_WORDS:
        if bad in title and bad not in wanted:
            score -= 8

    duration = video.get("duration")
    if track.duration_seconds and duration:
        diff = abs(duration - track.duration_seconds)
        score -= min(diff / 10, 20)  # wrong length usually = wrong version
        if diff <= 3:
            score += 5
    return score


class _QuietLogger:
    """Stops yt-dlp printing raw ERROR lines; we show friendly errors instead."""

    def debug(self, message):
        pass

    def warning(self, message):
        pass

    def error(self, message):
        pass


def friendly_error(error: Exception) -> str:
    text = str(error)
    if "CERTIFICATE_VERIFY_FAILED" in text or "SSL" in text:
        return "Could not reach YouTube securely (SSL/network problem). Check your internet connection and try again."
    if "Sign in to confirm" in text or "age" in text.lower() and "restrict" in text.lower():
        return "YouTube is blocking this video (age/sign-in restriction)."
    if "Video unavailable" in text or "Private video" in text:
        return "That YouTube video is unavailable or private."
    return text.splitlines()[0][:300] if text else "Unknown error."


def search_youtube(track: Track, results: int = 5) -> dict | None:
    """Search YouTube and return the best-matching video info, or None."""
    import yt_dlp

    options = {"quiet": True, "no_warnings": True, "logger": _QuietLogger(),
               "extract_flat": True, "skip_download": True}
    with yt_dlp.YoutubeDL(options) as ydl:
        found = ydl.extract_info(f"ytsearch{results}:{track.search_query}", download=False)
    entries = [e for e in (found or {}).get("entries", []) if e]
    if not entries:
        return None
    best = max(entries, key=lambda video: score_candidate(track, video))
    if not best.get("url") and best.get("id"):
        best["url"] = f"https://www.youtube.com/watch?v={best['id']}"
    return best


def download_audio(
    youtube_url: str,
    output_dir: Path,
    filename: str,
    quality: str = "192",
    progress: bool = False,
) -> Path:
    """Download one video's audio as <output_dir>/<filename>.mp3."""
    import yt_dlp

    check_ffmpeg()
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"{clean_filename(filename)}.mp3"

    def hook(status: dict) -> None:
        if progress and status.get("status") == "downloading":
            percent = status.get("_percent_str", "").strip()
            print(f"\r  downloading... {percent}", end="", flush=True)

    options = {
        "format": "bestaudio/best",
        "noplaylist": True,
        "quiet": not progress,
        "no_warnings": True,
        "logger": _QuietLogger(),
        "writethumbnail": True,  # becomes the MP3 cover art
        "outtmpl": str(output_dir / f"{clean_filename(filename)}.%(ext)s"),
        "progress_hooks": [hook] if progress else [],
        "postprocessors": [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": quality},
            {"key": "FFmpegMetadata"},
            {"key": "EmbedThumbnail"},
        ],
    }
    with yt_dlp.YoutubeDL(options) as ydl:
        ydl.download([youtube_url])
    if progress:
        print("\r  downloading... done   ")
    if not target.exists():
        raise RuntimeError("Download finished but the MP3 file was not created.")
    return target


# ---------------------------------------------------------------------------
# The main job: input -> list of tracks -> download each one
# ---------------------------------------------------------------------------

_YOUTUBE_RE = re.compile(r"(youtube\.com/watch|youtu\.be/|music\.youtube\.com/watch)")


def tracks_from_input(text: str, use_oauth: bool = False) -> list[Track]:
    """Figure out what the user pasted and return the tracks for it."""
    text = text.strip()
    if not text:
        raise ValueError("Please paste a Spotify/YouTube link, or type a song name.")

    spotify = parse_spotify_url(text)
    if spotify:
        kind, spotify_id = spotify
        tracks = get_spotify_tracks(kind, spotify_id, use_oauth=use_oauth)
        if not tracks:
            raise ValueError("No playable tracks found at that Spotify link.")
        return tracks

    if "spotify.com" in text or text.startswith("spotify:"):
        raise ValueError("That Spotify link is not a track, playlist or album link.")

    if _YOUTUBE_RE.search(text):
        # A direct YouTube link: one "track", downloaded as-is.
        return [Track(title="", artist="", album=text)]  # album field holds the URL

    # Anything else is treated as a song search, e.g. "shape of you ed sheeran".
    return [Track(title=text)]


def process(
    text: str,
    output_dir: Path = DEFAULT_OUTPUT,
    quality: str = "192",
    limit: int | None = None,
    dry_run: bool = False,
    use_oauth: bool = False,
    progress: bool = False,
    on_result=None,
) -> list[Result]:
    """Download everything `text` points to. One failure never stops the rest."""
    tracks = tracks_from_input(text, use_oauth=use_oauth)
    if limit:
        tracks = tracks[:limit]

    results: list[Result] = []
    for track in tracks:
        result = _process_one(track, output_dir, quality, dry_run, progress)
        results.append(result)
        if on_result:
            on_result(result, len(results), len(tracks))
    return results


def _process_one(track: Track, output_dir: Path, quality: str, dry_run: bool, progress: bool) -> Result:
    direct_url = track.album if _YOUTUBE_RE.search(track.album or "") else ""
    label = track.label or direct_url
    try:
        if direct_url:
            youtube_url, filename = direct_url, "youtube-audio"
            # Use the video's real title as the file name.
            import yt_dlp

            with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "logger": _QuietLogger(), "skip_download": True}) as ydl:
                info = ydl.extract_info(direct_url, download=False)
            filename = (info or {}).get("title") or filename
            label = filename
        else:
            video = search_youtube(track)
            if not video:
                return Result(track=label, status="failed", error="No matching video found on YouTube.")
            youtube_url = video.get("url") or video.get("webpage_url", "")
            filename = track.label

        if dry_run:
            return Result(track=label, status="found", youtube_url=youtube_url)

        existing = output_dir / f"{clean_filename(filename)}.mp3"
        if existing.exists():
            return Result(track=label, status="skipped", file=str(existing), youtube_url=youtube_url)

        saved = download_audio(youtube_url, output_dir, filename, quality, progress)
        return Result(track=label, status="downloaded", file=str(saved), youtube_url=youtube_url)
    except Exception as error:  # keep going with the next song
        return Result(track=label, status="failed", error=friendly_error(error))


# ---------------------------------------------------------------------------
# Web UI (Flask) - one page, no separate frontend folder needed
# ---------------------------------------------------------------------------

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Swarify</title>
<style>
  body { font-family: system-ui, sans-serif; background:#f6f6f4; color:#1c1c1a;
         margin:0; padding:40px 16px; }
  main { max-width:560px; margin:0 auto; background:#fff; border:1px solid #e3e3de;
         border-radius:12px; padding:28px; }
  h1 { margin:0 0 4px; font-size:26px; }
  p.sub { margin:0 0 20px; color:#666; font-size:14px; }
  label { display:block; font-size:13px; font-weight:600; margin:14px 0 6px; }
  input, select { width:100%; box-sizing:border-box; padding:11px; font-size:15px;
                  border:1px solid #ccc; border-radius:8px; }
  .row { display:flex; gap:12px; } .row > div { flex:1; }
  button { margin-top:20px; width:100%; padding:12px; font-size:16px; font-weight:600;
           color:#fff; background:#1a7f4b; border:0; border-radius:8px; cursor:pointer; }
  button:disabled { background:#9db8a9; cursor:wait; }
  #status { margin-top:16px; font-size:14px; color:#555; }
  ul { padding-left:18px; font-size:14px; line-height:1.7; }
  .err { color:#b3261e; } a { color:#1a7f4b; }
</style></head><body><main>
  <h1>Swarify</h1>
  <p class="sub">Paste a Spotify track / playlist / album link, a YouTube link,
     or just type a song name. MP3s are saved in the <b>downloads</b> folder
     on the computer running Swarify.</p>
  <form id="form">
    <label for="url">Link or song name</label>
    <input id="url" placeholder="https://open.spotify.com/playlist/…  or  shape of you ed sheeran" required>
    <div class="row">
      <div><label for="quality">Quality</label>
        <select id="quality"><option>128</option><option selected>192</option><option>320</option></select></div>
      <div><label for="limit">Max songs (blank = all)</label>
        <input id="limit" type="number" min="1" placeholder="All"></div>
    </div>
    <button id="go" type="submit">Download MP3</button>
  </form>
  <div id="status"></div><ul id="results"></ul>
<script>
const form = document.getElementById('form'), statusEl = document.getElementById('status'),
      resultsEl = document.getElementById('results'), go = document.getElementById('go');
form.addEventListener('submit', async (e) => {
  e.preventDefault();
  go.disabled = true; resultsEl.innerHTML = '';
  statusEl.textContent = 'Working… a playlist can take a few minutes. Keep this tab open.';
  try {
    const res = await fetch('/api/download', { method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({ url: document.getElementById('url').value,
        quality: document.getElementById('quality').value,
        limit: document.getElementById('limit').value || null }) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Something went wrong.');
    statusEl.textContent = data.summary;
    for (const r of data.results) {
      const li = document.createElement('li');
      if (r.status === 'failed') { li.className='err'; li.textContent = r.track + ' — ' + r.error; }
      else {
        li.textContent = r.track + ' — ' + r.status + ' ';
        if (r.file) { const a=document.createElement('a');
          a.href='/files/' + encodeURIComponent(r.file.split(/[\\\\/]/).pop());
          a.textContent='save MP3'; li.appendChild(a); }
      }
      resultsEl.appendChild(li);
    }
  } catch (err) { statusEl.innerHTML = '<span class="err">' + err.message + '</span>'; }
  go.disabled = false;
});
</script></main></body></html>"""


def create_app(output_dir: Path = DEFAULT_OUTPUT):
    from flask import Flask, jsonify, request, send_from_directory
    from werkzeug.utils import safe_join

    app = Flask(__name__)
    output_dir = Path(output_dir)

    @app.get("/")
    def index():
        return PAGE

    @app.get("/api/health")
    def health():
        return jsonify(ok=True, app="swarify", ffmpeg=shutil.which("ffmpeg") is not None)

    @app.post("/api/download")
    @app.post("/download")  # old route name, kept working
    def download():
        data = request.get_json(silent=True) or {}
        url = (data.get("url") or data.get("spotify_url") or "").strip()
        quality = str(data.get("quality") or "192")
        if not url:
            return jsonify(error="Please paste a link or type a song name."), 400
        if quality not in QUALITIES:
            return jsonify(error=f"Quality must be one of {', '.join(QUALITIES)}."), 400
        try:
            limit = int(data["limit"]) if data.get("limit") else None
            if limit is not None and limit < 1:
                raise ValueError
        except (TypeError, ValueError):
            return jsonify(error="Max songs must be a positive number."), 400

        try:
            results = process(url, output_dir=output_dir, quality=quality, limit=limit)
        except Exception as error:
            return jsonify(error=str(error)), 400

        done = sum(r.status in ("downloaded", "skipped") for r in results)
        return jsonify(
            summary=f"Done: {done} of {len(results)} song(s) ready in the downloads folder.",
            results=[r.__dict__ for r in results],
        )

    @app.get("/files/<path:name>")
    def files(name):
        """Let the browser save an MP3 that Swarify downloaded."""
        path = safe_join(str(output_dir.resolve()), name)
        if not path or not Path(path).is_file():
            return jsonify(error="File not found."), 404
        return send_from_directory(output_dir.resolve(), Path(path).name, as_attachment=True)

    return app


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def print_result(result: Result, done: int, total: int) -> None:
    marks = {"downloaded": "✓", "skipped": "↷ already have it:", "found": "→", "failed": "✗"}
    line = f"[{done}/{total}] {marks.get(result.status, result.status)} {result.track}"
    if result.status == "found" and result.youtube_url:
        line += f"\n        {result.youtube_url}"
    if result.status == "failed" and result.error:
        line += f"\n        {result.error}"
    print(line)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="swarify",
        description="Download MP3s for Spotify tracks/playlists/albums, YouTube links, or song names.",
        epilog='Examples:\n  python swarify.py "https://open.spotify.com/track/..."\n'
        '  python swarify.py "shape of you ed sheeran"\n'
        "  python swarify.py --web",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("input", nargs="*", help="Spotify/YouTube link or song name (asks if empty)")
    parser.add_argument("-o", "--output", default=str(DEFAULT_OUTPUT), help="folder for MP3s (default: downloads)")
    parser.add_argument("-q", "--quality", choices=QUALITIES, default="192", help="MP3 quality in kbps (default: 192)")
    parser.add_argument("-n", "--limit", type=int, help="only download the first N songs")
    parser.add_argument("--dry-run", action="store_true", help="show what would download, download nothing")
    parser.add_argument("--oauth", action="store_true", help="log in as you (needed for private playlists)")
    parser.add_argument("--web", action="store_true", help="start the web page instead of the command line")
    parser.add_argument("--host", default="127.0.0.1", help="web host (default: 127.0.0.1, use 0.0.0.0 in Docker)")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "5000")),
                        help="web port (default: $PORT or 5000)")
    args = parser.parse_args(argv)

    load_env()
    output_dir = Path(args.output).expanduser()

    if args.web:
        print(f"Swarify web page: http://{args.host}:{args.port}  (Ctrl+C to stop)")
        app = create_app(output_dir)
        try:
            from waitress import serve  # proper server, also used when deployed

            serve(app, host=args.host, port=args.port)
        except ImportError:
            app.run(host=args.host, port=args.port)
        return 0

    text = " ".join(args.input).strip()
    if not text:  # easy interactive mode
        print("Swarify - paste a Spotify/YouTube link, or type a song name.")
        text = input("Link or song name: ").strip()
        if not text:
            print("Nothing entered, bye.")
            return 1

    try:
        if not args.dry_run:
            check_ffmpeg()
        results = process(
            text,
            output_dir=output_dir,
            quality=args.quality,
            limit=args.limit,
            dry_run=args.dry_run,
            use_oauth=args.oauth,
            progress=True,
            on_result=print_result,
        )
    except Exception as error:
        print(f"\nError: {error}", file=sys.stderr)
        return 1

    ok = sum(r.status in ("downloaded", "skipped", "found") for r in results)
    failed = len(results) - ok
    print(f"\nDone: {ok} ok, {failed} failed." + (f" MP3s are in: {output_dir.resolve()}" if not args.dry_run else ""))
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
