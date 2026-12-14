import argparse
import re
from math import cos, pi, sin
from pathlib import Path

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFont


def rgb(c):
    return (
        np.array(ImageColor.getrgb("#" + c if isinstance(c, str) else "#000000"), float)
        if isinstance(c, str)
        else np.array(c, dtype=float)
    )


def mix(a, b, f):
    return tuple(np.clip(rgb(a) * (1 - f) + rgb(b) * f, 0, 255).astype(int))


def col(a):
    return tuple(np.clip(a, 0, 255).astype(int))


def colors(s):
    a, b, c, g, e = map(rgb, s["colors"])
    return [
        mix("10172a", a, 0.12),
        mix("222331", b, 0.08),
        col(a),
        col(b),
        col(c),
        col(g),
        mix("fff6de", b, 0.095),
        mix(a, "071127", 0.53),
        (166, 184, 203),
        (12, 15, 26),
        col(e),
        col(a),
        col(b),
        mix(a, "060f23", 0.57),
        col(b),
        mix(g, "ffffff", 0.52),
    ]


def make(s, folder, fontfile=None):
    def font(n, bold=True):
        return ImageFont.truetype(str(fontfile), n) if fontfile else ImageFont.load_default(size=n)

    key = s["id"]
    t = s["t"]
    i = s["i"]
    pal = colors(s)
    S = 256
    rnd = np.random.default_rng(18822 + i * 71 + t)
    yy, xx = np.mgrid[0:S, 0:S] / S
    output = [Image.new("RGBA", (1024, 1024), (0, 0, 0, 255)) for _ in range(4)]
    for j, c in enumerate(pal):
        v = rnd.standard_normal((S, S))
        rough = [87, 163, 87, 91, 64, 58, 83, 110, 78, 127, 90, 100, 88, 82, 80, 61][j]
        metal = [161, 8, 64, 59, 227, 4, 19, 106, 218, 60, 67, 83, 57, 109, 60, 9][j]
        if j in [2, 3, 11, 12, 14]:
            rough -= t * 9
            metal += t * 10
        if j == 1:
            light = (
                1 + 0.08 * np.sin((xx + yy) * 60 * pi) + 0.09 * np.sin((xx - yy) * 60 * pi) + 0.022 * v
            )
        elif j in (0, 4, 8):
            light = (
                1
                - 0.24 * yy
                + 0.038 * np.cos((yy + xx * 0.21) * 8)
                + 0.08 * np.exp(-((xx + yy * 0.33 - 0.6) ** 2) * 120)
                + 0.022 * rnd.normal(size=(S, 1))
                + 0.002 * v
            )
        else:
            light = 0.87 + 0.2 * (1 - yy) + 0.06 * np.sin(xx * 6 + yy * 3) + 0.002 * v
        if j in [5, 15]:
            light = 1.1 - 0.3 * yy + 0.1 * np.sin(yy * 7)
        a = Image.new("RGB", (S, S), tuple(c))
        d = ImageDraw.Draw(a)
        accent = pal[4]
        ink = pal[0]
        white = pal[6]
        shine = pal[5]
        if j == 11:
            # Repeating lacquer motifs for each house
            if i in [1, 8]:
                for r in range(-1, 8):
                    for x in range(-96, 340, 64):
                        X = x + (r % 2) * 32
                        Y = 26 + r * 37
                        for radius in (32, 25, 18, 11):
                            d.arc(
                                (X - radius, Y - radius, X + radius, Y + radius),
                                180,
                                360,
                                mix(c, accent, 0.51 if radius == 32 else 0.28),
                                3,
                            )
            elif i == 2:
                for _ in range(84):
                    x, y = rnd.uniform(0, 256, 2)
                    ang = rnd.uniform(0, 6.28)
                    d.line(
                        (x, y, x + 16 * cos(ang), y + 16 * sin(ang)),
                        pal[int(rnd.choice([3, 5, 6, 10]))],
                        6,
                    )
            elif i == 3:
                for y in range(-56, 300, 62):
                    for x in range(-80, 280, 72):
                        d.line(
                            [
                                (x, y),
                                (x + 25, y - 21),
                                (x + 19, y + 7),
                                (x + 55, y - 22),
                                (x + 39, y + 15),
                                (x + 71, y),
                            ],
                            mix(c, accent, 0.55),
                            7,
                        )
            elif i == 4:
                for x in range(-180, 460, 90):
                    for y in range(-50, 350, 104):
                        cx = x + (y // 104 % 2) * 45
                        for n in range(6):
                            A = pi * n / 3
                            d.line(
                                [
                                    (cx, y),
                                    (cx + 52 * sin(A), y + 52 * cos(A)),
                                    (cx + 51 * sin(A + pi / 3), y + 51 * cos(A + pi / 3)),
                                ],
                                mix(c, accent, 0.45),
                                3,
                            )
            elif i == 5:
                for x in range(-85, 300, 70):
                    d.line((x, 0, x + 95, 256), mix(c, ink, 0.3), 5)
                    for y in range(0, 256, 31):
                        X = x + 0.37 * y
                        d.polygon(
                            [(X, y), (X + 21, y - 27), (X + 27, y - 28), (X + 25, y - 14)],
                            mix(c, white, 0.31),
                        )
                        d.polygon([(X, y), (X - 27, y - 24), (X - 28, y - 14)], mix(c, ink, 0.24))
            elif i == 6:
                for y in range(6):
                    for x in range(-1, 6):
                        if (x + y) % 2:
                            d.rectangle((x * 46, y * 46, (x + 1) * 46, (y + 1) * 46), mix(ink, c, 0.14))
            elif i == 7:
                for y in range(0, 345, 55):
                    for x in range(-49, 302, 64):
                        for n in [-1, 1]:
                            d.arc(
                                (x + n * 20 - 32, y - 59, x + n * 20 + 32, y + 33),
                                165 if n == 1 else 270,
                                267 if n == 1 else 369,
                                mix(c, accent, 0.53),
                                5,
                            )
        if j == 12:
            C = mix(c, ink, 0.9) if sum(c) > 412 else white
            d.line((24, 41, 228, 41), C, 6)
            d.line((24, 212, 228, 212), C, 5)
            d.text((128, 89), s["dec"], font=font(59, False), anchor="mm", fill=C, stroke_width=2)
            d.text(
                (128, 162),
                f"0{i}  /  IV" if t == 4 else f"0{i}  /  " + ("I" * t),
                font=font(49, False),
                anchor="mm",
                fill=C,
            )
        if j == 13:
            d.ellipse((10, 10, 246, 246), outline=accent, width=6)
            for n in range(48):
                a0 = pi * n / 24
                m = 83 if n % 4 == 0 else 95
                d.line(
                    (128 + m * sin(a0), 128 + m * cos(a0), 128 + 108 * sin(a0), 128 + 108 * cos(a0)),
                    accent,
                    width=5 if n % 4 == 0 else 3,
                )
            if i == 7:
                d.line((84, 88, 128, 128, 166, 60), white, 10)
                d.ellipse((116, 116, 140, 140), fill=shine)
            elif i in [2, 4, 5, 8]:
                n = [0, 0, 5, 0, 4, 8, 0, 0, 6][i]
                d.polygon(
                    [
                        (
                            128 + (79 if k % 2 == 0 else 35) * sin(k * pi / n),
                            128 - (79 if k % 2 == 0 else 35) * cos(k * pi / n),
                        )
                        for k in range(n * 2)
                    ],
                    fill=accent,
                )
                d.ellipse((109, 109, 147, 147), fill=shine)
            else:
                d.text(
                    (128, 125), f"0{i}", font=font(98, False), anchor="mm", fill=white, stroke_width=3
                )
        if j == 14:
            for x in [-260, -140, -20, 100, 220]:
                d.polygon([(x, 0), (x + 60, 0), (x + 204, 256), (x + 144, 256)], pal[2])
                d.polygon([(x + 68, 0), (x + 76, 0), (x + 220, 256), (x + 212, 256)], pal[4])
        A = np.clip(np.array(a) * light[:, :, None], 0, 255).astype("uint8")
        gray = np.full((S, S), metal, dtype="uint8")
        r = np.clip(rough + v * 0.12 + 7 * np.sin(xx * 14 + yy * 8), 12, 234).astype("uint8")
        glow = (
            (
                np.clip(A.astype(float) * ([0.32, 0.48, 0.68, 0.87][t - 1] if j == 5 else 0.95), 0, 255)
            ).astype("uint8")
            if j in (5, 15)
            else np.zeros_like(A)
        )
        if s.get("ink") and j in [5, 9, 10, 15]:
            if j == 15:
                A[:] = [255, 241, 197]
            if j == 9:
                A[:] = [7, 11, 23]
            if j == 10:
                A[:] = [255, 11, 31]
            gray[:] = 0
            r[:] = 218
            if j != 9:
                glow[:] = A
        for out, data in zip(output, (A, gray, r, glow)):
            out.paste(Image.fromarray(data).convert("RGBA"), ((j % 4) * S, (j // 4) * S))
    for out, tag in zip(output, ["base", "metal", "rough", "glow"]):
        out.save(folder / f"{key}_{tag}.png", compress_level=5)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="16 格四通道道具材质图集")
    ap.add_argument("--id", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--colors", nargs=5, required=True)
    ap.add_argument("--tier", choices=range(1, 5), type=int, default=1)
    ap.add_argument("--pattern", choices=range(1, 9), type=int, default=1)
    ap.add_argument("--badge", default="ART")
    ap.add_argument("--font", type=Path)
    ap.add_argument("--ink", action="store_true")
    a = ap.parse_args()
    if not re.fullmatch("[A-Za-z0-9_-]+", a.id) or not all(
        re.fullmatch("[A-Fa-f0-9]{6}", c) for c in a.colors
    ):
        ap.error("请检查 ID 及 RGB 颜色")
    out = a.out.resolve()
    if any((p / "resourceList.data").exists() for p in (out, *out.parents)):
        ap.error("请在地图外输出")
    out.mkdir(exist_ok=True, parents=True)
    make(dict(id=a.id, i=a.pattern, t=a.tier, dec=a.badge, colors=a.colors, ink=a.ink), out, a.font)
