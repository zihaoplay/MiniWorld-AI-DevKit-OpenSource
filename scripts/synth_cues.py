"""Original arcade sound design. All components are generated, including transients and room tone."""

import argparse
import json
import re
from math import pi
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, resample_poly, sosfilt

SR = 44100
rate = SR * 2
roots = [146.832, 329.628, 98, 391.995, 261.626, 174.614, 130.813, 110]
chords = [
    (0, 7, 12, 14, 19),
    (0, 4, 7, 12, 16),
    (0, 3, 7, 12, 15),
    (0, 2, 7, 9, 14),
    (0, 7, 11, 14, 16),
    (0, 5, 7, 12, 17),
    (0, 3, 7, 10, 15),
    (0, 5, 7, 12, 14),
]


def db(x):
    return round(20 * np.log10(max(x, 1e-10)), 2)


def gen(s, kind):
    i, t = s["i"], s["t"]
    q = t - 1
    rnd = np.random.default_rng(i * 936 + t * 103 + ord(kind))
    root = roots[i - 1] * 2 ** ([0, 2, -2, 0][q] / 12)
    durs = [0.49, 0.46, 0.68, 0.49, 0.51, 0.455, 0.82, 0.635]
    dur = {"S": durs[i - 1] + q * 0.048, "E": 0.65 + 0.084 * q, "R": 1.62}[kind]
    out = np.zeros(round(dur * rate))
    palette = chords[i - 1]

    def buf(t0, d):
        n = int(t0 * rate)
        v = out[n : n + round(rate * d)]
        return v, np.arange(len(v)) / rate

    def tone(t0, f, amp, d, fr=None, k=0.024, attack=0.0009, fm=0, m=2.01, vib=0, phase=0):
        a, x = buf(t0, d * 7)
        if not len(x):
            return
        y = (x * f + ((fr or f) - f) * k * (-np.expm1(-x / k))) * 2 * pi
        y += fm * np.sin(2 * pi * f * m * x) * np.exp(-x / (d * 0.34)) + 0.11 * vib * np.sin(
            2 * pi * 5 * x
        )
        a += amp * np.sin(y + phase) * (-np.expm1(-x / attack)) * np.exp(-x / d)

    def air(t0, amp, d, lo, hi, attack=0.00045):
        a, x = buf(t0, d * 6)
        if not len(x):
            return
        y = sosfilt(
            butter(2, [lo, hi], btype="bandpass", fs=rate, output="sos"), rnd.standard_normal(len(a))
        )
        a += amp * y / max(0.01, y.std()) * (-np.expm1(-x / attack)) * np.exp(-x / d)

    def hit(time, amp, rateup=1):
        air(time, amp * 0.39, 0.006, 1400 * rateup, 8200 * rateup)
        air(time + 0.002, amp * 0.43, 0.019, 260 * rateup, 1270 * rateup)
        tone(time, 280 * rateup, amp * 0.56, 0.029, 1352 * rateup, 0.005, fm=1.8)
        tone(time + 0.009, 847 * rateup, amp * 0.18, 0.023, 481 * rateup, 0.008, fm=1.3, m=2.7)

    def note(time, f, amp, d):
        if i == 1:
            tone(time, f, amp, d, f * 0.65, 0.021, attack=0.005, vib=1)
            tone(time + 0.007, f * 2.013, amp * 0.32, d * 0.41, f * 1.58, 0.039)
        elif i == 2:
            tone(time, f, amp, d, f * 1.31, 0.0021, fm=0.4)
            for r, a in [(2, 0.31), (3.98, 0.11), (5.18, 0.08)]:
                tone(time, r * f, a * amp, d * 0.46)
        elif i == 3:
            tone(time, f, amp, d, f * 1.8, 0.012, fm=0.96)
            for r, a in [(1.52, 0.65), (2.19, 0.31), (3.41, 0.2), (6.72, 0.11)]:
                tone(time, r * f, amp * a, d * 0.58, r * f * 1.16, 0.012)
        elif i == 4:
            tone(time, f, amp, d, f * 0.97, 0.027, 0.012, vib=1.3)
            tone(time, f * 2, amp * 0.21, d * 0.8, attack=0.005, vib=1.4)
            air(time, 0.067 * amp, d * 0.53, f, 4 * f, 0.01)
        elif i == 5:
            for j in (1, 2.002, 3.003, 5.016, 6.02):
                tone(time, f * j, amp / (j**1.1), d / (j**0.48), attack=0.0015)
            tone(time + 0.006, f * 1.009, amp * 0.35, d * 0.93, attack=0.005)
        elif i == 6:
            for j in range(1, 6):
                tone(time, f * j, 0.73 * amp / j, d / (j**0.36), f * 0.62 * j, 0.048, fm=1.84, m=0.5)
        elif i == 7:
            for j, a in [
                (1, 1),
                (1.197, 0.21),
                (2.003, 0.51),
                (2.413, 0.25),
                (3.01, 0.24),
                (4.42, 0.19),
                (6.83, 0.08),
            ]:
                tone(time, f * j, amp * a, d / (j**0.31), fm=0.16, m=0.97)
        elif i == 8:
            for j in [1, 2, 3, 4, 5, 7]:
                tone(
                    time,
                    j * f,
                    amp * (1 if j % 2 else 0.45) / j,
                    d / j**0.3,
                    j * f * 1.08,
                    0.009,
                    vib=0.64,
                )
            tone(time, f * 0.5, amp * 0.38, d * 0.82, f * 0.66, 0.047, fm=1.7)

    if kind == "S":
        bass = [80, 113, 58, 121, 100, 90, 65, 74][i - 1] * (1 - q * 0.063)
        # Fast leading edge, soft low body and high-frequency identity
        tone(0, bass, 1.08, 0.051 + 0.008 * q, bass * (4.8 + q * 0.4), 0.013, fm=1.51, m=1.45)
        tone(0.002, bass * 1.64, 0.55, 0.042, bass * 7, 0.009, fm=1.3)
        air(0, 0.66, 0.008, 940, 8450)
        air(0.001, 0.42, 0.039, 160, 1900)
        air(0.012, 0.22, 0.04 + 0.008 * q, 189, 685)
        hit(0.001, 0.54, 1.4 - q * 0.15)
        tone(
            0.002,
            root * 0.9,
            0.68,
            0.064,
            root * (5 + 0.62 * q),
            0.027,
            fm=[2, 0.8, 4, 0.4, 2, 5, 1.1, 3][i - 1],
            m=1.43,
        )
        if i == 1:
            air(0.024, 0.14, 0.094, 700, 3600, 0.02)
            for j in range(3 + q):
                tone(0.035 + j * 0.027, 380 + j * 92, 0.37 / (1 + j * 0.5), 0.04, 157 + j * 61, 0.013)
        if i == 2:
            for j in range(2 + q):
                tone(
                    0.016 + j * 0.032, 630 + 300 * j, 0.55 / (1 + j * 0.45), 0.028, 160 + j * 220, 0.015
                )
        if i == 3:
            for j in range(3 + q):
                a = 0.02 + 0.007 * j * j
                air(a, 0.27, 0.009, 740, 5200)
                tone(a, 88, 0.54, 0.051, 1400, 0.007, fm=4)
        if i == 4:
            for j in range(2 + q):
                air(0.022 + j * 0.021, 0.21, 0.026, 2500, 7800, 0.013)
            tone(0.011, 887, 0.63, 0.075, 2800, 0.06, 0.002, vib=1)
        if i == 5:
            for j in range(3):
                note(0.015 + 0.035 * j, root * 2 ** ([12, 7, 0][j] / 12), 0.26, 0.069)
        if i == 6:
            tone(0.003, 125, 0.72, 0.096, 1071, 0.072, fm=4.5, m=0.72)
            tone(0.022, 1120, 0.26, 0.082, 302, 0.064, fm=0.78)
        if i == 7:
            hit(0.036, 0.47, 0.84)
            note(0.011, root, 0.49, 0.218)
        if i == 8:
            tone(0.021, 92, 0.53, 0.122, 295, 0.094, fm=5.8, m=0.25)
            air(0.02, 0.17, 0.11, 220, 870)
        note(0.043, root * (2 if i != 4 else 1), 0.34 + 0.045 * q, 0.057 + 0.012 * q)
        if q:
            hit(0.018, 0.26 + 0.05 * q, 1.18)
            note(0.069, root * 2 ** (palette[2] / 12), 0.31, 0.076 + q * 0.014)
        if q >= 2:
            tone(0.015, bass * 0.76, 0.75, 0.108, bass * 2.6, 0.034)
            note(0.098, root * 2 ** (palette[3] / 12), 0.22, 0.12)
            air(0.025, 0.11, 0.078, 2200, 3600, 0.023)
        if q == 3:
            note(0.119, root * 2 ** (palette[4] / 12), 0.23, 0.14)
            note(0.056, root, 0.44, 0.125)
            for j in range(5):
                tone(
                    0.055 + 0.019 * j, root * 2 ** ((palette[j] + 19) / 12), 0.089, 0.052, attack=0.0035
                )
    if kind == "E":
        air(0, 0.29, 0.065, 300, 1450, 0.02)
        air(0.05, 0.13, 0.036, 1700, 5400, 0.011)
        hit(0.016, 0.79, 0.83)
        hit(0.111, 0.85, 1.49)
        hit(0.14, 0.52, 1.05)
        tone(0.115, 86, 0.62, 0.11, 500, 0.016)
        for j in range(2 + q):
            note(
                0.08 + j * (0.095 - 0.009 * q),
                root * 2 ** (palette[j] / 12),
                0.43 - 0.029 * j,
                0.103 + 0.023 * q,
            )
        if q > 1:
            tone(0.011, root * 2.1, 0.34, 0.097, root * 0.51, 0.073, 0.009, fm=0.8)
        if q == 3:
            note(0.29, root * 0.5, 0.57, 0.16)
            air(0.22, 0.17, 0.094, 2500, 7000, 0.057)
    if kind == "R":
        hit(0.043, 0.45, 1.1)
        hit(0.207, 0.81, 0.87)
        hit(0.246, 0.58, 1.34)
        air(0.25, 0.29, 0.073, 240, 1900, 0.027)
        tone(0.246, 138, 0.52, 0.083, 772, 0.09, fm=1.9)
        note(0.26, root * 2, 0.27, 0.112)
        for j in range(3 + q):
            hit(0.432 + j * 0.021, 0.144, 1.18 + 0.08 * j)
        for j in range(1 + q):
            note(0.54 + 0.105 * j, root * 2 ** (palette[j] / 12), 0.32 - 0.023 * j, 0.124)
        air(0.82, 0.27, 0.122, 330, 2800, 0.105)
        tone(0.82, root * 2, 0.29, 0.145, 84, 0.14, 0.043, fm=0.84)
        hit(1.125, 0.7, 0.77)
        hit(1.164, 1, 1.15)
        hit(1.33, 0.72, 0.91)
        hit(1.365, 0.93, 1.27)
        tone(1.155, 69, 0.58, 0.084, 352, 0.021)
        note(1.174, root * 2 ** (palette[min(q + 1, 4)] / 12), 0.43, 0.095)
        note(1.365, root * 2, 0.34, 0.069)
        if q >= 2:
            note(1.365, root * 3, 0.26, 0.081)
    dry = out.copy()
    for j, dt in enumerate([0.012, 0.0217, 0.047, 0.078, 0.114, 0.163, 0.227]):
        n = int(dt * rate)
        out[n:] += dry[:-n] * (-1) ** j * (0.077 + 0.025 * q) * (0.73**j)
    out = sosfilt(butter(2, [39, 14500], fs=rate, btype="bandpass", output="sos"), out)
    out = np.tanh(out * 1.22)
    y = resample_poly(out, 1, 2)
    y[:30] *= np.linspace(0, 1, 30)
    y[-2048:] *= np.linspace(1, 0, 2048) ** 1.8
    y *= min(
        (0.73 if kind == "S" else 0.64) / np.max(np.abs(y)),
        (0.174 if kind == "S" else 0.113) / np.sqrt(np.mean(y * y)),
    )
    return y


def main():
    ap = argparse.ArgumentParser(description="合成四档街机音色 S / E / R 和试听 WAV")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--prefix", default="FX")
    ap.add_argument("--voices", nargs="+", type=int, choices=range(1, 9), default=list(range(1, 9)))
    ap.add_argument("--tiers", nargs="+", type=int, choices=range(1, 5), default=list(range(1, 5)))
    args = ap.parse_args()
    if not re.fullmatch("[A-Za-z][A-Za-z0-9_-]*", args.prefix):
        ap.error("使用字母数字、下划线或连字符")
    root = args.out.resolve()
    if any((p / "resourceList.data").exists() for p in (root, *root.parents)):
        ap.error("请在地图外输出")
    sounds = root / "OGG"
    sounds.mkdir(exist_ok=False, parents=True)
    entries = {}
    demo = []
    for i in dict.fromkeys(args.voices):
        for t in dict.fromkeys(args.tiers):
            for kind in "SER":
                path = sounds / f"{args.prefix}{i}{t}{kind}.ogg"
                sf.write(
                    path,
                    gen(dict(i=i, t=t), kind),
                    SR,
                    format="OGG",
                    subtype="VORBIS",
                    compression_level=0.37,
                )
                y, hz = sf.read(path)
                peak = np.max(np.abs(resample_poly(y, 4, 1)))
                if not (hz == SR and y.ndim == 1 and peak < 0.96 and len(y) > SR * 0.4):
                    raise ValueError(f"声音回读不符 {path}")
                entries[path.name] = dict(
                    duration=round(len(y) / hz, 3),
                    peak_dbtp=float(db(peak)),
                    rms=float(db(np.sqrt(np.mean(y * y)))),
                    size=path.stat().st_size,
                )
                demo.extend([y, np.zeros(12000)])
    (root / "audio.json").write_text(json.dumps(entries, indent=2), encoding="utf8")
    sf.write(root / "preview.wav", np.concatenate(demo), SR, "PCM_16")
    print("OGG", len(entries), "max dBTP", max(q["peak_dbtp"] for q in entries.values()))


if __name__ == "__main__":
    main()
