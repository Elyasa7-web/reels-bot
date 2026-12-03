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
TAIL_RINGS = 400  # closed rings beyond the last tunnel (never broken)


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


def ang_diff(a: float, b: float) -> float:
    return abs((a - b + math.pi) % TWO_PI - math.pi)


# --------------------------------------------------------------------------- planning
def plan_windows(energy: np.ndarray, fps: int, play_s: float, rnd: random.Random,
                 rate_range: tuple[float, float]) -> list[Window]:
    """Pick escape windows on the music's strong moments + a long finale."""
    n = int(play_s * fps)
    k = max(1, fps // 3)
    e = np.convolve(np.pad(energy[:n], (0, max(0, n - len(energy)))), np.ones(k) / k, "same")
    onset = np.clip(np.diff(e, prepend=e[0]), 0, None)
    e_norm = (e - e.min()) / max(1e-6, float(np.ptp(e)))

    finale_len = rnd.uniform(6.5, 10.0) if play_s > 25 else play_s * 0.35
    finale_start = int((play_s - finale_len) * fps)
    windows: list[Window] = []
    t = int(rnd.uniform(3.0, 5.5) * fps)
    while True:
        # snap the start to the strongest onset in the next ~1.2 s (drop / beat)
        look = slice(t, min(t + int(1.2 * fps), finale_start - 2 * fps))
        if look.stop - look.start < fps // 2:
            break
        start = look.start + int(np.argmax(onset[look]))
        loud = float(e_norm[start: start + fps].mean())
        length = int(fps * rnd.uniform(1.1, 2.2) * (0.8 + 0.9 * loud))
        end = min(start + length, finale_start - int(1.5 * fps))
        if end - start < fps * 0.8:
            break
        rate = rnd.uniform(*rate_range)
        windows.append(Window(start, end, max(20, round(rate * (end - start) / fps))))
        t = end + int(fps * rnd.uniform(2.2, 4.5) * (1.2 - 0.5 * loud))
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
def simulate(scene: Scene, windows: list[Window], fps: int, play_s: float,
             outro_s: float) -> list[FrameState]:
    rnd = random.Random(scene.seed)
    offs = scene.offsets
    dt = 1.0 / fps
    wall = scene.inner_r - scene.ball_r
    v = scene.ball_speed
    n_play = int(play_s * fps)
    n_total = n_play + int(outro_s * fps)
    spin_phase, spin_amp = rnd.uniform(0, TWO_PI), rnd.uniform(0.25, 0.6)
    rot0 = rnd.uniform(0, TWO_PI)
    lookahead = int(2.2 * wall / v * fps) + 1

    def rot_at(tt: float) -> float:
        # smooth back-and-forth rotation of the whole ring field
        return rot0 + spin_amp / 0.3 * (math.sin(0.3 * tt + spin_phase) - math.sin(spin_phase)) + 0.15 * tt

    def gap(k: int, tt: float) -> float:
        return rot_at(tt) + float(offs[min(k, len(offs) - 1)])

    ang = rnd.uniform(0, TWO_PI)
    pos = [0.0, 0.0]
    vel = [math.cos(ang) * v, math.sin(ang) * v]
    removed_f = 0.0
    w_idx, escaping, aimed = 0, False, False
    esc_rate, esc_target, done_rings = 0.0, 0, 0
    esc_elapsed = 0.0
    trail: list[tuple] = []
    particles: list[list] = []
    flash, openness = 0.0, 0.0
    states: list[FrameState] = []

    def start_escape(f: int, win: Window) -> None:
        nonlocal escaping, esc_target, esc_rate, flash, esc_elapsed
        escaping = True
        esc_elapsed = 0.0
        esc_target = done_rings + win.rings
        esc_rate = win.rings / max(int(0.6 * fps), win.end - f - 1) * fps
        flash = 1.0

    for f in range(n_total):
        t = f * dt
        playing = f < n_play
        win = windows[w_idx] if w_idx < len(windows) else None
        if playing and not escaping and win and f >= win.start + int(1.5 * fps):
            # safety net: never miss a window (rare) – snap into the tunnel mouth
            g = gap(int(removed_f), t)
            pos = [math.cos(g) * wall, math.sin(g) * wall]
            start_escape(f, win)
        if playing and escaping:
            removed_prev = int(removed_f)
            removed_f = min(esc_target, removed_f + esc_rate * dt)
            k = int(removed_f)
            g = gap(k, t)
            # ball flies out into the tunnel (like the reference), easing out at the start
            # and back to the wall just before the tunnel ends, so it never teleports
            esc_elapsed += dt
            left = (esc_target - removed_f) / max(esc_rate, 1e-6)
            out_r = min(62.0, esc_elapsed * 520.0, left * 520.0) + 8.0 * math.sin(t * 5.0) * min(1.0, esc_elapsed * 4)
            wob = wall + max(0.0, out_r)
            pos = [math.cos(g) * wob, math.sin(g) * wob]
            for _ in range(min(4, 2 * (k - removed_prev))):
                _spawn(particles, rnd, g, math.hypot(*pos), 1)
            if k > removed_prev:
                flash = max(flash, 0.55)
            if removed_f >= esc_target:          # tunnel ends → bounce back inside
                escaping, aimed = False, False
                done_rings = esc_target
                w_idx += 1
                vel = _choose_bounce(pos, wall, v, t, rnd, gap, k, scene.hw, None)
                flash = 1.0
        elif playing:
            pos, vel, hit_t = _fly(pos, vel, wall, dt)
            if hit_t is not None:
                tt = t + hit_t
                k = int(removed_f)
                if win and aimed and ang_diff(math.atan2(pos[1], pos[0]), gap(k, tt)) < scene.hw:
                    start_escape(f, win)           # arrived in the tunnel mouth
                else:
                    aim_for = win if (win and win.start - f <= lookahead) else None
                    aimed = aim_for is not None
                    vel = _choose_bounce(pos, wall, v, tt, rnd, gap, k, scene.hw, aim_for)
        else:
            removed_f = float(scene.rings)
            escaping = False

        target_open = 1.0 if (escaping or not playing) else 0.0
        openness += (target_open - openness) * (0.55 if target_open > openness else 0.25)
        trail = ([tuple(pos)] + trail)[:12] if playing else trail[1:]
        particles = _step_particles(particles, dt)
        flash *= 0.86
        states.append(FrameState(
            t=t, s_disp=min(float(scene.rings), removed_f), removed=min(scene.rings, int(removed_f)),
            rot=rot_at(t), hw=scene.hw,
            ball=tuple(pos) if playing else (math.nan, math.nan), trail=tuple(trail),
            hue=(t * 0.12) % 1.0, particles=tuple((p[0], p[1], p[4] / p[5], p[6]) for p in particles),
            outro=-1.0 if playing else (f - n_play) / max(1, n_total - n_play - 1),
            hit_flash=flash, open=openness,
        ))
    return states


def _fly(pos: list, vel: list, wall: float, dt: float) -> tuple[list, list, float | None]:
    """Move one frame; stop exactly at the wall if it is reached (returns time of hit)."""
    px, py, vx, vy = pos[0], pos[1], vel[0], vel[1]
    a = vx * vx + vy * vy
    b = 2 * (px * vx + py * vy)
    c = px * px + py * py - wall * wall
    disc = b * b - 4 * a * c
    if disc >= 0:
        th = (-b + math.sqrt(disc)) / (2 * a)
        if 0 <= th <= dt:
            return [px + vx * th, py + vy * th], vel, th
    return [px + vx * dt, py + vy * dt], vel, None


def _choose_bounce(pos: list, wall: float, v: float, t: float, rnd: random.Random,
                   gap, k: int, hw: float, aim: Window | None) -> list:
    """New inward velocity from a wall point. With `aim`, head for the tunnel mouth
    (the gap keeps rotating while the ball flies, so iterate). Otherwise pick a
    natural-looking bounce whose next wall hit avoids the open gap."""
    px, py = pos
    p_ang = math.atan2(py, px)
    if aim is not None:
        phi = gap(k, t + 0.2)
        for _ in range(5):
            qx, qy = math.cos(phi) * wall, math.sin(phi) * wall
            phi = gap(k, t + math.hypot(qx - px, qy - py) / v)
        if ang_diff(phi, p_ang) > 0.5:
            qx, qy = math.cos(phi) * wall, math.sin(phi) * wall
            L = math.hypot(qx - px, qy - py)
            return [(qx - px) / L * v, (qy - py) / L * v]
    best, best_score = None, -9.0
    for _ in range(16):
        a = p_ang + math.pi + rnd.uniform(-1.15, 1.15)
        dx, dy = math.cos(a), math.sin(a)
        L = -2 * (px * dx + py * dy)
        if L < wall * 0.6:
            continue
        hx, hy = px + dx * L, py + dy * L
        score = ang_diff(math.atan2(hy, hx), gap(k, t + L / v)) - hw
        if score > 0.35:
            return [dx * v, dy * v]
        if score > best_score:
            best, best_score = (dx, dy), score
    dx, dy = best if best else (-px / wall, -py / wall)
    return [dx * v, dy * v]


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
