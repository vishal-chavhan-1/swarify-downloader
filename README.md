# Swarify

Download MP3s for Spotify tracks, playlists and albums.
Swarify reads the song list from Spotify, finds each song on YouTube,
and saves the audio as an MP3 with cover art.

It also works **without Spotify**: paste a YouTube link, or just type a song name.

> Only download content you have the right to download.

---

## Quick start (2 minutes)

You need **Python 3.10+** and **FFmpeg**:

| | Python | FFmpeg |
|---|---|---|
| Windows | [python.org](https://www.python.org/downloads/) (tick "Add to PATH") | `winget install ffmpeg` |
| Mac | `brew install python` | `brew install ffmpeg` |
| Linux | `sudo apt install python3 python3-venv` | `sudo apt install ffmpeg` |

Then, in this folder:

**Easiest — one command, sets itself up:**

```bash
# Windows: double-click run.bat, or:
run.bat

# Mac / Linux:
./run.sh
```

**Or manually:**

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
python swarify.py
```

Swarify asks what to download. Paste a link, press Enter, done.
MP3s land in the **`downloads`** folder next to `swarify.py`.

---

## Step 2: Spotify keys (only for Spotify links)

YouTube links and song names work with no keys. For Spotify links you need
free API keys — this takes one minute:

1. Go to <https://developer.spotify.com/dashboard> and log in.
2. Click **Create app**. Name it anything (e.g. `Swarify`).
   For **Redirect URI** put `http://127.0.0.1:8888/callback`. Save.
3. Open the app → **Settings** → copy the **Client ID** and **Client Secret**.
4. In this folder, copy `.env.example`, rename the copy to **`.env`**, and fill it in:

```ini
SPOTIPY_CLIENT_ID=paste_your_client_id_here
SPOTIPY_CLIENT_SECRET=paste_your_client_secret_here
SPOTIPY_REDIRECT_URI=http://127.0.0.1:8888/callback
```

Never share your `.env` or commit it to GitHub (it's already in `.gitignore`).

---

## How to use

```bash
# Interactive (asks you)
python swarify.py

# Spotify track / playlist / album
python swarify.py "https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC"
python swarify.py "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd"
python swarify.py "https://open.spotify.com/album/1ATL5GLyefJaxhQzSPVrLX"

# YouTube link, or just a song name (no Spotify keys needed)
python swarify.py "https://www.youtube.com/watch?v=JGwWNGJdvx8"
python swarify.py "shape of you ed sheeran"

# Options
python swarify.py "<playlist link>" --limit 10      # first 10 songs only
python swarify.py "<playlist link>" --quality 320   # 128 / 192 (default) / 320 kbps
python swarify.py "<playlist link>" -o ~/Music      # save somewhere else
python swarify.py "<playlist link>" --dry-run       # preview matches, download nothing
python swarify.py "<private playlist>" --oauth      # log in as you (private playlists)
python swarify.py --help                            # all options
```

Good to know:

- Songs you already have in the output folder are **skipped**, so re-running
  a playlist only fetches what's new.
- One song failing (removed video, no match) doesn't stop the rest —
  you get a ✓/✗ list and a summary at the end.
- `--dry-run` is the safe way to check a big playlist first: it shows the
  exact YouTube video picked for every song.
- **Private playlists** need `--oauth`: a browser window opens once to log
  in to Spotify, and the login is remembered in `.spotify-cache`.
  Public playlists never need this.

## Web page mode

```bash
python swarify.py --web
```

Open <http://127.0.0.1:5000>, paste a link, click **Download MP3**.
Files are saved in `downloads/` on the computer running Swarify, and each
result has a "save MP3" link so a phone/browser can grab the file too.

## Docker

```bash
cp .env.example .env   # fill in your Spotify keys
docker compose up --build
```

Open <http://localhost:5000>. MP3s appear in `./downloads` on your computer.

---

## Deploy the web page online (Render, free)

This repo includes `render.yaml`, so deploying is mostly clicking:

1. Create a free account at <https://render.com> and connect your GitHub.
2. **New → Blueprint**, pick this repository, click **Apply**.
3. When Render asks, paste your `SPOTIPY_CLIENT_ID` and
   `SPOTIPY_CLIENT_SECRET` (step 2 above). Deploy.
4. Your site is live at `https://swarify-downloader.onrender.com`
   (free tier sleeps when idle, so the first visit takes ~a minute).

Note: on a hosted server the MP3s are saved on that server, so use the
"save MP3" link next to each result to get the file onto your device.

## How it works

Everything is one readable Python file: **`swarify.py`**.

1. `parse_spotify_url()` + `get_spotify_tracks()` — read the track list
   from Spotify (all pages of a playlist, removed songs skipped).
2. `search_youtube()` — searches YouTube and picks the best match:
   prefers "official audio", the right song length, and avoids
   live/cover/karaoke versions.
3. `download_audio()` — downloads the audio with yt-dlp and converts it
   to MP3 with FFmpeg, embedding cover art and metadata.

The command line and the web page both call the same `process()` function,
so they always behave the same.

```
swarify/
├── swarify.py          ← the whole app (CLI + web page)
├── requirements.txt    ← 6 packages, that's all
├── .env.example        ← copy to .env, add Spotify keys
├── run.bat / run.sh    ← one-click start (Windows / Mac+Linux)
├── Dockerfile          ← optional
├── docker-compose.yml  ← optional
├── tests/              ← python -m unittest discover -s tests
└── downloads/          ← your MP3s (created automatically)
```

## Troubleshooting

| Problem | Fix |
|---|---|
| `Spotify keys are missing` | Do step 2 above; check the file is named exactly `.env` (not `.env.txt`). |
| `FFmpeg is not installed` | Install it (table at the top), then reopen the terminal. |
| Playlist says no tracks / 404 | It's probably private → add `--oauth`. |
| `invalid_client` from Spotify | Client ID/Secret copied wrong, or extra spaces in `.env`. |
| Wrong version of a song downloaded | Run with `--dry-run` to see the match; or paste the exact YouTube link instead. |
| A song fails with a YouTube error | The video may be age/region restricted. The rest of the playlist still downloads. |
| `python` not found (Windows) | Reinstall Python with "Add to PATH" ticked, or use `py swarify.py`. |

## Tests

```bash
python -m unittest discover -s tests -v
```

No internet or Spotify keys needed for the tests.

## License

MIT — see [LICENSE](LICENSE).
