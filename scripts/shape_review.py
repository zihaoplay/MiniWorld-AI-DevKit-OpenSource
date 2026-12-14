"""Review repeated outlines in product families, from transparent orthographic render sets.
Paths in the input JSON are relative to that file (absolute paths also accepted).
No model, image or game data is modified. Ignores hues; alpha values below the cutoff are treated as background.
"""

import argparse
import itertools
import json
from pathlib import Path
from statistics import median

from PIL import Image, ImageDraw, ImageFont


def normalized(path):
    with Image.open(path) as im:
        if "A" not in im.getbands():
            raise ValueError(f"需要含透明背景的正侧面渲染 {path}")
        a = im.getchannel("A").point(lambda t: 255 if t >= 115 else 0)
        if not a.getbbox() or a.getextrema()[0] != 0:
            raise ValueError(f"无有效主体或背景不透明 {path}")
        b = a.getbbox()
        if b[0] == 0 or b[1] == 0 or b[2] == a.width or b[3] == a.height:
            raise ValueError(f"视图可能裁切 {path}")
        a = a.crop(b)
        scale = 250 / max(a.size)
        a = a.resize(tuple(max(1, round(z * scale)) for z in a.size), Image.Resampling.LANCZOS)
        mask = Image.new("1", (256, 256))
        mask.paste(
            a.point(lambda t: 255 if t >= 128 else 0).convert("1"),
            ((256 - a.width) // 2, (256 - a.height) // 2),
        )
        return mask


def score(a, b):
    return (a & b).bit_count() / (a | b).bit_count()


def compare(doc, root):
    refs = doc.get("reference", {})
    groups = doc["groups"]
    tags = {code: key for key, codes in groups.items() for code in codes}
    order = [item for g in groups.values() for item in g]
    if len(tags) != len(order) or set(tags) & set(refs):
        raise ValueError("编号必须唯一")
    files = {**refs, **{k: v for row in groups.values() for k, v in row.items()}}
    masks = {k: normalized(root / v) for k, v in files.items()}
    bits = {key: int.from_bytes(im.tobytes(), "big") for key, im in masks.items()}
    values = {"same_family": [], "other_families": [], "previous_set": []}
    for left, right in itertools.combinations(bits, 2):
        if left not in tags and right not in tags:
            continue
        scope = (
            "previous_set"
            if left not in tags or right not in tags
            else "same_family"
            if tags[left] == tags[right]
            else "other_families"
        )
        values[scope].append((round(score(bits[left], bits[right]), 4), left, right))
    summary = {}
    for scope, r in values.items():
        if r:
            summary[scope] = dict(
                count=len(r),
                median=round(median(v[0] for v in r), 4),
                closest=sorted(r, reverse=True)[:12],
            )
    return summary, masks


def board(groups, masks):
    cols = max(len(v) for v in groups.values())
    w, h = 306, 144
    bg = Image.new("RGB", (cols * w, len(groups) * h), "#fbf6e9")
    draw = ImageDraw.Draw(bg)
    for j, row in enumerate(groups.values()):
        for k, code in enumerate(row):
            x, y = k * w, j * h
            if j % 2 == 1:
                draw.rectangle((x, y, x + w, y + h), fill="#F1EAD5")
            im = masks[code].convert("L")
            im = im.crop(im.getbbox())
            factor = min((w - 40) / im.width, (h - 29) / im.height)
            im = im.resize(
                tuple(max(1, round(s * factor)) for s in im.size), Image.Resampling.LANCZOS
            )
            bg.paste(
                "#153D3D",
                (
                    x + (w - im.width) // 2,
                    y + (h - im.height) // 2,
                    x + (w - im.width) // 2 + im.width,
                    y + (h - im.height) // 2 + im.height,
                ),
                im,
            )
            draw.text((x + 9, y + 5), code, fill="#9e3841", font=ImageFont.load_default(size=13))
    return bg


def run(path, out):
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    summary, masks = compare(doc, path.resolve().parent)
    out = out.resolve()
    if any((p / "resourceList.data").exists() for p in (out, *out.parents)):
        raise ValueError("在地图外保存检查结果")
    out.mkdir(exist_ok=True, parents=True)
    board(doc["groups"], masks).save(out / "silhouettes.png")
    (out / "silhouette_review.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf8"
    )
    for group, r in summary.items():
        print(group, r["count"], r["median"], r["closest"][0])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("manifest", type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    run(args.manifest, args.out)
