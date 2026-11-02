#!/usr/bin/env python3
"""Generate ORIGINAL endless-runner "gameplay" footage for video backgrounds
(the satisfying-motion look of runner games, drawn from scratch — no game
footage, no copyright issues). Output goes to social/gameplay/, where the
video studio picks it up automatically for the split-screen layout.

    .venv/bin/python scripts/make_procedural_gameplay.py            # 90 s, random theme
    .venv/bin/python scripts/make_procedural_gameplay.py --seconds 120 --theme sunset --seed 7

Themes: day, sunset, night, neon. Make several for variety.
"""
from __future__ import annotations

import argparse
import math
import random
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from shared.video_studio import GAMEPLAY, _ffmpeg  # noqa: E402

W, H = 1080, 960
HORIZON = 300
F = 620.0
CAM_H = 1.7
LANES = [-1.25, 0.0, 1.25]
PLAYER_Z = 2.6
FPS = 30

THEMES = {
    "day":    {"sky": [(110, 190, 255), (200, 235, 255)], "road": [(70, 72, 80), (82, 84, 92)], "rail": (200, 200, 210),
               "side": [(96, 170, 70), (84, 156, 62)], "bld": [(235, 120, 80), (90, 150, 230), (250, 200, 70), (150, 110, 220), (80, 200, 170)],
               "obs": [(230, 60, 60), (255, 150, 30), (60, 120, 230)], "player": (255, 230, 60), "coin": (255, 215, 0)},
    "sunset": {"sky": [(255, 120, 90), (255, 200, 130)], "road": [(60, 50, 70), (72, 60, 82)], "rail": (240, 200, 180),
               "side": [(140, 90, 120), (125, 80, 108)], "bld": [(90, 60, 130), (200, 80, 120), (60, 90, 160), (230, 140, 60)],
               "obs": [(250, 80, 120), (255, 200, 60), (90, 220, 220)], "player": (120, 255, 200), "coin": (255, 230, 90)},
    "night":  {"sky": [(10, 14, 40), (40, 40, 90)], "road": [(30, 32, 44), (38, 40, 54)], "rail": (120, 130, 170),
               "side": [(24, 40, 54), (20, 34, 46)], "bld": [(40, 50, 90), (60, 40, 90), (30, 70, 90)],
               "obs": [(255, 70, 90), (255, 190, 50), (80, 200, 255)], "player": (255, 255, 120), "coin": (255, 220, 60)},
    "neon":   {"sky": [(20, 0, 40), (80, 0, 90)], "road": [(15, 10, 30), (25, 15, 45)], "rail": (0, 255, 230),
               "side": [(30, 0, 50), (40, 0, 65)], "bld": [(255, 0, 170), (0, 220, 255), (140, 60, 255), (255, 120, 0)],
               "obs": [(255, 40, 120), (0, 255, 160), (255, 230, 0)], "player": (0, 255, 255), "coin": (255, 240, 0)},
}


def proj(x, y, z):
    return W / 2 + x * F / z, HORIZON + (CAM_H - y) * F / z


def shade(c, k):
    return tuple(max(0, min(255, int(v * k))) for v in c)


def box(d, x, w, h, z1, z2, color, cam_x):
    """Axis-aligned box from z1 (near) to z2 (far), centered at lane x."""
    x0, x1 = x - w / 2 - cam_x, x + w / 2 - cam_x
    if z1 < 0.6:
        return
    fl = [proj(x0, 0, z1), proj(x1, 0, z1), proj(x1, h, z1), proj(x0, h, z1)]
    top = [proj(x0, h, z1), proj(x1, h, z1), proj(x1, h, z2), proj(x0, h, z2)]
    # visible side face (the one facing the camera's center line)
    if x1 < 0:
        side = [proj(x1, 0, z1), proj(x1, 0, z2), proj(x1, h, z2), proj(x1, h, z1)]
    elif x0 > 0:
        side = [proj(x0, 0, z1), proj(x0, 0, z2), proj(x0, h, z2), proj(x0, h, z1)]
    else:
        side = None
    if side:
        d.polygon(side, fill=shade(color, 0.7))
    d.polygon(top, fill=shade(color, 1.18))
    d.polygon(fl, fill=color)
    return fl


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=90)
    ap.add_argument("--theme", choices=list(THEMES), default=None)
    ap.add_argument("--seed", type=int, default=None)
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    theme_name = a.theme or rnd.choice(list(THEMES))
    T = THEMES[theme_name]
    GAMEPLAY.mkdir(parents=True, exist_ok=True)
    out = GAMEPLAY / f"runner_{theme_name}_{a.seed if a.seed is not None else rnd.randint(100, 999)}.mp4"

    speed = 13.0
    # world objects: rows of obstacles every few units, always leaving a free lane
    obstacles, coins, buildings = [], [], []
    z = 18.0
    while z < 4000:
        free = rnd.randrange(3)
        for li in range(3):
            if li != free and rnd.random() < 0.6:
                kind = rnd.choice(["block", "block", "barrier"])
                obstacles.append({"lane": li, "z": z, "len": 1.2 if kind == "barrier" else rnd.choice([1.4, 2.5, 4.0]),
                                  "h": 0.55 if kind == "barrier" else rnd.choice([1.3, 1.8]), "kind": kind,
                                  "color": rnd.choice(T["obs"])})
        for k in range(rnd.randint(3, 6)):
            coins.append({"lane": free, "z": z - 6 + k * 1.3})
        z += rnd.uniform(9, 15)
    bz = 4.0
    while bz < 4000:
        for side in (-1, 1):
            buildings.append({"x": side * rnd.uniform(4.2, 5.2), "w": rnd.uniform(2.0, 3.2), "h": rnd.uniform(3, 9),
                              "z": bz + rnd.uniform(-1, 1), "len": rnd.uniform(3, 6), "color": rnd.choice(T["bld"])})
        bz += rnd.uniform(5, 8)

    ff = subprocess.Popen([_ffmpeg(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                           "-crf", "20", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    sky = Image.new("RGB", (W, HORIZON))
    sd = ImageDraw.Draw(sky)
    for y in range(HORIZON):
        t = y / HORIZON
        sd.line([(0, y), (W, y)], fill=tuple(int(a0 + (a1 - a0) * t) for a0, a1 in zip(*T["sky"])))
    lane_i, px, jump_t, score_coins = 1, 0.0, -1.0, set()
    dist = 0.0
    for f in range(a.seconds * FPS):
        t = f / FPS
        dist += speed / FPS
        speed = min(19.0, 13.0 + t * 0.05)
        # AI: dodge the nearest obstacle in our lane
        ahead = [o for o in obstacles if 0 < o["z"] - dist - PLAYER_Z < 7]
        blocked = {o["lane"] for o in ahead if o["z"] - dist - PLAYER_Z < 5.5}
        if lane_i in blocked:
            low = [o for o in ahead if o["lane"] == lane_i and o["kind"] == "barrier" and o["z"] - dist - PLAYER_Z < 3]
            opts = [l for l in range(3) if l not in blocked]
            if low and jump_t < 0 and not opts:
                jump_t = 0.0
            elif opts:
                lane_i = min(opts, key=lambda l: abs(l - lane_i))
        px += (LANES[lane_i] - px) * 0.22
        jy = 0.0
        if jump_t >= 0:
            jump_t += 1 / FPS
            jy = 1.4 * math.sin(math.pi * jump_t / 0.6)
            if jump_t > 0.6:
                jump_t = -1.0
        cam_x = px * 0.55

        img = Image.new("RGB", (W, H), T["side"][0])
        img.paste(sky, (0, 0))
        d = ImageDraw.Draw(img)
        # ground stripes (far to near)
        seg = 2.0
        zz = 70.0
        phase = dist % (2 * seg)
        k0 = int((70 + phase) / seg)
        for k in range(k0, 0, -1):
            z_far = k * seg - phase
            z_near = max(0.7, z_far - seg)
            if z_far <= 0.7:
                continue
            ci = k % 2
            for (x0, x1, col) in ((-30, -2.1, T["side"][ci]), (2.1, 30, T["side"][ci]), (-2.1, 2.1, T["road"][ci])):
                p = [proj(x0 - cam_x, 0, z_near), proj(x1 - cam_x, 0, z_near), proj(x1 - cam_x, 0, z_far), proj(x0 - cam_x, 0, z_far)]
                d.polygon(p, fill=col)
        for rx in (-1.9, -0.62, 0.62, 1.9):  # rails / lane lines
            d.line([proj(rx - cam_x, 0, 0.8), proj(rx - cam_x, 0, 70)], fill=T["rail"], width=4)
        # scene objects, far to near
        items = []
        for b in buildings:
            rz = b["z"] - dist
            if 0.8 < rz < 70:
                items.append((rz, "b", b))
        for o in obstacles:
            rz = o["z"] - dist
            if 0.8 < rz < 70:
                items.append((rz, "o", o))
        for c in coins:
            rz = c["z"] - dist
            if 0.8 < rz < 45 and id(c) not in score_coins:
                items.append((rz, "c", c))
        items.append((PLAYER_Z, "p", None))
        for rz, kind, o in sorted(items, key=lambda it: -it[0]):
            if kind == "b":
                fl = box(d, o["x"], o["w"], o["h"], rz, rz + o["len"], o["color"], cam_x)
                if fl and rz < 40:  # windows
                    (ax, ay), (bx, _), _, (_, dy) = fl[0], fl[1], fl[2], fl[3]
                    for wy in range(1, 5):
                        for wx in range(1, 4):
                            cx, cy = ax + (bx - ax) * wx / 4, ay + (dy - ay) * wy / 5
                            r = max(1, (bx - ax) / 14)
                            d.rectangle([cx - r, cy - r, cx + r, cy + r], fill=shade(o["color"], 1.5))
            elif kind == "o":
                box(d, LANES[o["lane"]], 1.0, o["h"], rz, rz + o["len"], o["color"], cam_x)
            elif kind == "c":
                if abs(rz - PLAYER_Z) < 0.4 and o["lane"] == lane_i:
                    score_coins.add(id(o)); continue
                sx, sy = proj(LANES[o["lane"]] - cam_x, 0.6 + 0.1 * math.sin(t * 6 + rz), rz)
                r = 0.28 * F / rz
                rw = r * abs(math.cos(t * 4 + rz))
                d.ellipse([sx - rw, sy - r, sx + rw, sy + r], fill=T["coin"], outline=shade(T["coin"], 0.7), width=max(1, int(r / 6)))
            else:
                # shadow + player cube
                sx, sy = proj(px - cam_x, 0, PLAYER_Z)
                sr = 0.45 * F / PLAYER_Z
                d.ellipse([sx - sr, sy - sr * 0.25, sx + sr, sy + sr * 0.25], fill=(0, 0, 0))
                box(d, px, 0.8, 0.8, PLAYER_Z, PLAYER_Z + 0.8, T["player"], cam_x) if jy == 0 else None
                if jy:
                    x0, x1 = px - 0.4 - cam_x, px + 0.4 - cam_x
                    fl = [proj(x0, jy, PLAYER_Z), proj(x1, jy, PLAYER_Z), proj(x1, jy + 0.8, PLAYER_Z), proj(x0, jy + 0.8, PLAYER_Z)]
                    tp = [proj(x0, jy + 0.8, PLAYER_Z), proj(x1, jy + 0.8, PLAYER_Z), proj(x1, jy + 0.8, PLAYER_Z + 0.8), proj(x0, jy + 0.8, PLAYER_Z + 0.8)]
                    d.polygon(tp, fill=shade(T["player"], 1.15)); d.polygon(fl, fill=T["player"])
        # score HUD
        d.rounded_rectangle([W - 300, 24, W - 24, 92], radius=18, fill=(0, 0, 0))
        d.text((W - 280, 40), f"{len(score_coins):05d}", fill=T["coin"], font_size=44) if hasattr(d, "text") else None
        ff.stdin.write(img.tobytes())
    ff.stdin.close()
    ff.wait()
    print(f"Saved social/gameplay/{out.name} ({a.seconds}s, {theme_name})")


if __name__ == "__main__":
    main()
