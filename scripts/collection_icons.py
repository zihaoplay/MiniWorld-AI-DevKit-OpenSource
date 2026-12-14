"""Pack transparent renders into bordered game icons and a contact sheet."""

import argparse, sys
from pathlib import Path
from PIL import Image, ImageEnhance, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from mw_assets import outside_map, output, require


def icon(p, t, angle):
    with Image.open(p) as img:
        rgba = img.convert("RGBA")
    alpha = rgba.getchannel("A")
    require(alpha.getextrema()[0] == 0 and alpha.getbbox(), f"需要透明背景和非空图像 {p}")
    part = rgba.crop(alpha.getbbox()).rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    part = part.crop(part.getbbox())
    fit = 730 / max(part.size)
    part = part.resize(tuple(max(1, round(fit * v)) for v in part.size), Image.Resampling.LANCZOS)
    xy = ((800 - part.width) // 2, (800 - part.height) // 2)
    mask = Image.new("L", (800, 800))
    mask.paste(part.getchannel("A"), xy)
    bg = Image.new("RGBA", mask.size, "#0d1325")
    bg.putalpha(mask.filter(ImageFilter.MaxFilter(15)))
    edge = Image.new("RGBA", mask.size, ["#a9cddb", "#c8a2ff", "#ffad64", "#ffe094"][t - 1])
    edge.putalpha(mask.filter(ImageFilter.MaxFilter(9)))
    bg.alpha_composite(edge)
    bg.alpha_composite(ImageEnhance.Contrast(part).enhance(1.09), xy)
    return bg.resize((200, 200), Image.Resampling.LANCZOS)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("images", nargs="+", type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--angle", type=float, default=0)
    p.add_argument(
        "--tier", type=int, choices=range(1, 5), help="固定品质。省略时按输入顺序每四张循环。"
    )
    args = p.parse_args()
    root = outside_map(args.out)
    require(len({f.stem.casefold() for f in args.images}) == len(args.images), "同名文件")
    sheet = Image.new("RGB", (440, 110 * ((len(args.images) + 3) // 4)), "#1c2637")
    for n, f in enumerate(args.images):
        icon_img = icon(f, args.tier or n % 4 + 1, args.angle)
        out = root / "PNG" / (f.stem + "_icon.png")
        require(out.resolve() not in {p.resolve() for p in args.images}, "禁止覆盖输入")
        with output(out) as tmp:
            icon_img.save(tmp, format="PNG")
        small = icon_img.resize((104, 104), Image.Resampling.LANCZOS)
        sheet.paste(small, (110 * (n % 4) + 3, 110 * (n // 4) + 3), small)
    with output(root / "sheet.png") as tmp:
        sheet.save(tmp, format="PNG")


if __name__ == "__main__":
    main()
