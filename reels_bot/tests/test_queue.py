"""Priority queue: per-video settings from the panel, missing songs are skipped."""
import json

import selection


def _setup(tmp_path, songs, queue_text, cues=None):
    music = tmp_path / "music"
    music.mkdir()
    for name in songs:
        (music / name).write_bytes(b"")
    (music / "cues.json").write_text(json.dumps(cues or {}), "utf-8")
    (tmp_path / "queue.txt").write_text(queue_text, "utf-8")
    return {"music_dir": "music", "history_file": "history.json", "avoid_repeat_last": 3}


def test_queue_line_carries_every_setting(tmp_path):
    cfg = _setup(tmp_path, ["Dani California.mp3"],
                 "dani | 1:05 | gold | 2000 | balls=two-balls | shape=hexagon | mode=heavy | seconds=50 | speed=1.18\n")
    pick = selection.choose(cfg, tmp_path, None, None)
    assert (pick.start, pick.theme, pick.rings) == (65.0, "gold", 2000)
    assert (pick.balls, pick.shape, pick.mode, pick.seconds, pick.speed) == ("two-balls", "hexagon", "heavy", 50.0, 1.18)


def test_random_and_empty_fields_stay_unset(tmp_path):
    cfg = _setup(tmp_path, ["Shucks.mp3"], "shucks |  |  |  | balls=rastgele | shape=\n")
    pick = selection.choose(cfg, tmp_path, None, None)
    assert pick.track.name == "Shucks.mp3"
    assert pick.theme is None and pick.rings is None and pick.balls is None and pick.shape is None


def test_queue_without_start_uses_viral_cue(tmp_path):
    cfg = _setup(tmp_path, ["Shucks.mp3"], "shucks\n", cues={"Shucks.mp3": "1:20"})
    assert selection.choose(cfg, tmp_path, None, None).start == 80.0


def test_song_not_uploaded_is_skipped_but_kept(tmp_path):
    cfg = _setup(tmp_path, ["Dani California.mp3"], "missing song\ndani\n")
    pick = selection.choose(cfg, tmp_path, None, None)
    assert pick.track.name == "Dani California.mp3"
    assert "missing song" in (tmp_path / "queue.txt").read_text("utf-8")


def test_the_old_standard_length_means_the_normal_length():
    assert "seconds" not in selection.parse_extras(["seconds=40"])
    assert selection.parse_extras(["seconds=45", "balls=growing"]) == {"seconds": 45.0, "balls": "growing"}
