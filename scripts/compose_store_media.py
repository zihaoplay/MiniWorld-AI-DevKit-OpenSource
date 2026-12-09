# -*- coding: utf-8 -*-
"""
Commercial Store Cover & 5-Image Product Showcase Compositor (1280x640 exact 2:1)
for Mini World Resource Center: 常规枪械 · 第一期 (Standard Arsenal · Vol.01).

Composites all graphics at 2x supersampling (2560x1280) using variable-weight
NotoSansSC-VF + Bahnschrift, real Blender 5.2 3D renders, and real 512x512 RGBA
scope reticles, then LANCZOS-downsamples to exact 1280x640 PNG (< 2.5 MB).
"""
from __future__ import annotations

import json
import math
import os
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

PROJECT_ROOT = os.environ.get("MINIWORLD_PROJECT_DIR", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MANIFEST_PATH = os.path.join(PROJECT_ROOT, "ASSET_MANIFEST.json")
RENDERS_DIR = os.path.join(PROJECT_ROOT, "05_icons_2d", "store_renders_3d")
RETICLES_DIR = os.path.join(PROJECT_ROOT, "05_icons_2d", "reticles")
OUT_DIR = os.path.join(PROJECT_ROOT, "FOR_MINIWORLD_STORE_MEDIA")

FONT_CJK_VF = r"C:\Windows\Fonts\NotoSansSC-VF.ttf"
FONT_CJK_BOLD_FB = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_LATIN_VF = r"C:\Windows\Fonts\bahnschrift.ttf"
FONT_MONO = r"C:\Windows\Fonts\consolab.ttf"

# 2x supersampled design coordinates -> downsampled cleanly to 1280x640
W, H = 2560, 1280
FINAL_W, FINAL_H = 1280, 640

# Tier 1 Color System: "Standard Tactical Military" (Slate Gunmetal + Steel Cyan + Brass Amber)
COL_BG_DARK = (10, 14, 20)
COL_BG_MID = (20, 28, 39)
COL_CYAN = (56, 189, 248)        # #38BDF8
COL_CYAN_SOFT = (125, 211, 252)
COL_AMBER = (245, 180, 48)       # Brass / Deagle accent
COL_EMERALD = (52, 211, 153)
COL_WHITE = (244, 247, 251)
COL_MUTED = (152, 168, 189)
COL_BORDER = (52, 71, 94)

GUN_SHORT = {
    "AR_HK416":         ("HK416-D 战术步枪",     "突击步枪",  "EO558 全息",        "ScopeReticle_HK416_EO558.png",     "5.56mm",    "5.56mm"),
    "AR_AKM_Zenit":     ("AKM-泽宁特 满改",       "突击步枪",  "PK-06 反射",        "ScopeReticle_AKM_PK06.png",        "7.62×39mm", "7.62×39"),
    "SMG_Vector45":     ("KRISS Vector 维克托",  "冲锋枪",    "RMR 微红点",        "ScopeReticle_Vector_RMR.png",      "9mm",       "9mm"),
    "SMG_MP5SD":        ("MP5-SD6 微声冲锋",      "微声冲锋",  "Aimpoint T-2",      "ScopeReticle_MP5SD_T2.png",        "9mm",       "9mm"),
    "SR_AWM":           ("AWM .338 冰原狙击",     "栓动狙击",  "8× 高倍狙击镜",     "ScopeReticle_AWM_8x.png",          ".338 Mag",  ".338"),
    "DMR_MK14EBR":      ("MK14-EBR 精确射手",     "精确射手",  "ACOG 4× 光纤镜",    "ScopeReticle_MK14_ACOG4x.png",     "7.62×51mm", "7.62×51"),
    "SG_M870_Breacher": ("M870-破门者 霰弹枪",    "泵动霰弹",  "SRS 太阳能反射",    "ScopeReticle_M870_SRS.png",        "12 GAUGE",  "12G"),
    "HG_Deagle50":      ("沙漠之鹰 .50AE 玄金",   "重型手枪",  "玄金定制 RMR",      "ScopeReticle_Deagle_GoldRMR.png",  ".50 AE",    ".50AE"),
}

AMMO_COMPAT = {
    "AMMO_556":    "适配：HK416-D 战术步枪",
    "AMMO_762x39": "适配：AKM-泽宁特 满改",
    "AMMO_9mm":    "适配：KRISS Vector / MP5-SD6",
    "AMMO_338":    "适配：AWM .338 冰原狙击",
    "AMMO_762x51": "适配：MK14-EBR 精确射手",
    "AMMO_12G":    "适配：M870-破门者 霰弹枪",
    "AMMO_50AE":   "适配：沙漠之鹰 .50AE 玄金",
}


def font_cjk(size: int, weight: bytes = b"Bold"):
    try:
        f = ImageFont.truetype(FONT_CJK_VF, size)
        f.set_variation_by_name(weight)
        return f
    except Exception:
        return ImageFont.truetype(FONT_CJK_BOLD_FB, size)


def font_latin(size: int, weight: bytes = b"Bold Condensed"):
    try:
        f = ImageFont.truetype(FONT_LATIN_VF, size)
        f.set_variation_by_name(weight)
        return f
    except Exception:
        return ImageFont.truetype(FONT_MONO, size)


def make_armory_bg(
    glow_centers: list[tuple[float, float, float, tuple[int, int, int], float]] | None = None
) -> Image.Image:
    """Create 2560x1280 rich studio dark slate backdrop with grid, vignette, and glow."""
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = x / W
    ny = y / H

    # Diagonal radial gradient base
    grad = np.clip(1.0 - np.sqrt(((nx - 0.62) * 0.9) ** 2 + ((ny - 0.48) * 1.1) ** 2), 0.0, 1.0)
    rgb = np.zeros((H, W, 3), dtype=np.float32)
    for c in range(3):
        rgb[:, :, c] = COL_BG_DARK[c] + (COL_BG_MID[c] - COL_BG_DARK[c]) * (grad ** 1.35)

    # Volumetric spotlights
    if glow_centers is None:
        glow_centers = [
            (0.66, 0.48, 0.44, COL_CYAN, 0.20),
            (0.18, 0.25, 0.35, (30, 64, 110), 0.18),
        ]
    for gx, gy, rad, gcol, strength in glow_centers:
        d2 = (((nx - gx) * (W / H)) ** 2 + (ny - gy) ** 2) / (rad ** 2)
        gmask = np.exp(-d2 * 2.2) * strength
        for c in range(3):
            rgb[:, :, c] += gcol[c] * gmask

    # Subtle architectural tactical grid lines (every 80px @ 2x)
    grid_mask = ((np.arange(W) % 160 == 0)[None, :] | (np.arange(H) % 160 == 0)[:, None])
    sub_mask = ((np.arange(W) % 40 == 0)[None, :] | (np.arange(H) % 40 == 0)[:, None])
    rgb[sub_mask] += np.array([6.0, 9.0, 13.0])
    rgb[grid_mask] += np.array([10.0, 15.0, 22.0])

    # Subtle bottom-edge darken vignette
    edge_vig = np.clip((ny - 0.85) / 0.15, 0.0, 1.0) * 0.35
    rgb *= (1.0 - edge_vig[:, :, None])

    bg = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    draw = ImageDraw.Draw(bg)

    # Outer tactical registration frame ticks
    pad = 28
    tk = 44
    tick_col = (56, 189, 248, 120)
    for (cx, cy, sx, sy) in [
        (pad, pad, 1, 1),
        (W - pad, pad, -1, 1),
        (pad, H - pad, 1, -1),
        (W - pad, H - pad, -1, -1),
    ]:
        draw.line([(cx, cy), (cx + sx * tk, cy)], fill=tick_col, width=4)
        draw.line([(cx, cy), (cx, cy + sy * tk)], fill=tick_col, width=4)
    return bg


def trim_alpha(img: Image.Image, pad: int = 8) -> Image.Image:
    bbox = img.split()[3].getbbox()
    if not bbox:
        return img
    x0 = max(0, bbox[0] - pad)
    y0 = max(0, bbox[1] - pad)
    x1 = min(img.width, bbox[2] + pad)
    y1 = min(img.height, bbox[3] + pad)
    return img.crop((x0, y0, x1, y1))


def paste_with_shadow(
    canvas: Image.Image,
    fg: Image.Image,
    box: tuple[int, int, int, int],
    trim: bool = True,
    shadow_offset: tuple[int, int] = (0, 14),
    shadow_blur: int = 22,
    shadow_alpha: int = 165,
    contrast_boost: float = 1.04,
) -> tuple[int, int, int, int]:
    """Fit fg cleanly into box (x0,y0,x1,y1) preserving aspect ratio, with crisp cast shadow."""
    if trim:
        fg = trim_alpha(fg, pad=6)
    bw = box[2] - box[0]
    bh = box[3] - box[1]
    scale = min(bw / max(1, fg.width), bh / max(1, fg.height))
    nw = max(1, int(fg.width * scale))
    nh = max(1, int(fg.height * scale))
    resized = fg.resize((nw, nh), Image.Resampling.LANCZOS)

    if abs(contrast_boost - 1.0) > 1e-3:
        r, g, b, a = resized.split()
        rgb_img = ImageEnhance.Contrast(Image.merge("RGB", (r, g, b))).enhance(contrast_boost)
        r2, g2, b2 = rgb_img.split()
        resized = Image.merge("RGBA", (r2, g2, b2, a))

    px = box[0] + (bw - nw) // 2
    py = box[1] + (bh - nh) // 2

    # Soft cast shadow derived cleanly from object alpha
    alpha = resized.split()[3]
    shad_alpha = alpha.point(lambda p: int(p * (shadow_alpha / 255.0)))
    shad = Image.new("RGBA", (nw + shadow_blur * 4, nh + shadow_blur * 4), (0, 0, 0, 0))
    shad.paste(Image.new("RGBA", (nw, nh), (4, 8, 14, 255)), (shadow_blur * 2, shadow_blur * 2), shad_alpha)
    shad = shad.filter(ImageFilter.GaussianBlur(shadow_blur))

    canvas.alpha_composite(shad, (px - shadow_blur * 2 + shadow_offset[0], py - shadow_blur * 2 + shadow_offset[1]))
    canvas.alpha_composite(resized, (px, py))
    return (px, py, px + nw, py + nh)


def draw_panel(
    canvas: Image.Image,
    rect: tuple[int, int, int, int],
    fill=(19, 27, 38, 222),
    outline=(54, 74, 98, 200),
    radius: int = 18,
    width: int = 2,
    accent_top: tuple[int, int, int, int] | None = None,
):
    ov = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rounded_rectangle(rect, radius=radius, fill=fill, outline=outline, width=width)
    if accent_top:
        d.line([(rect[0] + radius, rect[1] + 2), (rect[2] - radius, rect[1] + 2)], fill=accent_top, width=5)
    canvas.alpha_composite(ov)


def draw_pill(
    canvas: Image.Image,
    xy: tuple[int, int],
    text: str,
    font,
    fill=(22, 42, 62, 235),
    outline=(56, 189, 248, 210),
    text_col=(235, 248, 255),
    px: int = 22,
    py: int = 10,
    radius: int = 12,
    border_w: int = 2,
) -> tuple[int, int, int, int]:
    d_tmp = ImageDraw.Draw(canvas)
    tb = d_tmp.textbbox((0, 0), text, font=font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    x0, y0 = xy
    rect = (x0, y0, x0 + tw + px * 2, y0 + th + py * 2 + 4)
    ov = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rounded_rectangle(rect, radius=radius, fill=fill, outline=outline, width=border_w)
    canvas.alpha_composite(ov)
    draw = ImageDraw.Draw(canvas)
    draw.text((x0 + px - tb[0], y0 + py - tb[1] + 1), text, font=font, fill=text_col)
    return rect


def draw_standard_header(canvas: Image.Image, section_tag: str, title_cn: str, subtitle_cn: str):
    """Consistent architectural top bar across all 5 showcase sheets."""
    draw_panel(canvas, (44, 34, W - 44, 154), fill=(15, 22, 32, 236), outline=(56, 189, 248, 120), radius=16, width=2)
    f_badge = font_cjk(30, b"Bold")
    f_title = font_cjk(52, b"Black")
    f_sub = font_cjk(26, b"Medium")
    f_series = font_latin(28, b"Bold Condensed")

    r_pill = draw_pill(
        canvas,
        (72, 62),
        f"常规枪械 · 第一期  |  {section_tag}",
        f_badge,
        fill=(18, 52, 78, 245),
        outline=(56, 189, 248, 230),
        text_col=(186, 230, 253),
        px=24,
        py=10,
        radius=12,
    )
    draw = ImageDraw.Draw(canvas)
    tx = r_pill[2] + 32
    draw.text((tx, 58), title_cn, font=f_title, fill=COL_WHITE)

    # Right aligned series metadata
    sb = draw.textbbox((0, 0), subtitle_cn, font=f_sub)
    sw = sb[2] - sb[0]
    draw.text((W - 76 - sw, 52), subtitle_cn, font=f_sub, fill=COL_CYAN_SOFT)

    ser_txt = "TASK FORCE ZERO // STANDARD ARSENAL VOL.01"
    srb = draw.textbbox((0, 0), ser_txt, font=f_series)
    draw.text((W - 76 - (srb[2] - srb[0]), 98), ser_txt, font=f_series, fill=COL_MUTED)


def save_final(canvas: Image.Image, filename: str):
    os.makedirs(OUT_DIR, exist_ok=True)
    out_path = os.path.join(OUT_DIR, filename)
    final_rgb = canvas.convert("RGB").resize((FINAL_W, FINAL_H), Image.Resampling.LANCZOS)
    final_rgb.save(out_path, "PNG", optimize=True)
    kb = os.path.getsize(out_path) / 1024.0
    print(f"  [SAVED] {filename:42s} | {final_rgb.size[0]}x{final_rgb.size[1]} | {kb:7.1f} KB")
    return out_path


# ---------------------------------------------------------------------------
# IMAGE 0: STORE COVER (1280x640)
# ---------------------------------------------------------------------------
def build_cover(manifest: dict):
    bg = make_armory_bg(
        glow_centers=[
            (0.67, 0.50, 0.44, (45, 165, 240), 0.30),
            (0.60, 0.72, 0.25, (230, 165, 45), 0.16),
            (0.18, 0.45, 0.36, (25, 65, 115), 0.22),
        ]
    )

    # Place multi-gun Blender cluster on the right ~64% of cover canvas cleanly
    hero_path = os.path.join(RENDERS_DIR, "hero_cover_cluster.png")
    hero_img = Image.open(hero_path).convert("RGBA")
    hero_trim = trim_alpha(hero_img, pad=6)

    # Diagonal light sweep behind weapon cluster (cleanly left of weapon cluster)
    sweep = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sweep)
    sd.polygon([(1045, 0), (2560, 0), (2560, 1280), (885, 1280)], fill=(18, 32, 48, 125))
    sd.line([(1045, 0), (885, 1280)], fill=(56, 189, 248, 150), width=5)
    sd.line([(1061, 0), (901, 1280)], fill=(56, 189, 248, 45), width=14)
    bg.alpha_composite(sweep)

    # Composite real 3D cluster nicely sized inside right ~61% cleanly past divider line
    paste_with_shadow(
        bg,
        hero_trim,
        (1035, 34, 2525, 1246),
        trim=False,
        shadow_offset=(-10, 20),
        shadow_blur=34,
        shadow_alpha=195,
        contrast_boost=1.06,
    )

    # Left dark gradient scrim so typography stays crisp & readable even at 512x256 store thumbnail
    scrim_arr = np.zeros((H, W, 4), dtype=np.uint8)
    x_coord = np.linspace(0.0, 1.0, W)[None, :]
    fade = np.clip(1.0 - (x_coord - 0.25) / 0.16, 0.0, 1.0)
    scrim_arr[:, :, 0] = 9
    scrim_arr[:, :, 1] = 13
    scrim_arr[:, :, 2] = 19
    scrim_arr[:, :, 3] = (fade ** 1.3 * 225).astype(np.uint8)
    scrim = Image.fromarray(scrim_arr, "RGBA")
    bg.alpha_composite(scrim)

    # Left Editorial Lockup
    f_tier_cn = font_cjk(42, b"Black")
    f_tier_en = font_latin(32, b"Bold Condensed")
    f_kicker = font_cjk(34, b"Bold")
    f_title_main = font_cjk(112, b"Black")
    f_title_sub = font_cjk(98, b"Black")
    f_feat = font_cjk(34, b"Bold")
    f_foot = font_cjk(26, b"Medium")

    # Series & Tier Badge (matches future 史诗级 / 传说级 template!)
    rp = draw_pill(
        bg,
        (92, 120),
        "常规枪械  ·  第一期",
        f_tier_cn,
        fill=(14, 54, 82, 245),
        outline=(56, 189, 248, 255),
        text_col=(214, 242, 255),
        px=32,
        py=14,
        radius=14,
        border_w=3,
    )
    draw = ImageDraw.Draw(bg)
    draw.text((rp[2] + 22, 136), "STANDARD TIER // VOL.01", font=f_tier_en, fill=COL_CYAN)

    # Series Title Block with layered shadow
    draw.text((96, 256), "零号特遣  ·  制式实战武装", font=f_kicker, fill=COL_CYAN_SOFT)

    t1 = "现代战术"
    t2 = "满改军火库"
    # Clean drop shadow
    draw.text((98, 336), t1, font=f_title_main, fill=(0, 0, 0, 200))
    draw.text((92, 330), t1, font=f_title_main, fill=COL_WHITE)

    draw.text((98, 470), t2, font=f_title_sub, fill=(0, 0, 0, 200))
    draw.text((92, 464), t2, font=f_title_sub, fill=(235, 245, 255))

    # Accent tactical rule
    draw.rectangle((92, 622, 640, 630), fill=COL_CYAN)
    draw.rectangle((654, 622, 740, 630), fill=COL_AMBER)

    # 3 crisp key selling-point rows (legible even on mobile thumbnail)
    feats = [
        (COL_CYAN,    "8 大主力枪械",  "步枪 / 冲锋 / 狙击 / 霰弹 / 手枪全覆"),
        (COL_EMERALD, "8 套真实开镜",  "腰射 AR 镀膜镜片 · 开镜专属分划准星"),
        (COL_AMBER,   "7 种独立口径",  "专属弹药箱实弹建模 · 4槽模块化拆装"),
    ]
    fy = 678
    for dot_col, lead, desc in feats:
        draw_panel(bg, (92, fy, 868, fy + 98), fill=(18, 26, 38, 224), outline=(52, 76, 102, 180), radius=14, width=2)
        d2 = ImageDraw.Draw(bg)
        d2.rounded_rectangle((112, fy + 22, 124, fy + 76), radius=5, fill=dot_col)
        d2.text((144, fy + 25), lead, font=f_feat, fill=dot_col)
        lb = d2.textbbox((0, 0), lead, font=f_feat)
        d2.text((160 + (lb[2] - lb[0]), fy + 28), f" {desc}", font=font_cjk(27, b"Medium"), fill=(224, 234, 246))
        fy += 116

    # Bottom corner technical watermark & subtle top-right telemetry
    draw = ImageDraw.Draw(bg)
    draw.text((94, 1086), "全系 3D 硬表面自研建模  ·  零遮挡开镜调校  ·  常规 / 史诗 / 传说系列首作", font=f_foot, fill=COL_MUTED)
    tr_txt = "MINI WORLD 3.0 // 08 WEAPONS · 31 ATTACHMENTS · 07 CALIBERS"
    trb = draw.textbbox((0, 0), tr_txt, font=font_latin(22, b"Bold Condensed"))
    draw.text((W - 84 - (trb[2] - trb[0]), 46), tr_txt, font=font_latin(22, b"Bold Condensed"), fill=(102, 132, 166))

    return save_final(bg, "00_Cover_StandardArsenal_Vol01.png")


# ---------------------------------------------------------------------------
# IMAGE 1: FULL 8-GUN LINEUP (1280x640)
# ---------------------------------------------------------------------------
def build_lineup_8guns(manifest: dict):
    bg = make_armory_bg()
    draw_standard_header(
        bg,
        "全枪系图鉴",
        "八大主力满配枪械一览",
        "全 6 大作战定位 · 开箱即用的完整四槽配件形态",
    )

    f_cls = font_cjk(22, b"Bold")
    f_cal = font_latin(24, b"Bold Condensed")
    f_name = font_cjk(30, b"Black")
    f_stat = font_cjk(22, b"Medium")

    cols, rows = 4, 2
    gap_x, gap_y = 26, 26
    x0_start, y0_start = 46, 184
    card_w = (W - 92 - gap_x * (cols - 1)) // cols
    card_h = (H - y0_start - 44 - gap_y * (rows - 1)) // rows

    for idx, g in enumerate(manifest["guns"]):
        r = idx // cols
        c = idx % cols
        cx0 = x0_start + c * (card_w + gap_x)
        cy0 = y0_start + r * (card_h + gap_y)
        cx1, cy1 = cx0 + card_w, cy0 + card_h

        is_flagship = g["key"] in ("SR_AWM", "HG_Deagle50", "AR_HK416")
        top_acc = COL_AMBER + (200,) if g["key"] == "HG_Deagle50" else COL_CYAN + (190,)
        draw_panel(
            bg,
            (cx0, cy0, cx1, cy1),
            fill=(17, 24, 34, 232),
            outline=(68, 96, 128, 200) if is_flagship else (48, 66, 88, 180),
            radius=16,
            width=2,
            accent_top=top_acc,
        )

        # Subtle bay illumination under gun
        bay = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
        bd = ImageDraw.Draw(bay)
        bd.ellipse((40, 80, card_w - 40, card_h - 120), fill=(42, 92, 136, 36))
        bg.alpha_composite(bay, (cx0, cy0))

        short_cn, cls_cn, optic_cn, _, cal_full, cal_short = GUN_SHORT[g["key"]]

        # Class badge & caliber pill
        draw_pill(
            bg,
            (cx0 + 18, cy0 + 18),
            cls_cn,
            f_cls,
            fill=(20, 48, 72, 230),
            outline=(56, 189, 248, 175),
            text_col=COL_CYAN_SOFT,
            px=14,
            py=6,
            radius=8,
        )
        draw = ImageDraw.Draw(bg)
        cb = draw.textbbox((0, 0), cal_full, font=f_cal)
        draw.text((cx1 - 20 - (cb[2] - cb[0]), cy0 + 23), cal_full, font=f_cal, fill=COL_AMBER if g["key"] == "HG_Deagle50" else COL_MUTED)

        # Real 3D Gun render (hero or catalog angle)
        gun_png = os.path.join(RENDERS_DIR, f"gun_{idx + 1:02d}_{g['key']}_hero.png")
        gun_img = Image.open(gun_png).convert("RGBA")
        paste_with_shadow(
            bg,
            gun_img,
            (cx0 + 20, cy0 + 66, cx1 - 20, cy1 - 120),
            trim=True,
            shadow_offset=(0, 12),
            shadow_blur=14,
            shadow_alpha=155,
            contrast_boost=1.05,
        )

        # Bottom divider & Title + Telemetry
        draw = ImageDraw.Draw(bg)
        draw.line([(cx0 + 18, cy1 - 106), (cx1 - 18, cy1 - 106)], fill=(45, 62, 82, 210), width=2)
        draw.text((cx0 + 20, cy1 - 94), short_cn, font=f_name, fill=COL_WHITE)

        dmg_txt = f"{g['damage']}×{g['shrapnel']}" if g["shrapnel"] > 1 else str(g["damage"])
        stat_str = f"伤害 {dmg_txt} · {g['rpm']} RPM · {g['mag']}发 · {optic_cn}"
        draw.text((cx0 + 20, cy1 - 46), stat_str, font=f_stat, fill=COL_MUTED)

    return save_final(bg, "01_Show_Lineup_8Guns.png")


# ---------------------------------------------------------------------------
# IMAGE 2: DUAL-STATE COATED OPTICS + 8 BESPOKE RETICLES (1280x640)
# ---------------------------------------------------------------------------
def build_optics_reticles(manifest: dict):
    bg = make_armory_bg(
        glow_centers=[
            (0.50, 0.55, 0.50, (40, 145, 220), 0.20),
            (0.20, 0.25, 0.30, (42, 192, 128), 0.12),
        ]
    )
    draw_standard_header(
        bg,
        "核心光学工艺",
        "真镀膜光学镜片 × 8套专属定制开镜准星",
        "腰射立体镀膜镜片 · 开镜秒切高精度专属分划",
    )

    f_title = font_cjk(26, b"Black")
    f_sub = font_cjk(20, b"Bold")
    f_lbl = font_cjk(18, b"Bold")

    cols, rows = 4, 2
    gap_x, gap_y = 26, 26
    x0_start, y0_start = 46, 184
    card_w = (W - 92 - gap_x * (cols - 1)) // cols
    card_h = (H - y0_start - 44 - gap_y * (rows - 1)) // rows

    # Build clean stylized in-game sky/grass horizon backdrop for reticle eyepiece previews
    def make_horizon_patch(sz: int) -> Image.Image:
        yy, xx = np.mgrid[0:sz, 0:sz].astype(np.float32)
        ny = yy / sz
        nx = xx / sz
        arr = np.zeros((sz, sz, 3), dtype=np.float32)
        # Sky top, crisp horizon at 56%, tactical grass lower
        sky_mask = ny < 0.56
        t_sky = np.clip(ny / 0.56, 0.0, 1.0)
        for c, (hi, lo) in enumerate([(130, 215), (188, 240), (235, 248)]):
            arr[:, :, c] = np.where(sky_mask, hi + (lo - hi) * t_sky, 0.0)
        t_gnd = np.clip((ny - 0.56) / 0.44, 0.0, 1.0)
        for c, (hi, lo) in enumerate([(72, 42), (146, 102), (56, 36)]):
            arr[:, :, c] = np.where(~sky_mask, hi + (lo - hi) * t_gnd, arr[:, :, c])
        # Circular edge vignette inside eyepiece
        r2 = ((nx - 0.5) * 2.0) ** 2 + ((ny - 0.5) * 2.0) ** 2
        vig = np.clip(1.0 - np.maximum(0.0, r2 - 0.55) * 0.55, 0.35, 1.0)
        arr *= vig[:, :, None]
        return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB").convert("RGBA")

    eyepiece_sz = 236
    horizon_patch = make_horizon_patch(eyepiece_sz)

    # Circular alpha mask for crisp eyepiece ring
    circ_mask = Image.new("L", (eyepiece_sz, eyepiece_sz), 0)
    ImageDraw.Draw(circ_mask).ellipse((2, 2, eyepiece_sz - 3, eyepiece_sz - 3), fill=255)

    for idx, g in enumerate(manifest["guns"]):
        r = idx // cols
        c = idx % cols
        cx0 = x0_start + c * (card_w + gap_x)
        cy0 = y0_start + r * (card_h + gap_y)
        cx1, cy1 = cx0 + card_w, cy0 + card_h

        draw_panel(
            bg,
            (cx0, cy0, cx1, cy1),
            fill=(17, 24, 35, 232),
            outline=(56, 78, 104, 195),
            radius=16,
            width=2,
            accent_top=COL_CYAN + (185,),
        )

        short_cn, _, optic_cn, ret_file, _, _ = GUN_SHORT[g["key"]]
        draw = ImageDraw.Draw(bg)
        draw.text((cx0 + 20, cy0 + 18), f"{short_cn.split()[0]} · {optic_cn}", font=f_title, fill=COL_WHITE)

        # Left zone: Real 3D Blender coated scope render
        sc_box = (cx0 + 14, cy0 + 68, cx0 + card_w // 2 - 6, cy1 - 58)
        draw_panel(bg, sc_box, fill=(11, 16, 24, 210), outline=(42, 60, 82, 160), radius=12, width=1)
        sc_img = Image.open(os.path.join(RENDERS_DIR, f"scope_{idx + 1:02d}_{g['key']}.png")).convert("RGBA")
        paste_with_shadow(bg, sc_img, (sc_box[0] + 10, sc_box[1] + 10, sc_box[2] - 10, sc_box[3] - 10), shadow_offset=(0, 8), shadow_blur=10, contrast_boost=1.08)

        # Right zone: Real 512x512 reticle overlaid onto clean range horizon
        rt_box = (cx0 + card_w // 2 + 6, cy0 + 68, cx1 - 14, cy1 - 58)
        draw_panel(bg, rt_box, fill=(11, 16, 24, 210), outline=(42, 60, 82, 160), radius=12, width=1)

        eye_comp = horizon_patch.copy()
        ret_img = Image.open(os.path.join(RETICLES_DIR, ret_file)).convert("RGBA")
        ret_resized = ret_img.resize((eyepiece_sz, eyepiece_sz), Image.Resampling.LANCZOS)
        eye_comp.alpha_composite(ret_resized)
        # Apply circular clip cleanly
        eye_clipped = Image.new("RGBA", (eyepiece_sz, eyepiece_sz), (0, 0, 0, 0))
        eye_clipped.paste(eye_comp, (0, 0), circ_mask)
        # Draw crisp steel ring around eyepiece
        ed = ImageDraw.Draw(eye_clipped)
        ed.ellipse((2, 2, eyepiece_sz - 3, eyepiece_sz - 3), outline=(90, 120, 155, 230), width=4)

        ex = rt_box[0] + (rt_box[2] - rt_box[0] - eyepiece_sz) // 2
        ey = rt_box[1] + (rt_box[3] - rt_box[1] - eyepiece_sz) // 2
        bg.alpha_composite(eye_clipped, (ex, ey))

        # Mini comparison captions cleanly aligned in footer bays
        draw = ImageDraw.Draw(bg)
        mid_x = (sc_box[2] + rt_box[0]) // 2
        t_left = "腰射镀膜"
        t_right = "开镜分划"
        lb1 = draw.textbbox((0, 0), t_left, font=f_lbl)
        lb2 = draw.textbbox((0, 0), t_right, font=f_lbl)
        arrb = draw.textbbox((0, 0), "→", font=f_sub)
        sc_cx = (sc_box[0] + sc_box[2]) // 2
        rt_cx = (rt_box[0] + rt_box[2]) // 2
        draw.text((sc_cx - (lb1[2] - lb1[0]) // 2, cy1 - 40), t_left, font=f_lbl, fill=COL_CYAN_SOFT)
        draw.text((rt_cx - (lb2[2] - lb2[0]) // 2, cy1 - 40), t_right, font=f_lbl, fill=COL_AMBER)
        draw.text((mid_x - (arrb[2] - arrb[0]) // 2, cy1 - 42), "→", font=f_sub, fill=COL_MUTED)

    return save_final(bg, "02_Show_Optics_8Reticles.png")


# ---------------------------------------------------------------------------
# IMAGE 3: MODULARITY + 1H/2H STANCE + ADS ALIGNMENT (1280x640)
# ---------------------------------------------------------------------------
def build_modular_stance_ads(manifest: dict):
    bg = make_armory_bg(
        glow_centers=[
            (0.28, 0.56, 0.42, (48, 165, 240), 0.22),
            (0.78, 0.36, 0.30, (240, 175, 50), 0.14),
            (0.78, 0.78, 0.30, (48, 185, 220), 0.14),
        ]
    )
    draw_standard_header(
        bg,
        "硬表面与操作细节",
        "四槽模块化拆装 · 单双手持姿 · 零遮挡开镜",
        "以 HK416-D / MK14-EBR / 沙漠之鹰 真实实模演示",
    )

    f_card_t = font_cjk(30, b"Black")
    f_call_t = font_cjk(24, b"Black")
    f_call_s = font_cjk(20, b"Medium")

    # LEFT BIG CARD: Exploded HK416-D Modular Sockets
    l_rect = (46, 184, 1410, 1236)
    draw_panel(bg, l_rect, fill=(16, 23, 33, 234), outline=(56, 189, 248, 160), radius=18, width=2, accent_top=COL_CYAN + (210,))
    draw = ImageDraw.Draw(bg)
    draw.text((76, 208), "全系标配 4 大独立骨架插槽（模块化拆装）", font=f_card_t, fill=COL_WHITE)
    draw.text((76, 250), "本体零穿模分离建模  ·  配件挂点坐标严密锁定  ·  支持热插拔替换", font=f_call_s, fill=COL_CYAN_SOFT)

    exp_img = Image.open(os.path.join(RENDERS_DIR, "detail_exploded_hk416.png")).convert("RGBA")
    ex_box = paste_with_shadow(
        bg,
        exp_img,
        (90, 320, 1370, 1140),
        trim=True,
        shadow_offset=(0, 16),
        shadow_blur=24,
        shadow_alpha=180,
        contrast_boost=1.06,
    )

    # Tactile leader lines + callout pills anchored to the 4 separated assemblies
    draw = ImageDraw.Draw(bg)
    line_col = (56, 189, 248, 175)
    # Top scope leader -> directly above EO558 hood
    draw.line([(810, 355), (810, 444)], fill=line_col, width=3)
    draw.ellipse((804, 438, 816, 450), fill=COL_CYAN)
    # Left muzzle leader -> points cleanly up to SOCOM underside
    draw.line([(210, 770), (210, 728)], fill=line_col, width=3)
    draw.ellipse((204, 722, 216, 734), fill=COL_CYAN)
    # Right stock leader -> stock comb top
    draw.line([(1165, 535), (1165, 616)], fill=line_col, width=3)
    draw.ellipse((1159, 610, 1171, 622), fill=COL_CYAN)
    # Bottom mag leader -> mag floorplate edge
    draw.line([(840, 1146), (785, 1146), (785, 1082)], fill=(245, 180, 48, 185), width=3)
    draw.ellipse((779, 1076, 791, 1088), fill=COL_AMBER)

    draw_pill(bg, (635, 304), "d_sight2 · 光学瞄具槽", f_call_t, fill=(16, 46, 70, 240), outline=(56, 189, 248, 225), px=20, py=9)
    draw_pill(bg, (76, 770), "d_muzzle · 枪口配件槽", f_call_t, fill=(22, 42, 62, 240), outline=(56, 189, 248, 215), px=20, py=9)
    draw_pill(bg, (840, 1122), "d_mag1 · 弹匣槽（完整退匣动作）", f_call_t, fill=(42, 36, 18, 240), outline=(245, 180, 48, 225), text_col=(254, 240, 198), px=20, py=9)
    draw_pill(bg, (1010, 482), "d_stock · 战术枪托槽", f_call_t, fill=(16, 46, 70, 240), outline=(56, 189, 248, 215), px=20, py=9)

    # TOP-RIGHT CARD: 1H Pistol vs 2H Rifle Stance Calibration
    tr_rect = (1440, 184, W - 46, 694)
    draw_panel(bg, tr_rect, fill=(16, 23, 33, 234), outline=(245, 180, 48, 165), radius=18, width=2, accent_top=COL_AMBER + (210,))
    draw = ImageDraw.Draw(bg)
    draw.text((1470, 206), "独立持枪姿态校验：手枪单手持 vs 长枪双手稳持", font=f_card_t, fill=COL_WHITE)

    deag_fpv = Image.open(os.path.join(RENDERS_DIR, "detail_fpv_deagle.png")).convert("RGBA")
    hk_fpv = Image.open(os.path.join(RENDERS_DIR, "detail_fpv_hk416.png")).convert("RGBA")
    draw_panel(bg, (1468, 266, 1968, 668), fill=(11, 16, 23, 215), outline=(64, 82, 102, 170), radius=14, width=1)
    draw_panel(bg, (1992, 266, W - 74, 668), fill=(11, 16, 23, 215), outline=(64, 82, 102, 170), radius=14, width=1)

    paste_with_shadow(bg, deag_fpv, (1488, 280, 1948, 600), shadow_offset=(0, 10), shadow_blur=14, contrast_boost=1.06)
    paste_with_shadow(bg, hk_fpv, (2004, 280, W - 86, 600), shadow_offset=(0, 10), shadow_blur=14, contrast_boost=1.06)

    draw = ImageDraw.Draw(bg)
    draw.text((1555, 616), "手枪 · 单手居中握持校轴", font=f_call_t, fill=COL_AMBER)
    draw.text((2075, 616), "步/冲/狙/霰 · 双手协同稳持", font=f_call_t, fill=COL_CYAN_SOFT)

    # BOTTOM-RIGHT CARD: True Dual-State ADS Comparison (Real EO558 lens -> Same EO558 housing + glowing reticle!)
    br_rect = (1440, 724, W - 46, 1236)
    draw_panel(bg, br_rect, fill=(16, 23, 33, 234), outline=(56, 189, 248, 170), radius=18, width=2, accent_top=COL_CYAN + (210,))
    draw = ImageDraw.Draw(bg)
    draw.text((1470, 746), "第一人称开镜切换演示：实体镀膜镜片 → 专属瞄准视野", font=f_card_t, fill=COL_WHITE)

    ads_hk = Image.open(os.path.join(RENDERS_DIR, "detail_ads_hk416.png")).convert("RGBA")

    draw_panel(bg, (1468, 804, 1968, 1210), fill=(11, 16, 23, 215), outline=(64, 82, 102, 170), radius=14, width=1)
    draw_panel(bg, (1992, 804, W - 74, 1210), fill=(11, 16, 23, 215), outline=(64, 82, 102, 170), radius=14, width=1)

    b_left = paste_with_shadow(bg, ads_hk, (1488, 816, 1948, 1140), shadow_offset=(0, 10), shadow_blur=14, contrast_boost=1.05)

    # Right half: Authentic in-game open-sight horizon BEHIND real EO558 housing (replacing teal lens interior with transparent scopeXPic view!)
    sim_w, sim_h = 468, 326
    yy, xx = np.mgrid[0:sim_h, 0:sim_w].astype(np.float32)
    ny = yy / sim_h
    arr = np.zeros((sim_h, sim_w, 3), dtype=np.float32)
    sky = ny < 0.52
    for c, (s0, s1, g0, g1) in enumerate([(135, 220, 70, 44), (190, 242, 146, 104), (235, 248, 56, 36)]):
        arr[:, :, c] = np.where(sky, s0 + (s1 - s0) * (ny / 0.52), g0 + (g1 - g0) * ((ny - 0.52) / 0.48))
    sim_bg = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB").convert("RGBA")

    # Cleanly punch out EO558 inner optical aperture using a crisp anti-aliased rounded box detected from glass center
    ads_trim = trim_alpha(ads_hk, pad=6)
    sc_ads = min((sim_w - 28) / ads_trim.width, (sim_h - 14) / ads_trim.height)
    nw_a, nh_a = int(ads_trim.width * sc_ads), int(ads_trim.height * sc_ads)
    ads_open = ads_trim.resize((nw_a, nh_a), Image.Resampling.LANCZOS)
    ao_np = np.array(ads_open, dtype=np.float32)
    r_ch, g_ch, b_ch, a_ch = ao_np[:, :, 0], ao_np[:, :, 1], ao_np[:, :, 2], ao_np[:, :, 3]
    is_teal = (a_ch > 80) & ((b_ch - r_ch) > 40) & ((g_ch - r_ch) > 18)
    yy_a, xx_a = np.mgrid[0:nh_a, 0:nw_a]
    in_win = (xx_a > nw_a * 0.12) & (xx_a < nw_a * 0.88) & (yy_a > nh_a * 0.10) & (yy_a < nh_a * 0.72)
    ys_w, xs_w = np.where(is_teal & in_win)
    wx0, wy0, wx1, wy1 = int(xs_w.min()), int(ys_w.min()), int(xs_w.max()), int(ys_w.max())
    # Punch crisp geometric rounded aperture inside glass bounds (eliminates jagged cyan highlights)
    punch = Image.new("L", (nw_a, nh_a), 255)
    ImageDraw.Draw(punch).rounded_rectangle((wx0 - 2, wy0 - 2, wx1 + 2, wy1 + 2), radius=24, fill=0)
    orig_alpha = ads_open.split()[3]
    new_alpha = ImageChops.multiply(orig_alpha, punch)
    ads_hollow = ads_open.copy()
    ads_hollow.putalpha(new_alpha)

    ox = (sim_w - nw_a) // 2
    oy = sim_h - nh_a
    ret_cx = (wx0 + wx1) // 2 + ox
    ret_cy = (wy0 + wy1) // 2 + oy

    # Subtle inner glass tint + optical inner frame bevel for realism
    glass_tint = Image.new("RGBA", (sim_w, sim_h), (0, 0, 0, 0))
    ImageDraw.Draw(glass_tint).rounded_rectangle(
        (ox + wx0 - 4, oy + wy0 - 4, ox + wx1 + 4, oy + wy1 + 4),
        radius=24,
        fill=(18, 42, 60, 26),
        outline=(28, 36, 48, 220),
        width=4,
    )
    sim_bg.alpha_composite(glass_tint)
    sim_bg.alpha_composite(ads_hollow, (ox, oy))
    ret_eo = Image.open(os.path.join(RETICLES_DIR, "ScopeReticle_HK416_EO558.png")).convert("RGBA")
    ret_sz = int(min(wx1 - wx0, wy1 - wy0) * 0.88)
    ret_eo = ret_eo.resize((ret_sz, ret_sz), Image.Resampling.LANCZOS)
    sim_bg.alpha_composite(ret_eo, (ret_cx - ret_sz // 2, ret_cy - ret_sz // 2))

    sim_m = Image.new("L", (sim_w, sim_h), 0)
    ImageDraw.Draw(sim_m).rounded_rectangle((4, 4, sim_w - 5, sim_h - 5), radius=14, fill=255)
    bg.paste(sim_bg, (2012, 816), sim_m)

    draw = ImageDraw.Draw(bg)
    draw.text((1540, 1158), "状态① 腰射 · 实体 AR 蓝色镀膜", font=f_call_t, fill=COL_CYAN_SOFT)
    draw.text((2050, 1158), "状态② 开镜 · 实景切换专属准星", font=f_call_t, fill=COL_EMERALD)

    return save_final(bg, "03_Show_Modular_Stance_ADS.png")


# ---------------------------------------------------------------------------
# IMAGE 4: 7-CALIBER AMMO SYSTEM (1280x640)
# ---------------------------------------------------------------------------
def build_ammo_7calibers(manifest: dict):
    bg = make_armory_bg(
        glow_centers=[
            (0.50, 0.54, 0.55, (235, 168, 45), 0.16),
            (0.25, 0.25, 0.35, (48, 175, 240), 0.14),
        ]
    )
    draw_standard_header(
        bg,
        "独立弹药体系",
        "7 大真实口径弹药箱与黄铜实弹道具",
        "高精度弹头/弹壳独立建模 · 与 8 大枪械一对一严谨适配",
    )

    ammos = manifest["ammos"]
    f_cal = font_latin(28, b"Bold Condensed")
    f_name = font_cjk(29, b"Black")
    f_comp = font_cjk(21, b"Bold")
    f_stat = font_cjk(20, b"Medium")

    # Top row: 4 cards; Bottom row: 3 wide centered cards
    gap = 26
    top_y0, top_y1 = 186, 694
    top_w = (W - 92 - gap * 3) // 4

    bot_y0, bot_y1 = 724, 1236
    bot_w = (W - 220 - gap * 2) // 3
    bot_x_start = (W - (bot_w * 3 + gap * 2)) // 2

    for idx, a in enumerate(ammos):
        if idx < 4:
            cx0 = 46 + idx * (top_w + gap)
            cy0, cy1, cw = top_y0, top_y1, top_w
        else:
            bidx = idx - 4
            cx0 = bot_x_start + bidx * (bot_w + gap)
            cy0, cy1, cw = bot_y0, bot_y1, bot_w
        cx1 = cx0 + cw

        is_heavy = a["key"] in ("AMMO_338", "AMMO_50AE", "AMMO_12G")
        acc = COL_AMBER + (205,) if is_heavy else COL_CYAN + (190,)
        draw_panel(
            bg,
            (cx0, cy0, cx1, cy1),
            fill=(17, 24, 34, 234),
            outline=(78, 72, 54, 195) if is_heavy else (50, 68, 92, 185),
            radius=18,
            width=2,
            accent_top=acc,
        )

        # Caliber tag pill
        draw_pill(
            bg,
            (cx0 + 20, cy0 + 20),
            a["caliber"].upper(),
            f_cal,
            fill=(42, 34, 16, 235) if is_heavy else (18, 46, 68, 235),
            outline=acc,
            text_col=(253, 230, 160) if is_heavy else COL_CYAN_SOFT,
            px=16,
            py=6,
            radius=9,
        )

        # Ammo 3D render
        am_img = Image.open(os.path.join(RENDERS_DIR, f"ammo_{idx + 1:02d}_{a['key']}.png")).convert("RGBA")
        paste_with_shadow(
            bg,
            am_img,
            (cx0 + 24, cy0 + 74, cx1 - 24, cy1 - 134),
            trim=True,
            shadow_offset=(0, 14),
            shadow_blur=18,
            shadow_alpha=170,
            contrast_boost=1.06,
        )

        # Text footer
        draw = ImageDraw.Draw(bg)
        draw.line([(cx0 + 20, cy1 - 122), (cx1 - 20, cy1 - 122)], fill=(48, 64, 84, 210), width=2)
        draw.text((cx0 + 22, cy1 - 110), a["name"], font=f_name, fill=COL_WHITE)
        draw.text((cx0 + 22, cy1 - 68), AMMO_COMPAT[a["key"]], font=f_comp, fill=COL_AMBER if is_heavy else COL_CYAN_SOFT)
        draw.text((cx0 + 22, cy1 - 36), f"基础威力：{a['attack_value']}   |   单组堆叠：{a['stack_max']} 发", font=f_stat, fill=COL_MUTED)

    return save_final(bg, "04_Show_Ammo_7Calibers.png")


# ---------------------------------------------------------------------------
# IMAGE 5: ASSET MANIFEST + SERIES TIER ROADMAP (1280x640)
# ---------------------------------------------------------------------------
def build_bundle_tier_roadmap(manifest: dict):
    bg = make_armory_bg(
        glow_centers=[
            (0.28, 0.50, 0.45, (48, 175, 240), 0.20),
            (0.76, 0.56, 0.42, (145, 92, 245), 0.12),
        ]
    )
    draw_standard_header(
        bg,
        "清单与系列规划",
        "完整交付一览 & 后续三阶企划",
        "标准制式 → 史诗高阶 → 传说旗舰  体系化持续更新",
    )

    # LEFT: Complete 5-count summary + crisp fanned weapon previews
    l_rect = (46, 184, 1280, 1236)
    draw_panel(bg, l_rect, fill=(16, 23, 33, 236), outline=(56, 189, 248, 175), radius=18, width=2, accent_top=COL_CYAN + (215,))
    draw = ImageDraw.Draw(bg)
    draw.text((78, 212), "本商品包含资产总览（共计 54 项主干模型与贴图）", font=font_cjk(30, b"Black"), fill=COL_WHITE)

    # 4 Big Metric KPI boxes
    kpis = [
        ("8 把",  "满配主力枪械模型", COL_CYAN),
        ("31 件", "通用可拆装配件 FBX", COL_CYAN_SOFT),
        ("8 套",  "定制真开镜准星贴图", COL_EMERALD),
        ("7 种",  "独立口径弹药道具", COL_AMBER),
    ]
    kx = 78
    kw = (1202 - 64 - 22 * 3) // 4
    for num, lbl, col in kpis:
        draw_panel(bg, (kx, 276, kx + kw, 424), fill=(22, 32, 46, 235), outline=col + (160,), radius=14, width=2)
        d = ImageDraw.Draw(bg)
        d.text((kx + 22, 294), num, font=font_cjk(52, b"Black"), fill=col)
        d.text((kx + 22, 372), lbl, font=font_cjk(21, b"Bold"), fill=COL_WHITE)
        kx += kw + 22

    # Clean 2x4 visual rack preview showing silhouettes & classes cleanly
    draw_panel(bg, (78, 452, 1248, 1202), fill=(11, 16, 24, 225), outline=(46, 64, 86, 180), radius=16, width=2)
    draw = ImageDraw.Draw(bg)
    draw.text((104, 474), "第一期 · 8 大武器实模编组阵列（全部附带 256px 道具图标）", font=font_cjk(23, b"Bold"), fill=COL_CYAN_SOFT)

    mgap_x, mgap_y = 18, 18
    mcw = (1170 - 52 - mgap_x) // 2
    mch = (750 - 76 - mgap_y * 3) // 4
    for idx, g in enumerate(manifest["guns"]):
        col_i = idx // 4
        row_i = idx % 4
        mx0 = 104 + col_i * (mcw + mgap_x)
        my0 = 524 + row_i * (mch + mgap_y)
        draw_panel(bg, (mx0, my0, mx0 + mcw, my0 + mch), fill=(19, 27, 38, 225), outline=(44, 62, 84, 180), radius=12, width=1)
        gimg = Image.open(os.path.join(RENDERS_DIR, f"gun_{idx + 1:02d}_{g['key']}_cat.png")).convert("RGBA")
        paste_with_shadow(bg, gimg, (mx0 + 12, my0 + 12, mx0 + 228, my0 + mch - 12), shadow_offset=(0, 6), shadow_blur=8, contrast_boost=1.06)
        short_cn, cls_cn, _, _, _, cal_s = GUN_SHORT[g["key"]]
        d = ImageDraw.Draw(bg)
        d.text((mx0 + 240, my0 + 26), short_cn, font=font_cjk(23, b"Black"), fill=COL_WHITE)
        slot_tag = "3槽定制配件" if g["fbx_stock"] is None else "4槽满配"
        d.text((mx0 + 240, my0 + 68), f"{cls_cn} · {cal_s} · {slot_tag}", font=font_cjk(18, b"Medium"), fill=COL_MUTED)

    # RIGHT: Clean Series Progression Roadmap (常规 -> 史诗 -> 传说)
    r_rect = (1310, 184, W - 46, 1236)
    draw_panel(bg, r_rect, fill=(16, 23, 33, 236), outline=(72, 92, 120, 165), radius=18, width=2)
    draw = ImageDraw.Draw(bg)
    draw.text((1344, 212), "系列分级规划  //  收藏与作战体系演进路线", font=font_cjk(30, b"Black"), fill=COL_WHITE)
    draw.text((1344, 254), "同一套精细骨架与配件生态  ·  按品质等级分期推出  ·  支持跨期搭配组合", font=font_cjk(21, b"Medium"), fill=COL_MUTED)

    tiers = [
        {
            "badge": "第一期 · 已上架",
            "title": "常规枪械系列（本期本商品）",
            "en": "TIER 01 // STANDARD TACTICAL ARSENAL",
            "desc": "以现代制式军警兵器为原型，硬朗黑钛/沙色/橄榄绿涂装，包含 HK416-D、AKM 泽宁特、Vector、MP5-SD6、AWM、MK14-EBR、M870、玄金沙鹰及全套 7 口径子弹。",
            "tags": ["硬核军工写实涂装", "8套全真镀膜开镜", "4槽高自由度改枪", "高性价比入门首选"],
            "fill": (18, 42, 62, 235),
            "accent": (56, 189, 248),
            "tag_bg": (16, 68, 98, 240),
            "active": True,
        },
        {
            "badge": "第二期 · 筹备中",
            "title": "史诗级枪械系列（后续拓展）",
            "en": "TIER 02 // EPIC CUSTOM SERIES",
            "desc": "在第一期制式军火库之上引入特战异形枪身、赛博脉冲冷光镀膜、特制消音模块与高阶战术双镜系统，保持完全一致的挂点规范。",
            "tags": ["进阶异形机匣", "双色荧光战术镀膜", "专属战术消音挂件"],
            "fill": (28, 22, 48, 220),
            "accent": (167, 139, 250),   # Epic Purple
            "tag_bg": (52, 34, 92, 230),
            "active": False,
        },
        {
            "badge": "第三期 · 旗舰规划",
            "title": "传说级枪械系列（终极藏品）",
            "en": "TIER 03 // LEGENDARY ARTISAN EDITION",
            "desc": "面向高人气枪战地图打造旗舰概念武装：精雕鎏金红莲机械结构、动态枪焰/能源核心材质与全息科技风光学瞄准界面。",
            "tags": ["旗舰概念精雕", "鎏金能量核心涂装", "全息科幻开镜界面"],
            "fill": (38, 26, 20, 215),
            "accent": (245, 158, 11),    # Legendary Gold
            "tag_bg": (78, 46, 14, 230),
            "active": False,
        },
    ]

    ty = 314
    th = 282
    for tr in tiers:
        acc = tr["accent"]
        draw_panel(
            bg,
            (1344, ty, W - 78, ty + th),
            fill=tr["fill"],
            outline=acc + (235 if tr["active"] else 145,),
            radius=16,
            width=3 if tr["active"] else 2,
            accent_top=acc + (220 if tr["active"] else 130,),
        )
        # Left vertical color indicator bar
        d = ImageDraw.Draw(bg)
        d.rounded_rectangle((1366, ty + 24, 1378, ty + th - 24), radius=6, fill=acc)

        rp = draw_pill(
            bg,
            (1402, ty + 22),
            tr["badge"],
            font_cjk(22, b"Black"),
            fill=tr["tag_bg"],
            outline=acc + (225,),
            text_col=(255, 255, 255) if tr["active"] else acc,
            px=18,
            py=6,
            radius=9,
        )
        d = ImageDraw.Draw(bg)
        d.text((rp[2] + 20, ty + 25), tr["title"], font=font_cjk(30, b"Black"), fill=COL_WHITE if tr["active"] else (225, 230, 240))
        d.text((1402, ty + 78), tr["en"], font=font_latin(22, b"Bold Condensed"), fill=acc)
        # Wrap concise description nicely at 36 chars
        desc = tr["desc"]
        line1, line2 = desc[:44], desc[44:]
        d.text((1402, ty + 114), line1, font=font_cjk(21, b"Medium"), fill=(220, 230, 242) if tr["active"] else (178, 188, 204))
        if line2:
            d.text((1402, ty + 148), line2, font=font_cjk(21, b"Medium"), fill=(220, 230, 242) if tr["active"] else (178, 188, 204))

        # Mini trait chips at bottom of tier card
        tx = 1402
        for tname in tr["tags"]:
            rc = draw_pill(
                bg,
                (tx, ty + 204),
                tname,
                font_cjk(19, b"Bold"),
                fill=(14, 20, 30, 220),
                outline=acc + (160,),
                text_col=acc if not tr["active"] else COL_CYAN_SOFT,
                px=14,
                py=6,
                radius=8,
            )
            tx = rc[2] + 14

        ty += th + 24

    return save_final(bg, "05_Show_Bundle_TierRoadmap.png")


def main():
    print("[COMPOSITOR] Reading ASSET_MANIFEST.json & compositing 6 commercial store graphics (1280x640)...")
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    outputs = [
        build_cover(manifest),
        build_lineup_8guns(manifest),
        build_optics_reticles(manifest),
        build_modular_stance_ads(manifest),
        build_ammo_7calibers(manifest),
        build_bundle_tier_roadmap(manifest),
    ]
    print(f"\n[DONE] Generated {len(outputs)} store assets -> {OUT_DIR}")


if __name__ == "__main__":
    main()
