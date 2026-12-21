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
TRAPPED_PAUSE_S = (1.2, 2.6)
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


def plan_windows(energy: np.ndarray, fps: int, play_s: float, rnd: random.Random,
                 rate_range: tuple[float, float], beats: np.ndarray | None = None) -> list[Window]:
    """Pick escape windows on the music's strong moments + a long finale.
    With `beats` (frame numbers) every breakout starts AND ends on a beat, and the
    finale starts on the strongest beat around its planned start (the drop)."""
    n = int(play_s * fps)
    k = max(1, fps // 3)
    e = np.convolve(np.pad(energy[:n], (0, max(0, n - len(energy)))), np.ones(k) / k, "same")
    onset = np.clip(np.diff(e, prepend=e[0]), 0, None)
    e_norm = (e - e.min()) / max(1e-6, float(np.ptp(e)))
    grid = np.asarray(beats if beats is not None else [], int)
    grid = grid[(grid > 0) & (grid < n)] if len(grid) >= 4 else np.zeros(0, int)
    # loudness rise in the 0.1 s AFTER each frame: a beat counts even if the level climbs just after it
    cs = np.concatenate([[0.0], np.cumsum(onset)])
    idx = np.arange(len(onset))
    punch = cs[np.minimum(idx + max(1, fps // 10), len(onset))] - cs[idx]

    finale_len = rnd.uniform(6.5, 10.0) if play_s > 25 else play_s * 0.35
    finale_start = int((play_s - finale_len) * fps)
    if len(grid):
        finale_start = _beat_in(grid, finale_start - int(1.5 * fps), finale_start + int(1.0 * fps),
                                punch) or finale_start
    windows: list[Window] = []
    t = int(rnd.uniform(0.3, 0.7) * fps)          # action in the very first second
    while True:
        # snap the start to the strongest onset in the next ~1.2 s (drop / beat)
        look = slice(t, min(t + int(1.2 * fps), finale_start - 2 * fps))
        if look.stop - look.start < fps // 2:
            break
        start = look.start + int(np.argmax(onset[look]))
        if len(grid):
            start = _beat_in(grid, look.start, look.stop, punch) or start
        loud = float(e_norm[start: start + fps].mean())
        length = int(fps * rnd.uniform(1.1, 2.2) * (0.8 + 0.9 * loud))
        end = min(start + length, finale_start - int(1.5 * fps))
        if len(grid):                              # the ball bounces back on a beat too
            ok = grid[(grid >= start + int(0.8 * fps)) & (grid <= finale_start - int(1.5 * fps))]
            if len(ok):
                end = int(ok[np.argmin(np.abs(ok - (start + length)))])
        if end - start < fps * 0.8:
            break
        rate = rnd.uniform(*rate_range)
        windows.append(Window(start, end, max(20, round(rate * (end - start) / fps))))
        # short trapped pauses keep the video flowing (was up to ~5 s of waiting)
        t = end + int(fps * rnd.uniform(*TRAPPED_PAUSE_S) * (1.15 - 0.45 * loud))
    rate = rnd.uniform(rate_range[1] * 0.9, rate_range[1] * 1.25)
    windows.append(Window(finale_start, n, max(40, round(rate * (n - finale_start) / fps))))
    return windows


def build_offsets(windows: list[Window], rnd: random.Random) -> np.ndarray:
    """One aligned 'staircase' tunnel per window; tunnels point in different directions."""
    sizes = [w.rings for w in windows] + [TAIL_RINGS]
    offs = np.zeros(sum(sizes), np.float32)
    base, k = rnd.uniform(0, TWO_PI), 0
    for size in sizes:
        drift = rnd.uniform(-0.006, 0.006)
        walk = 0.0
        for i in range(size):
            walk += rnd.gauss(0, 0.006)
            offs[k] = base + drift * i + walk + rnd.uniform(-0.035, 0.035)
            k += 1
        base = float(offs[k - 1]) + rnd.choice([-1, 1]) * rnd.uniform(1.4, 2.8)
    return offs


# --------------------------------------------------------------------------- simulation
GRAVITY = 1500.0          # px/s², screen-down (classic mode)
SUBSTEPS = 8
MAX_SPIN = 6.5            # rad/s, ring field rotation limit
SPIN_ACCEL = 22.0         # rad/s², how fast the rotation can change
ESCAPE_OUT_PX = 24.0      # the escaping ball rides right on the border circle
SAFE_MARGIN = 0.6        # rad kept between the open gap and the next wall hit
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


def simulate(scene: Scene, windows: list[Window], fps: int, play_s: float,
             outro_s: float) -> list[FrameState]:
    """Physics drives the ball; the ring field's rotation is what we steer: it keeps
    the open gap away from where the ball will hit next, and turns the gap to meet
    the ball exactly when an escape window (music drop) starts."""
    rnd = random.Random(scene.seed)
    offs = scene.offsets
    dt = 1.0 / fps
    wall = scene.inner_r - scene.ball_r
    n_play = int(play_s * fps)
    n_total = n_play + int(outro_s * fps)
    ball = Ball(wall, scene.ball_speed, rnd, scene.gravity, scene.sides, scene.shape_phase)
    radius = float(scene.ball_r)
    others = [Ball(wall, scene.ball_speed, rnd, scene.gravity, scene.sides, scene.shape_phase)
              for _ in range(scene.balls - 1)]
    for o in others:                                # start on the other side of the core
        o.p = [-ball.p[0], -ball.p[1]]
    other_trails: list[list] = [[] for _ in others]
    rot, omega = rnd.uniform(0, TWO_PI), 0.0
    cruise_phase = rnd.uniform(0, TWO_PI)
    hits_ahead = ball.predict_hits(2.5, dt)
    others_ahead: list = []
    removed_f = 0.0
    w_idx, escaping = 0, False
    esc_rate, esc_target, done_rings, esc_elapsed = 0.0, 0, 0, 0.0
    esc_ang = 0.0
    warp, warp_aim = 1.0, None        # beat lock: current time scale and the aimed time (s)
    trail: list[tuple] = []
    particles: list[list] = []
    impacts: list[list] = []          # [angle, age] for wall light ripples
    flash, openness, squash, squash_ang, shock_age = 0.0, 0.0, 0.0, 0.0, 9.0
    states: list[FrameState] = []

    def gap_at(k: int, r: float) -> float:
        return r + float(offs[min(k, len(offs) - 1)])

    def grow(amount: float) -> None:
        nonlocal radius
        if scene.grow_px and radius < GROW_MAX_R:
            radius = min(GROW_MAX_R, radius + amount)
            ball.wall = scene.inner_r - radius

    def start_escape(f: int, win: Window) -> None:
        nonlocal escaping, esc_target, esc_rate, flash, esc_elapsed, shock_age
        nonlocal esc_ang, warp, warp_aim
        if warp != 1.0:                              # back to the real clock
            ball.scale_time(1.0 / warp)
            warp, warp_aim = 1.0, None
        escaping, esc_elapsed, shock_age, flash = True, 0.0, 0.0, 1.0
        esc_ang = math.atan2(ball.p[1], ball.p[0])
        esc_target = done_rings + win.rings
        esc_rate = win.rings / max(int(0.6 * fps), win.end - f - 1) * fps   # last ring on the frame before win.end (a beat)

    for f in range(n_total):
        t = f * dt
        playing = f < n_play
        win = windows[w_idx] if w_idx < len(windows) else None
        k = int(removed_f)

        # ---------------- steer the ring rotation
        if playing and not escaping:
            target = 0.6 * math.sin(0.3 * t + cruise_phase) + 0.25          # lazy cruise
            aim_i = None
            if win and warp_aim is not None and hits_ahead:
                aim_i = min(range(len(hits_ahead)), key=lambda i: abs(t + hits_ahead[i][0] - warp_aim))
            elif win:
                aim_i = next((i for i, (ht, _) in enumerate(hits_ahead)
                              if t + ht >= win.start * dt - 0.2), None)
                if aim_i is not None and t + hits_ahead[aim_i][0] > win.start * dt + 1.5:
                    aim_i = None
                due = win.start * dt - t
                if hits_ahead and WARP_LEAD_S[0] < due <= WARP_LEAD_S[1]:
                    best = min(range(len(hits_ahead)), key=lambda i: abs(hits_ahead[i][0] - due))
                    s = hits_ahead[best][0] / due
                    if WARP_RANGE[0] <= s <= WARP_RANGE[1]:
                        ball.scale_time(s)
                        warp, warp_aim = warp * s, win.start * dt
                        hits_ahead = [(ht / s, ha) for ht, ha in hits_ahead]
                        aim_i = best
            # the hits we must NOT let into the gap: every hit before the aimed one (max 2)
            guard = hits_ahead[: aim_i if aim_i is not None else 2][:2] + others_ahead
            if aim_i is not None:
                ht, ha = hits_ahead[aim_i]
                target = _signed(ha - gap_at(k, rot)) / max(ht, dt)
            for ht, ha in guard:
                predicted = gap_at(k, rot + target * ht)
                if ang_diff(predicted, ha) < scene.hw + SAFE_MARGIN:
                    side = 1 if _signed(predicted - ha) >= 0 else -1
                    want = ha + side * (scene.hw + SAFE_MARGIN + 0.35)
                    target = _signed(want - gap_at(k, rot)) / max(ht, dt)
                    break
            target = max(-MAX_SPIN, min(MAX_SPIN, target))
            omega += max(-SPIN_ACCEL * dt, min(SPIN_ACCEL * dt, target - omega))
        else:
            omega += (0.2 - omega) * 0.1
        rot += omega * dt

        # ---------------- ball
        if playing and not escaping and win and f >= win.start + int(2.0 * fps):
            # safety net (rare): turn the gap straight onto the ball
            rot = math.atan2(ball.p[1], ball.p[0]) - float(offs[min(k, len(offs) - 1)])
            start_escape(f, win)
        if playing and escaping:
            removed_prev = int(removed_f)
            removed_f = min(esc_target, removed_f + esc_rate * dt)
            if win and f >= win.end - 1:
                removed_f = float(esc_target)        # no float leftovers: exactly done on the beat
            k = int(removed_f)
            # aim at the gap of the last ring of THIS tunnel (the next ring is the closed blocker)
            g = gap_at(min(k, esc_target - 1), rot)
            esc_elapsed += dt
            # the ball rides with the rotating gap and only drifts toward its centre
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
            g = esc_ang
            for _ in range(min(4, 2 * (k - removed_prev))):
                _spawn(particles, rnd, g, math.hypot(*ball.p), 1)
            if k > removed_prev:
                flash = max(flash, 0.55)
            if removed_f >= esc_target:
                escaping = False
                done_rings = esc_target
                w_idx += 1
                # real bounce off the closed ring: radial speed flips, the ring's spin
                # carries a little tangential speed — no random direction change
                grow(GROW_ON_ESCAPE)
                ball.bounce_inward(esc_ang, omega)
                impacts.append([esc_ang, 0.0])
                squash, squash_ang = 1.0, esc_ang
                hits_ahead = ball.predict_hits(2.5, dt)
                flash = 1.0
        elif playing:
            hits = ball.step(dt)
            hits_ahead = [(ht - dt, ha) for ht, ha in hits_ahead if ht - dt > 0]
            for off_t, ang in hits:
                impacts.append([ang, 0.0])
                squash, squash_ang = 1.0, ang
                grow(scene.grow_px)
                if win and t >= win.start * dt - 0.4 and ang_diff(ang, gap_at(k, rot)) < scene.hw:
                    start_escape(f, win)                 # the gap met the ball → break out
                    break
            if hits and not escaping:
                hits_ahead = ball.predict_hits(2.5, dt)
        else:
            removed_f = float(scene.rings)
            escaping = False
        if playing and others:
            others_ahead = []
            for o in others:
                o.wall = scene.inner_r - radius
                o.step(dt)
                if not escaping and collide_balls(ball, o, radius, radius):
                    hits_ahead = ball.predict_hits(2.5, dt)
                others_ahead += o.predict_hits(0.6, dt)[:2]

        target_open = 1.0 if (escaping or not playing) else 0.0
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
