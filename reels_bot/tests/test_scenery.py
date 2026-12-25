import numpy as np

import footage
import scenery

COLOURS = ((82, 42, 165), (255, 70, 190), (40, 235, 255))


def test_every_scene_is_a_moving_colour_picture():
    for kind in scenery.KINDS:
        p = scenery.Painter(kind, 160, 90, COLOURS, 3)
        a, b = p.paint(0.0), p.paint(1.0)
        assert a.shape == (160, 90, 3) and 0 <= a.min() and a.max() <= 1
        assert a.std() > 0.03 and np.abs(a - b).mean() > 0.002


def test_picture_changes_at_the_cuts(tmp_path):
    out = tmp_path / "f.npy"
    footage.build([], 3.0, 270, 480, 1, out, COLOURS, [1.5])
    mm = np.load(out, mmap_mode="r").astype(float)
    step = np.abs(np.diff(mm, axis=0)).mean(axis=(1, 2, 3))
    assert 29 <= int(np.argmax(step)) <= 33 and mm.shape[1:] == (160, 90, 3)
