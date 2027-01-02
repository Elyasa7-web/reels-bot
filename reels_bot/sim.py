"""Ring Escape simulation, modelled on the reference reels.

Two phases alternate:
  INSIDE   - the ball bounces around inside the inner ring, the counter is frozen
             and the music is muffled. The ball is steered so it never wanders into
             the open gap by accident.
  ESCAPING - the ball is in the gap "tunnel": the gaps of the next rings are
             (almost) aligned like a staircase, so the ball breaks them ONE BY ONE
             (60-130 per second); the whole ring stack slides inward with every
             ring, and the music is open and loud. At the end of the tunnel the
             next ring's gap points elsewhere, so the ball bounces back inside.

Escape windows are planned from the music energy (they start on strong onsets /
drops) and the last one is a long finale that ends exactly when the music section
ends. The ring count is the sum of rings broken in all windows, so the counter
reaches 0 together with the music.
"""
import math
import random
from dataclasses import dataclass

import numpy as np

TWO_PI = 2 * math.pi
GRAVITY_DEFAULT = 1500.0
TAIL_RINGS = 400  # closed rings beyond the last tunnel (never broken)
GROW_MAX_R = 30.0             # growing ball stops here (gap is ~135 px wide)
GROW_ON_ESCAPE = 1.5          # extra radius each time the ball breaks out  # time the ball spends trapped between two escapes


@dataclass(frozen=True)
class Scene:
    rings: int
    inner_r: float
    spacing: float
    ball_r: float
    ball_speed: float
    hw: float                 # gap half-width (rad)
    seed: int
    offsets: tuple            # per-ring gap angle (relative to the global rotation)
    gravity: tuple = (0.0, GRAVITY_DEFAULT)   # game mode: direction + strength (px/s²)
    sides: int = 0            # ring shape: 0 = circle, 4 = square, 6 = hexagon ...
    balls: int = 1            # 2 = a second ball bounces inside too (ball-ball collisions)
    grow_px: float = 0.0      # growing ball: radius added on every wall hit
    shape_phase: float = 0.0  # polygon orientation (rad)


# ---------------------------------------------------------------- ring shapes
# A polygon ring is the set of points whose "polygon norm" (distance to the
# nearest face line, measured from the centre) equals its radius. With that norm
# every ring formula (spacing, gap, core) works unchanged for any shape.
def _local(theta, sides: int, phase: float):
    seg = TWO_PI / sides
    return np.mod(theta - phase, seg) - seg / 2


def shape_norm(r, theta, sides: int, phase: float = 0.0):
    """Euclidean radius -> polygon norm (identity for a circle). numpy or float."""
    if not sides:
        return r
    return r * np.cos(_local(theta, sides, phase))


def wall_scale(theta, sides: int, phase: float = 0.0):
    """Euclidean distance to the wall at angle theta, per unit of polygon norm."""
    if not sides:
        return 1.0 if np.isscalar(theta) else np.ones_like(theta)
    return 1.0 / np.cos(_local(theta, sides, phase))


def face_normals(sides: int, phase: float) -> list:
    seg = TWO_PI / sides
    return [(math.cos(phase + seg * (i + 0.5)), math.sin(phase + seg * (i + 0.5))) for i in range(sides)]


@dataclass(frozen=True)
class Window:
    start: int                # planned first frame of the escape
    end: int                  # last frame of the escape (exclusive)
    rings: int                # rings broken in this window


@dataclass(frozen=True)
class FrameState:
    t: float
    s_disp: float             # continuous ring offset (rings broken incl. fraction)
    removed: int              # whole rings broken so far
    rot: float                # global gap rotation
    hw: float
    ball: tuple
    trail: tuple
    hue: float
    particles: tuple
    outro: float              # -1 while playing, 0..1 during outro
    hit_flash: float
    open: float               # 1 while escaping (music open), 0 inside (muffled)
    squash: float = 0.0       # 0..1 ball squash right after a bounce
    squash_ang: float = 0.0   # wall normal of the last bounce
    impacts: tuple = ()       # ((angle, age), ...) light ripples on the border
    shock_age: float = 9.0    # seconds since the last escape started (shockwave)
    ball_dir: float = 0.0     # velocity direction (for stretch)
    ball_r: float = 0.0       # current ball radius (growing mode; 0 = scene.ball_r)
    extra: tuple = ()         # other balls: ((x, y, dir, trail), ...)


def ang_diff(a: float, b: float) -> float:
    return abs((a - b + math.pi) % TWO_PI - math.pi)


# --------------------------------------------------------------------------- planning
def _beat_in(beats: np.ndarray, lo: int, hi: int, weight: np.ndarray | None = None) -> int | None:
    """The beat frame in [lo, hi) — the one with the strongest `weight`, else the first."""
    cand = beats[(beats >= lo) & (beats < hi)]
    if len(cand) == 0:
        return None
    if weight is None:
        return int(cand[0])
    return int(cand[np.argmax(weight[np.clip(cand, 0, len(weight) - 1)])])


INTRO_S = (0.3, 0.9)          # the first escape comes at once: feed viewers swipe away from a still opening
PAUSE_S = (1.5, 2.4)          # trapped break between two escapes: short, or viewers get bored
MIN_OPEN_S, MIN_FINALE_S = 2.5, 5.0
CHORUS_SHARE = 0.15           # a break may touch the chorus only this much (at its edges)
PLAN_TRIES = 3000


def _pause_count(play_s: float) -> int:
    """Two trapped breaks in a normal clip, three in a long one (none in very short clips)."""
    return max(0, min(3, int((play_s - 4) / 9)))


def fun_curve(energy: np.ndarray, n: int, fps: int, replay: np.ndarray | None = None) -> np.ndarray:
    """0..1 per frame: how enjoyable the song is there. Loudness over 1.5 s, and - when
    YouTube knows it - mostly the part people replay the most."""
    k = max(1, int(1.5 * fps))
    e = np.pad(np.asarray(energy[:n], float), (0, max(0, n - len(energy))), mode="edge")
    e = np.convolve(np.pad(e, (k // 2, k - k // 2 - 1), mode="edge"), np.ones(k) / k, "valid")
    loud = (e - e.min()) / max(1e-6, float(np.ptp(e)))
    if replay is None or not len(replay) or float(np.ptp(replay)) < 0.05:
        return loud
    r = np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(replay)), replay)
    return 0.6 * r + 0.4 * loud


def _fill_opening_beats(grid: np.ndarray) -> np.ndarray:
    """The beat tracker often misses the first beats of a clip: count back from the first
    one it found, so the opening escape can land on an early beat."""
    if len(grid) < 4:
        return grid
    period = float(np.median(np.diff(grid)))
    early = np.round(grid[0] - period * np.arange(1, int((grid[0] - 1) / period) + 1)).astype(int)
    return np.concatenate([early[::-1], grid])


def plan_windows(energy: np.ndarray, fps: int, play_s: float, rnd: random.Random,
                 rate_range: tuple[float, float], beats: np.ndarray | None = None,
                 replay: np.ndarray | None = None, chorus: np.ndarray | None = None) -> list[Window]:
    """The ball escapes (loud, clear music) in the song's most enjoyable parts and is
    trapped (muffled) in the rest: an escape right away, 2-4 LONG escapes, the finale last.
    `chorus` marks the frames where the ball may not be trapped: when two breaks do not fit
    outside it, there are fewer. Tries many layouts on the beat grid and keeps the one with the best contrast."""
    n = int(play_s * fps)
    fun = fun_curve(energy, n, fps, replay)
    k = max(1, fps // 3)
    e = np.convolve(np.pad(np.asarray(energy[:n], float), (0, max(0, n - len(energy)))), np.ones(k) / k, "same")
    cs = np.concatenate([[0.0], np.cumsum(np.clip(np.diff(e, prepend=e[0]), 0, None))])
    idx = np.arange(n)
    punch = cs[np.minimum(idx + max(1, fps // 10), n)] - cs[idx]     # loudness jump right after a frame
    punch = punch / max(1e-6, float(punch.max()))
    grid = np.asarray(beats if beats is not None else [], int)
    grid = _fill_opening_beats(grid[(grid > 0) & (grid < n)])
    if len(grid) < 4:
        grid = np.arange(fps // 4, n, max(1, fps // 4))
    total = np.concatenate([[0.0], np.cumsum(fun)])

    def snap(t: float) -> int:
        return int(grid[np.argmin(np.abs(grid - t))])

    shrink = min(1.0, play_s / 16)                    # short test clips keep the same proportions
    sung = np.zeros(n + 1) if chorus is None else np.concatenate([[0.0], np.cumsum(chorus[:n])])
    wanted, best, best_score = _pause_count(play_s), None, (-1, -1e9)
    for i in range(PLAN_TRIES):
        pauses = wanted - i * (wanted + 1) // PLAN_TRIES
        if pauses < best_score[0]:
            break                                     # a layout with more breaks already fits
        cuts = [snap(rnd.uniform(*INTRO_S) * fps)]
        for t in sorted(rnd.uniform(cuts[0] / fps, play_s) for _ in range(pauses)):
            cuts += [snap(t * fps), snap((t + rnd.uniform(*PAUSE_S)) * fps)]
        cuts.append(n)
        spans = list(zip(cuts[::2], cuts[1::2]))      # (escape start, escape end)
        need = [MIN_OPEN_S * shrink] * (len(spans) - 1) + [MIN_FINALE_S * shrink]
        if any(e1 - s1 < m * fps for (s1, e1), m in zip(spans, need)):
            continue
        if any(s2 - e1 < 0.8 * PAUSE_S[0] * fps for (_, e1), (s2, _) in zip(spans, spans[1:])):
            continue
        if any(sung[s2] - sung[e1] > CHORUS_SHARE * (s2 - e1) for (_, e1), (s2, _) in zip(spans, spans[1:])):
            continue
        opened = sum(total[e1] - total[s1] for s1, e1 in spans)
        frames = sum(e1 - s1 for s1, e1 in spans)
        contrast = opened / frames - (total[n] - opened) / max(1, n - frames)
        score = (pauses, contrast + 0.3 * float(np.mean([punch[s1] for s1, _ in spans])))
        if score > best_score:
            best, best_score = spans, score
    if best is None:                                  # clip too short for any layout
        best = [(snap(play_s * fps * 0.25), n)]
    rate = rnd.uniform(*rate_range)
    return [Window(s1, e1, max(20, round(rate * (1.1 if e1 == n else 1.0) * (e1 - s1) / fps)))
            for s1, e1 in best]


def build_offsets(windows: list[Window], rnd: random.Random) -> np.ndarray:
    """One tunnel per window, almost straight (it only wanders ~0.13 rad around its own
    direction, so the gap stays where it is); tunnels point in different directions."""
    sizes = [w.rings for w in windows] + [TAIL_RINGS]
    offs = np.zeros(sum(sizes), np.float32)
    base, k = rnd.uniform(0, TWO_PI), 0
    for size in sizes:
        walk = 0.0
        for _ in range(size):
            walk += rnd.gauss(0, 0.012) - 0.004 * walk
            offs[k] = base + walk + rnd.uniform(-0.02, 0.02)
            k += 1
        base += rnd.choice([-1, 1]) * rnd.uniform(1.2, 2.6)
    return offs


# --------------------------------------------------------------------------- simulation
GRAVITY = 1500.0          # px/s², screen-down (classic mode)
SUBSTEPS = 8
MAX_DRIFT = 0.30          # rad/s (~17 deg/s): the rings never turn faster than this on their own
LAUNCHES = 90             # launch directions tried per bounce back into the core
DRIFT_ACCEL = 0.9         # rad/s², so the drift never starts or stops with a jerk
ESCAPE_OUT_PX = 24.0      # the escaping ball rides right on the border circle
# beat lock: the ball's clock may run 20 % slower / 25 % faster so the wall hit that
# opens the gap lands exactly on the beat (same path, invisible at this range)
WARP_RANGE = (0.8, 1.25)
WARP_LEAD_S = (0.12, 1.0)   # bend time when the beat is this far ahead


class Ball:
    """Point mass under gravity inside a circle: exact reflection at the wall and
    energy conservation (speed is re-derived from the energy after each bounce so
    numerical drift never makes the ball die out or speed up)."""

    def __init__(self, wall: float, speed: float, rnd: random.Random, g: tuple = (0.0, GRAVITY),
                 sides: int = 0, phase: float = 0.0):
        self.wall = wall
        self.g = g
        self.sides, self.phase = sides, phase
        self.normals = face_normals(sides, phase) if sides else []
        a = rnd.uniform(0, TWO_PI)
        self.p = [math.cos(a) * wall * 0.3, math.sin(a) * wall * 0.3]
        d = rnd.uniform(0, TWO_PI)
        self.energy = 0.5 * speed * speed               # E = v²/2 - g·p   (at p = 0)
        v = self._speed_at()
        self.v = [math.cos(d) * v, math.sin(d) * v]

    def _speed_at(self) -> float:
        gp = self.g[0] * self.p[0] + self.g[1] * self.p[1]
        return math.sqrt(max(2 * (self.energy + gp), 1e4))

    def step(self, dt: float) -> list:
        """Advance dt; returns [(t_offset, angle), ...] wall hits during the step."""
        hits, h = [], dt / SUBSTEPS
        for i in range(SUBSTEPS):
            self.v[0] += self.g[0] * h
            self.v[1] += self.g[1] * h
            self.p[0] += self.v[0] * h
            self.p[1] += self.v[1] * h
            if self._collide():
                s = self._speed_at() / max(math.hypot(*self.v), 1e-6)
                self.v = [self.v[0] * s, self.v[1] * s]
                hits.append(((i + 1) * h, math.atan2(self.p[1], self.p[0])))
        return hits

    def scale_time(self, s: float) -> None:
        """Run s times faster (s < 1: slower) on the SAME path: speed × s, gravity × s²."""
        self.v = [self.v[0] * s, self.v[1] * s]
        self.g = (self.g[0] * s * s, self.g[1] * s * s)
        self.energy *= s * s

    def reset_energy(self) -> None:
        """After a ball-ball collision the speed changed: make it the new conserved energy."""
        v2 = self.v[0] ** 2 + self.v[1] ** 2
        self.energy = 0.5 * v2 - (self.g[0] * self.p[0] + self.g[1] * self.p[1])

    def _deepest_face(self) -> tuple | None:
        """Unit normal of the wall the ball is pushing through (None = no contact)."""
        if not self.normals:
            d = math.hypot(*self.p)
            return (self.p[0] / d, self.p[1] / d) if d >= self.wall else None
        best = max(self.normals, key=lambda n: self.p[0] * n[0] + self.p[1] * n[1])
        return best if self.p[0] * best[0] + self.p[1] * best[1] >= self.wall else None

    def _collide(self) -> bool:
        """Reflect off every wall the ball crossed (2 in a polygon corner)."""
        hit = False
        for _ in range(2):
            n = self._deepest_face()
            if n is None:
                break
            hit = True
            nx, ny = n
            dot = self.v[0] * nx + self.v[1] * ny
            if dot > 0:
                self.v[0] -= 2 * dot * nx
                self.v[1] -= 2 * dot * ny
            depth = self.p[0] * nx + self.p[1] * ny - self.wall
            self.p = [self.p[0] - depth * nx, self.p[1] - depth * ny]
        return hit

    def wall_point(self, angle: float, radius: float | None = None) -> list:
        """Point on the wall (or on a ring of polygon norm `radius`) at `angle`."""
        d = (self.wall if radius is None else radius) * wall_scale(angle, self.sides, self.phase)
        return [math.cos(angle) * d, math.sin(angle) * d]

    def clone(self) -> "Ball":
        b = Ball.__new__(Ball)
        b.wall, b.energy, b.p, b.v, b.g = self.wall, self.energy, self.p[:], self.v[:], self.g
        b.sides, b.phase, b.normals = self.sides, self.phase, self.normals
        return b

    def predict_hits(self, horizon: float, dt: float) -> list:
        """Future wall hits [(dt_from_now, angle)] — the motion is deterministic."""
        b, out, t = self.clone(), [], 0.0
        while t < horizon:
            out += [(t + o, a) for o, a in b.step(dt)]
            t += dt
        return out

    def bounce_choices(self, angle: float, count: int) -> list:
        """Velocities for a bounce off the wall at `angle`, from straight in to a flat glance."""
        v, nx, ny = self._speed_at(), math.cos(angle), math.sin(angle)
        out = []
        for i in range(count):
            vt = v * (-0.72 + 1.44 * (i + 0.5) / count)
            vr = math.sqrt(max(v * v - vt * vt, 1.0))
            out.append((-nx * vr - ny * vt, -ny * vr + nx * vt))
        return out

    def bounce_inward(self, angle: float, spin: float) -> None:
        """Bounce off the closed ring at the end of the tunnel (energy kept)."""
        self.p = self.wall_point(angle)
        v = self._speed_at()
        vt = max(-0.35 * v, min(0.35 * v, spin * self.wall))
        vr = math.sqrt(max(v * v - vt * vt, 1.0))
        nx, ny = math.cos(angle), math.sin(angle)
        self.v = [-nx * vr - ny * vt, -ny * vr + nx * vt]

    def launch_inward(self, angle: float, rnd: random.Random) -> None:
        """Back from the tunnel: start at the wall, heading inward (energy kept)."""
        self.p = self.wall_point(angle)
        d = angle + math.pi + rnd.uniform(-0.6, 0.6)
        v = self._speed_at()
        self.v = [math.cos(d) * v, math.sin(d) * v]


def collide_balls(a: Ball, b: Ball, ra: float, rb: float) -> bool:
    """Elastic collision of two equal-mass balls (swap the velocity along the contact)."""
    dx, dy = b.p[0] - a.p[0], b.p[1] - a.p[1]
    d = math.hypot(dx, dy)
    if d >= ra + rb or d < 1e-6:
        return False
    nx, ny = dx / d, dy / d
    rel = (a.v[0] - b.v[0]) * nx + (a.v[1] - b.v[1]) * ny
    if rel <= 0:                                   # already moving apart
        return False
    a.v = [a.v[0] - rel * nx, a.v[1] - rel * ny]
    b.v = [b.v[0] + rel * nx, b.v[1] + rel * ny]
    push = (ra + rb - d) / 2 + 0.5
    a.p = [a.p[0] - nx * push, a.p[1] - ny * push]
    b.p = [b.p[0] + nx * push, b.p[1] + ny * push]
    a.reset_energy()
    b.reset_energy()
    return True


def _signed(a: float) -> float:
    return (a + math.pi) % TWO_PI - math.pi


class Court:
    """The balls inside the core. Deterministic, so a clone shows the future exactly."""

    def __init__(self, balls: list, radius: float, inner_r: float, grow_px: float):
        self.balls, self.radius, self.inner_r, self.grow_px = balls, radius, inner_r, grow_px

    def clone(self) -> "Court":
        return Court([b.clone() for b in self.balls], self.radius, self.inner_r, self.grow_px)

    def grow(self, amount: float) -> None:
        if self.grow_px and self.radius < GROW_MAX_R:
            self.radius = min(GROW_MAX_R, self.radius + amount)
            self.balls[0].wall = self.inner_r - self.radius

    def scale_time(self, s: float) -> None:
        for b in self.balls:
            b.scale_time(s)

    def step(self, dt: float, main_moves: bool = True) -> list:
        """One frame; returns the first ball's wall hits [(t_offset, angle)]."""
        main = self.balls[0]
        hits = main.step(dt) if main_moves else []
        for _ in hits:
            self.grow(self.grow_px)
        for o in self.balls[1:]:
            o.wall = self.inner_r - self.radius
            o.step(dt)
            if main_moves:
                collide_balls(main, o, self.radius, self.radius)
        return hits


def _hits_until(court: Court, frames: int, dt: float) -> list:
    """[(frame, angle)] of the first ball's wall hits in the next `frames` frames."""
    c, out = court.clone(), []
    for i in range(1, frames + 1):
        out += [(i, ang) for _, ang in c.step(dt)]
    return out


def _aim(court: Court, launches: list, due: int, gap: float | None, dt: float) -> tuple:
    """Choose the launch whose bounces reach the gap when the music drops.

    launches: velocities (vx, vy) to try. Every path may also run up to ~18 % faster or
    slower so that a hit lands on the beat. gap None = the rings are free to turn (start).
    Returns (court, warp, hit frame, hit angle)."""
    rated = []
    for v in launches:
        c = court.clone()
        c.balls[0].v = list(v)
        for i, ang in _hits_until(c, int(due * WARP_RANGE[1]) + 1, dt):
            s = i / due
            if WARP_RANGE[0] <= s <= WARP_RANGE[1]:
                turn = 0.0 if gap is None else abs(_signed(ang - gap)) / (MAX_DRIFT * due * dt)
                rated.append((turn + 1.5 * abs(s - 1), s, v))
    best = None
    for _, s, v in sorted(rated, key=lambda r: r[0])[:14]:         # replay the best ones for real
        c = court.clone()
        c.balls[0].v = list(v)
        c.scale_time(s)
        hits = _hits_until(c, due + 8, dt)
        if not hits:
            continue
        i, ang = min(hits, key=lambda h: abs(h[0] - due))
        turn = 0.0 if gap is None else abs(_signed(ang - gap)) / (MAX_DRIFT * due * dt)
        cost = turn + abs(i - due) * 0.25
        if best is None or cost < best[0]:
            best = (cost, c, s, i, ang)
    if best is None:                                               # no usable hit: just carry on
        return court, 1.0, due, None
    return best[1:]


COUNTDOWN = 5                 # the last rings break one by one, each on a beat
COUNTDOWN_MAX_S = 2.7
STEP_FRAMES = 7               # a countdown ring moves in just before its beat


def countdown_beats(beats: np.ndarray, finale: Window, fps: int = 60) -> tuple:
    """Frames on which the counter shows 5, 4, 3, 2, 1 (0 comes at the end of the finale).
    Slow songs count from 3, so the countdown never drags."""
    near = [int(b) for b in beats if finale.start < b < finale.end - STEP_FRAMES]
    length = finale.end - finale.start
    for count in (COUNTDOWN, 3):
        picked = tuple(near[-count:])
        if len(picked) == count and finale.end - picked[0] <= min(COUNTDOWN_MAX_S * fps, length * 0.5):
            return picked
    return ()


def fit_countdown(windows: list[Window], countdown: tuple) -> list[Window]:
    """The finale gets fewer rings when its end is a slow countdown: same pace before it."""
    if not countdown:
        return windows
    last = windows[-1]
    share = (countdown[0] - last.start) / (last.end - last.start)
    return windows[:-1] + [Window(last.start, last.end, max(20, round(last.rings * share) + len(countdown)))]


def _countdown_rings(f: int, beats: tuple, target: int, end: int) -> float:
    """Rings broken at frame f of the countdown: one per beat, sliding in right before it."""
    done = sum(b <= f for b in beats)                  # 1 when the first beat was reached
    following = beats[done] if done < len(beats) else end - 1
    slide = max(0.0, 1 - (following - f) / STEP_FRAMES)
    return target - len(beats) + done - 1 + 0.98 * slide * slide


def simulate(scene: Scene, windows: list[Window], fps: int, play_s: float,
             outro_s: float, countdown: tuple = ()) -> list[FrameState]:
    """The rings only drift slowly; the BALL is what we choose. At every launch many
    directions are tried and the one that bounces into the open gap exactly when the
    next escape window (the music drop) starts is kept."""
    rnd = random.Random(scene.seed)
    offs = scene.offsets
    dt = 1.0 / fps
    wall = scene.inner_r - scene.ball_r
    n_play = int(play_s * fps)
    n_total = n_play + int(outro_s * fps)

    def new_ball() -> Ball:
        return Ball(wall, scene.ball_speed, rnd, scene.gravity, scene.sides, scene.shape_phase)

    balls = [new_ball() for _ in range(scene.balls)]
    for o in balls[1:]:                             # start on the other side of the core
        o.p = [-balls[0].p[0], -balls[0].p[1]]
    court = Court(balls, float(scene.ball_r), scene.inner_r, scene.grow_px)
    other_trails: list[list] = [[] for _ in balls[1:]]
    rot, omega = rnd.uniform(0, TWO_PI), rnd.choice([-1, 1]) * rnd.uniform(0.08, 0.18)
    removed_f = 0.0
    w_idx, escaping = 0, False
    esc_rate, esc_target, done_rings, esc_elapsed = 0.0, 0, 0, 0.0
    esc_ang, warp = 0.0, 1.0
    hit_f, hit_ang = 0, None          # planned breakout: frame and wall angle
    trail: list[tuple] = []
    particles: list[list] = []
    impacts: list[list] = []          # [angle, age] for wall light ripples
    flash, openness, squash, squash_ang, shock_age = 0.0, 1.0, 0.0, 0.0, 9.0   # opens loud
    states: list[FrameState] = []

    def gap_at(k: int, r: float) -> float:
        return r + float(offs[min(k, len(offs) - 1)])

    if windows:                                     # first launch: the rings are turned to fit it
        v0 = court.balls[0]._speed_at()
        turns = [rnd.uniform(0, TWO_PI) for _ in range(LAUNCHES // 2)]
        court, warp, hit_f, hit_ang = _aim(court, [(math.cos(a) * v0, math.sin(a) * v0) for a in turns],
                                           max(1, windows[0].start), None, dt)
        if hit_ang is not None:
            rot = hit_ang - float(offs[0]) - omega * hit_f * dt

    for f in range(n_total):
        t = f * dt
        playing = f < n_play
        win = windows[w_idx] if w_idx < len(windows) else None
        k = int(removed_f)
        ball, radius = court.balls[0], court.radius

        # ---------------- slow ring drift: arrives at the planned hit, never hurries
        if playing and not escaping and hit_ang is not None and w_idx > 0:
            left = max(1, hit_f - f) * dt
            target = max(-MAX_DRIFT, min(MAX_DRIFT, _signed(hit_ang - gap_at(k, rot)) / left))
        elif playing and not escaping:
            target = omega
        else:
            target = math.copysign(0.05, omega)     # the open tunnel almost stands still
        omega += max(-DRIFT_ACCEL * dt, min(DRIFT_ACCEL * dt, target - omega))
        rot += omega * dt

        # ---------------- ball
        if playing and escaping:
            removed_prev = int(removed_f)
            held = countdown if w_idx == len(windows) - 1 else ()
            removed_f = min(esc_target - len(held), removed_f + esc_rate * dt)
            if held and f >= held[0]:
                removed_f = _countdown_rings(f, held, esc_target, win.end)
            if win and f >= win.end - 1:
                removed_f = float(esc_target)        # no float leftovers: exactly done on the beat
            k = int(removed_f)
            # aim at the gap of the last ring of THIS tunnel (the next ring is the closed blocker)
            g = gap_at(min(k, esc_target - 1), rot)
            esc_elapsed += dt
            # the ball rides with the gap and only drifts toward its centre
            # (no snapping: it starts exactly where it hit the wall)
            esc_ang += omega * dt
            off = _signed(g - esc_ang)
            if abs(off) > scene.hw * 0.45:
                esc_ang += off * min(1.0, dt * 5.0)
            out_r = min(ESCAPE_OUT_PX, esc_elapsed * 420.0) + 4.0 * math.sin(t * 5.0) * min(1.0, esc_elapsed * 4)
            # the closed ring at the end of the tunnel sweeps in and pushes the ball back
            blocker_r = scene.inner_r + (esc_target - removed_f) * scene.spacing - radius - 1.0
            wob = max(ball.wall, min(ball.wall + max(0.0, out_r), blocker_r))
            ball.p = ball.wall_point(esc_ang, wob)
            for _ in range(min(4, 2 * (k - removed_prev))):
                _spawn(particles, rnd, esc_ang, math.hypot(*ball.p), 1)
            if k > removed_prev:
                flash = max(flash, 0.55)
            court.step(dt, main_moves=False)
            if removed_f >= esc_target:
                escaping = False
                done_rings = esc_target
                w_idx += 1
                # bounce off the closed ring; the side it leaves to is chosen so that it
                # comes back to the next gap on time
                court.grow(GROW_ON_ESCAPE)
                ball.p = ball.wall_point(esc_ang)
                impacts.append([esc_ang, 0.0])
                squash, squash_ang = 1.0, esc_ang
                flash = 1.0
                if w_idx < len(windows):
                    due = max(1, windows[w_idx].start - f)
                    court, warp, i, hit_ang = _aim(court, ball.bounce_choices(esc_ang, LAUNCHES), due,
                                                   gap_at(int(removed_f), rot), dt)
                    hit_f = f + i
                else:
                    ball.bounce_inward(esc_ang, omega)
        elif playing:
            for _, ang in court.step(dt):
                impacts.append([ang, 0.0])
                squash, squash_ang = 1.0, ang
            if win and f >= hit_f:                   # the ball met the gap on the drop: break out
                court.scale_time(1.0 / warp)         # back to the real clock
                warp = 1.0
                escaping, esc_elapsed, shock_age, flash = True, 0.0, 0.0, 1.0
                esc_ang = math.atan2(ball.p[1], ball.p[0])
                esc_target = done_rings + win.rings
                # last ring on the frame before win.end (a beat)
                held = countdown if w_idx == len(windows) - 1 else ()
                until = held[0] if held else win.end - 1
                esc_rate = (win.rings - len(held)) / max(int(0.6 * fps), until - f) * fps
        else:
            removed_f = float(scene.rings)
            escaping = False
        ball, radius, others = court.balls[0], court.radius, court.balls[1:]

        target_open = 1.0 if (escaping or not playing or w_idx == 0) else 0.0
        openness += (target_open - openness) * (0.55 if target_open > openness else 0.25)
        trail = ([tuple(ball.p)] + trail)[:14] if playing else trail[1:]
        other_trails = [([tuple(o.p)] + tr)[:14] if playing else tr[1:] for o, tr in zip(others, other_trails)]
        particles = _step_particles(particles, dt)
        impacts = [[a, age + dt] for a, age in impacts if age + dt < 0.6][-6:]
        flash *= 0.86
        squash *= 0.8
        shock_age += dt
        vx, vy = ball.v
        states.append(FrameState(
            t=t, s_disp=min(float(scene.rings), removed_f), removed=min(scene.rings, int(removed_f)),
            rot=rot, hw=scene.hw,
            ball=tuple(ball.p) if playing else (math.nan, math.nan), trail=tuple(trail),
            hue=(t * 0.12) % 1.0, particles=tuple((p[0], p[1], p[4] / p[5], p[6]) for p in particles),
            outro=-1.0 if playing else (f - n_play) / max(1, n_total - n_play - 1),
            hit_flash=flash, open=openness,
            squash=squash, squash_ang=squash_ang, impacts=tuple(tuple(i) for i in impacts),
            shock_age=shock_age, ball_dir=math.atan2(vy, vx), ball_r=radius,
            extra=tuple((o.p[0], o.p[1], math.atan2(o.v[1], o.v[0]), tuple(tr)) if playing
                        else (math.nan, math.nan, 0.0, tuple(tr)) for o, tr in zip(others, other_trails)),
        ))
    return states


def _spawn(particles: list, rnd: random.Random, phi: float, radius: float, n: int) -> None:
    for _ in range(n):
        a = phi + math.pi + rnd.uniform(-0.9, 0.9)   # shards fall into the core
        sp = rnd.uniform(30, 200)
        life = rnd.uniform(0.6, 1.5)
        particles.append([math.cos(phi) * radius, math.sin(phi) * radius,
                          math.cos(a) * sp, math.sin(a) * sp, life, life, rnd.uniform(1.0, 2.4)])


def _step_particles(particles: list, dt: float) -> list:
    out = []
    for x, y, vx, vy, life, life0, size in particles:
        life -= dt
        if life > 0:
            out.append([x + vx * dt, y + vy * dt, vx * 0.95, vy * 0.95, life, life0, size])
    return out
