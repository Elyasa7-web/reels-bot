import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import effects  # noqa: E402


def test_punch_fades_out_after_breakout():
    assert effects.punch_amount(0.0) == 1.0
    assert effects.punch_amount(effects.PUNCH_SECONDS) == 0.0


def test_impact_punch_splits_and_brightens():
    buf = np.zeros((4, 40, 3), np.float32)
    buf[:, 20] = 1.0
    out = effects.impact_punch(buf, 1.0)
    assert out[0, 20 + effects.SPLIT_PX, 0] > out[0, 20, 0]       # red moved right
    assert out.min() > 0                                         # flash lifts blacks


def test_finale_label_sequence():
    assert effects.finale_label(900, 1000, True, -1) is None
    assert effects.finale_label(200, 1000, True, -1)[0] == "ALMOST FREE..."
    assert effects.finale_label(30, 1000, True, -1)[0] == "LAST ONES!"
    assert effects.finale_label(200, 1000, False, -1) is None
    assert effects.finale_label(0, 1000, True, 0.2)[0] == "ESCAPED!"


def test_dither_is_tiny():
    grain = effects.make_grain(8, 8, 1)
    assert np.abs(grain).max() <= effects.GRAIN + 1e-7
    assert not np.allclose(effects.dither(np.zeros((8, 8, 3), np.float32), grain, 1), 0)


def test_progress_bar_draws_smooth_gradient_bar():
    from PIL import Image
    import effects
    img = Image.new("RGB", (1080, 400))
    effects.progress_bar(img, 0.5, (255, 0, 0), (0, 0, 255), t=1.0)
    px = img.load()
    y = effects.BAR_Y + effects.BAR_H // 2
    left = px[int(1080 * 0.22), y]
    assert left[0] > left[2]                  # filled part starts red (gradient)
    assert sum(px[int(1080 * 0.78), y]) < 200   # unfilled part stays dark
