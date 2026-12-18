"""Tests for Swarify. Run from the project folder:

    python -m unittest discover -s tests -v

No internet and no Spotify keys needed - network parts are faked.
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import swarify
from swarify import Track


class TestParseSpotifyUrl(unittest.TestCase):
    def test_track_playlist_album(self):
        self.assertEqual(
            swarify.parse_spotify_url("https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC?si=abc"),
            ("track", "4uLU6hMCjMI75M1A2tKUQC"),
        )
        self.assertEqual(
            swarify.parse_spotify_url("https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd"),
            ("playlist", "37i9dQZF1DX0XUsuxWHRQd"),
        )
        self.assertEqual(
            swarify.parse_spotify_url("https://open.spotify.com/intl-de/album/1ATL5GLyefJaxhQzSPVrLX"),
            ("album", "1ATL5GLyefJaxhQzSPVrLX"),
        )
        self.assertEqual(swarify.parse_spotify_url("spotify:track:abc123"), ("track", "abc123"))

    def test_not_spotify(self):
        self.assertIsNone(swarify.parse_spotify_url("shape of you ed sheeran"))
        self.assertIsNone(swarify.parse_spotify_url("https://open.spotify.com/artist/abc123"))


class TestCleanFilename(unittest.TestCase):
    def test_removes_illegal_characters(self):
        self.assertEqual(swarify.clean_filename('A/B: "Song" *live?*'), "AB Song live")
        self.assertEqual(swarify.clean_filename("   "), "untitled")


class FakeSpotify:
    """Pretends to be Spotify: a 3-track playlist over 2 pages, one removed song."""

    def track(self, _id):
        return {"name": "One Song", "artists": [{"name": "Singer"}], "duration_ms": 200_000,
                "album": {"name": "The Album"}}

    def playlist_tracks(self, _id, limit=100):
        return {"next": "page2", "items": [
            {"track": {"name": "First", "artists": [{"name": "A"}], "duration_ms": 180_000}},
            {"track": None},  # removed song - must be skipped, not crash
        ]}

    def next(self, _page):
        return {"next": None, "items": [
            {"track": {"name": "Second", "artists": [{"name": "B"}], "duration_ms": 190_000}},
        ]}


class TestGetSpotifyTracks(unittest.TestCase):
    def test_playlist_paging_and_removed_tracks(self):
        tracks = swarify.get_spotify_tracks("playlist", "x", sp=FakeSpotify())
        self.assertEqual([t.title for t in tracks], ["First", "Second"])
        self.assertEqual(tracks[0].duration_seconds, 180)

    def test_single_track(self):
        tracks = swarify.get_spotify_tracks("track", "x", sp=FakeSpotify())
        self.assertEqual(tracks[0].label, "Singer - One Song")


class TestPickBestVideo(unittest.TestCase):
    def test_official_audio_with_right_length_wins(self):
        track = Track(title="Shape of You", artist="Ed Sheeran", duration_seconds=234)
        videos = [
            {"title": "Shape of You (Live Cover)", "channel": "Random", "duration": 300},
            {"title": "Ed Sheeran - Shape of You (Official Audio)", "channel": "Ed Sheeran", "duration": 234},
            {"title": "Shape of You karaoke", "channel": "Karaoke", "duration": 234},
        ]
        best = max(videos, key=lambda v: swarify.score_candidate(track, v))
        self.assertIn("Official Audio", best["title"])


class TestProcess(unittest.TestCase):
    def test_dry_run_finds_without_downloading(self):
        fake_video = {"url": "https://www.youtube.com/watch?v=xyz", "title": "x"}
        with patch.object(swarify, "search_youtube", return_value=fake_video), \
             patch.object(swarify, "download_audio") as download:
            results = swarify.process("shape of you ed sheeran", dry_run=True)
        self.assertEqual(results[0].status, "found")
        download.assert_not_called()

    def test_existing_file_is_skipped(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            (output / "shape of you.mp3").write_bytes(b"already here")
            fake_video = {"url": "https://www.youtube.com/watch?v=xyz", "title": "x"}
            with patch.object(swarify, "search_youtube", return_value=fake_video), \
                 patch.object(swarify, "download_audio") as download:
                results = swarify.process("shape of you", output_dir=output)
            self.assertEqual(results[0].status, "skipped")
            download.assert_not_called()

    def test_one_failure_does_not_stop_the_rest(self):
        fake_video = {"url": "https://www.youtube.com/watch?v=xyz", "title": "x"}
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(swarify, "tracks_from_input",
                          return_value=[Track(title="Bad"), Track(title="Good")]), \
             patch.object(swarify, "search_youtube", side_effect=[None, fake_video]), \
             patch.object(swarify, "download_audio",
                          return_value=Path(folder) / "Good.mp3"):
            results = swarify.process("anything", output_dir=Path(folder))
        self.assertEqual([r.status for r in results], ["failed", "downloaded"])


class TestWebApp(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.client = swarify.create_app(Path(self.folder.name)).test_client()

    def tearDown(self):
        self.folder.cleanup()

    def test_home_and_health(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        health = self.client.get("/api/health").get_json()
        self.assertTrue(health["ok"])

    def test_download_validation(self):
        self.assertEqual(self.client.post("/api/download", json={}).status_code, 400)
        bad = self.client.post("/api/download", json={"url": "x", "quality": "999"})
        self.assertEqual(bad.status_code, 400)

    def test_download_success_and_file_route(self):
        (Path(self.folder.name) / "Song.mp3").write_bytes(b"fake mp3")
        fake = [swarify.Result(track="Song", status="downloaded", file="downloads/Song.mp3")]
        with patch.object(swarify, "process", return_value=fake):
            response = self.client.post("/api/download", json={"url": "song name"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["results"][0]["status"], "downloaded")
        self.assertEqual(self.client.get("/files/Song.mp3").status_code, 200)
        self.assertEqual(self.client.get("/files/nope.mp3").status_code, 404)


if __name__ == "__main__":
    unittest.main()
