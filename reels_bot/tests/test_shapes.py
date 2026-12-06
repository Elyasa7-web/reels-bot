"""Polygon rings: the norm, the wall point and the bouncing ball stay consistent."""
import math
import random

import numpy as np

from sim import Ball, shape_norm, wall_scale


def test_circle_norm_is_radius():
    assert shape_norm(100.0, 1.3, 0) == 100.0
    assert wall_scale(1.3, 0) == 1.0


def test_hexagon_face_centre_and_corner():
    sides, phase = 6, math.pi / 2 - math.pi / 6           # flat floor
    seg = 2 * math.pi / sides
    face = phase + seg / 2                                 # straight down
    assert math.isclose(face, math.pi / 2)
    assert math.isclose(shape_norm(100.0, face, sides, phase), 100.0)
    corner = phase                                         # corners stick out by 1/cos(30°)
    assert math.isclose(wall_scale(corner, sides, phase), 1 / math.cos(math.pi / 6))


def test_ball_stays_inside_every_shape():
    for sides in (0, 4, 5, 6, 8):
        phase = (math.pi / 2 - math.pi / sides) if sides else 0.0
        ball = Ball(300.0, 900.0, random.Random(sides), (0.0, 1500.0), sides, phase)
        hits = 0
        for _ in range(600):                               # 10 s at 60 fps
            hits += len(ball.step(1 / 60))
            r = math.hypot(*ball.p)
            norm = shape_norm(r, math.atan2(ball.p[1], ball.p[0]), sides, phase)
            assert norm <= 300.0 + 1e-6
        assert hits > 5


def test_wall_point_lies_on_the_wall():
    sides, phase = 4, math.pi / 4
    ball = Ball(200.0, 800.0, random.Random(1), (0.0, 0.0), sides, phase)
    for a in np.linspace(0, 2 * math.pi, 13):
        x, y = ball.wall_point(float(a))
        assert math.isclose(float(shape_norm(math.hypot(x, y), math.atan2(y, x), sides, phase)), 200.0)
