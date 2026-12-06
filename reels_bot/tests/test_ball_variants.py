"""Two-ball and growing-ball modes: balls collide, energy holds, everything stays inside."""
import math
import random

import numpy as np

from sim import Ball, Scene, Window, build_offsets, collide_balls, simulate


def _scene(**kw) -> tuple:
    fps = 60
    windows = [Window(120, 200, 80), Window(500, 840, 200)]
    offs = build_offsets(windows, random.Random(1))
    base = dict(rings=280, inner_r=225, spacing=10.0, ball_r=10, ball_speed=1150, hw=0.32,
                seed=7, offsets=tuple(offs.tolist()))
    base.update(kw)
    return Scene(**base), windows, fps


def test_head_on_collision_swaps_velocities():
    a = Ball(200.0, 500.0, random.Random(1), (0.0, 0.0))
    b = Ball(200.0, 500.0, random.Random(2), (0.0, 0.0))
    a.p, b.p = [0.0, 0.0], [15.0, 0.0]
    a.v, b.v = [300.0, 0.0], [-100.0, 0.0]
    assert collide_balls(a, b, 10.0, 10.0)
    assert math.isclose(a.v[0], -100.0) and math.isclose(b.v[0], 300.0)
    assert math.hypot(b.p[0] - a.p[0], b.p[1] - a.p[1]) >= 20.0


def test_two_balls_stay_inside_and_both_are_drawn():
    scene, windows, fps = _scene(balls=2)
    states = simulate(scene, windows, fps, 14.0, 1.0)
    playing = [s for s in states if s.outro < 0]
    assert all(len(s.extra) == 1 for s in states)
    for s in playing:
        x, y = s.extra[0][:2]
        assert math.hypot(x, y) <= scene.inner_r - scene.ball_r + 1.0
    assert states[-1].removed == scene.rings


def test_growing_ball_grows_but_never_past_the_cap():
    scene, windows, fps = _scene(ball_r=7, grow_px=0.55)
    states = simulate(scene, windows, fps, 14.0, 1.0)
    radii = np.array([s.ball_r for s in states])
    assert radii[0] == 7 and radii.max() > 12 and radii.max() <= 30.0
    assert np.all(np.diff(radii) >= 0)                  # it only grows
