"""A damaged upload must not stop the daily videos (2026-12-25: a 4-byte mp3 was first in the queue)."""
import subprocess
from types import SimpleNamespace

import pytest

import make_reel

CFG = {"music_dir": "music", "history_file": "output/history.json", "avoid_repeat_last": 10,
       "speedup_probability": 0.0, "speedup_factor": 1.18}


def _setup(tmp_path, monkeypatch, good: bool = True):
    monkeypatch.setattr(make_reel, "ROOT", tmp_path)
    monkeypatch.delenv("WORKER_URL", raising=False)
    music = tmp_path / "music"
    music.mkdir()
    (music / "Broken.mp3").write_bytes(b"ID3\x04")
    if good:
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=15",
                        str(music / "Good.mp3")], check=True)
    (tmp_path / "queue.txt").write_text("Broken.mp3 | 0:33\nGood.mp3 | 0:02 |  |  | seconds=12\n", "utf-8")


def _opts(song=None):
    return SimpleNamespace(song=song, start=None, speed=None)


def test_damaged_song_is_skipped_and_stays_in_queue_and_list(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    before = (tmp_path / "queue.txt").read_text("utf-8")
    pick, _, samples = make_reel._pick_playable(CFG, _opts())
    assert pick.track.name == "Good.mp3" and pick.start == 2 and pick.seconds == 12 and len(samples)
    assert (tmp_path / "queue.txt").read_text("utf-8") == before
    assert (tmp_path / "music" / "Broken.mp3").exists()


def test_clear_message_when_nothing_is_left_or_that_song_was_asked_for(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, good=False)
    with pytest.raises(SystemExit, match="Müzik listesi boş"):
        make_reel._pick_playable(CFG, _opts())
    with pytest.raises(SystemExit, match="bozuk"):
        make_reel._pick_playable(CFG, _opts("Broken.mp3"))
