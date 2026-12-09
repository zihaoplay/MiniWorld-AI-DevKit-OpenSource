# -*- coding: utf-8 -*-
"""
Generate 8 bespoke 512x512 RGBA optical reticle textures (scopeXPic) for
Mini World 3.0's Sight.hlsli ADS material shader across all 8 guns in TacticalArsenal_Pro.

Design invariants verified from reverse-engineering Sight.hlsli (dx_res.pkg) + official AWP:
  1. Screen-space centered projection: uv_y = centered_y * _SetScale + 0.5, aspect-corrected X.
  2. Output alpha (o0.w = tex.a) directly controls lens glass tint & reticle opacity in ADS!
  3. Magnified scopes (AWM 8x, MK14 ACOG 4x) use a smooth radial optical vignette fading
     before the UV [0,1] border so clamping seamlessly merges into the black inner tube wall.
  4. Reflex / Holo optics (EO558, PK06, RMR, T2, SRS, GoldRMR) keep a uniform crystal-clear
     AR glass border tint (no opaque box border) so edge clamping never draws streak lines.
  5. Rendered at 4x supersampling (2048x2048) with LANCZOS downsampling to 512x512 RGBA.
"""
from __future__ import annotations

import math
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = PROJECT_ROOT / "05_icons_2d" / "reticles"
PREVIEW_PATH = PROJECT_ROOT / "05_icons_2d" / "reticles_preview_sheet.png"

SIZE = 512
SS = 4
HI = SIZE * SS  # 2048
C = HI // 2     # 1024


def load_font(px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for cand in [
        r"C:\Windows\Fonts\consolab.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
    ]:
        if Path(cand).exists():
            return ImageFont.truetype(cand, px)
    return ImageFont.load_default()


def make_glass_base(
    center_rgb: tuple[int, int, int],
    center_alpha: float,
    edge_rgb: tuple[int, int, int],
    edge_alpha: float,
    vignette_start: float | None = None,
    vignette_end: float = 0.47,
    sheen_strength: float = 0.03,
) -> Image.Image:
    """Create a 512x512 float-smooth optical lens RGBA base (computed directly at 512x512 then upscaled or composited)."""
    y, x = np.mgrid[0:SIZE, 0:SIZE].astype(np.float32)
    nx = (x + 0.5) / SIZE - 0.5
    ny = (y + 0.5) / SIZE - 0.5
    r = np.sqrt(nx * nx + ny * ny)

    if vignette_start is not None:
        # Smooth Hermite step from vignette_start to vignette_end (always clamped flat near border r > vignette_end!)
        t = np.clip((r - vignette_start) / max(1e-5, vignette_end - vignette_start), 0.0, 1.0)
        s = t * t * (3.0 - 2.0 * t)
    else:
        # Very mild gentle radial darkening even on open optics, completely flat before r=0.42
        t = np.clip((r - 0.15) / 0.27, 0.0, 1.0)
        s = t * t * (3.0 - 2.0 * t)

    rgba = np.zeros((SIZE, SIZE, 4), dtype=np.float32)
    for ch in range(3):
        rgba[:, :, ch] = center_rgb[ch] * (1.0 - s) + edge_rgb[ch] * s
    rgba[:, :, 3] = (center_alpha * (1.0 - s) + edge_alpha * s) * 255.0

    # Subtle diagonal optical AR lens highlight confined strictly inside r < 0.34 (zero border clamp artifact!)
    if sheen_strength > 0:
        d_band = np.exp(-((nx * 0.72 + ny * 0.69 + 0.09) / 0.09) ** 2)
        mask_r = np.clip(1.0 - np.clip((r - 0.18) / 0.16, 0.0, 1.0), 0.0, 1.0)
        sheen = d_band * mask_r * sheen_strength
        for ch in range(3):
            rgba[:, :, ch] = np.clip(rgba[:, :, ch] + sheen * 255.0, 0, 255)
        rgba[:, :, 3] = np.clip(rgba[:, :, 3] + sheen * 110.0, 0, 255)

    return Image.fromarray(np.clip(rgba, 0, 255).astype(np.uint8), "RGBA")


def glow_composite(base_512: Image.Image, hi_reticle: Image.Image, glow_radius_hi: int = 10, glow_alpha: float = 0.55) -> Image.Image:
    """Apply subtle luminous bloom + razor-crisp supersampled reticle over glass base."""
    glow = hi_reticle.filter(ImageFilter.GaussianBlur(radius=glow_radius_hi))
    gr = np.array(glow, dtype=np.float32)
    gr[:, :, 3] *= glow_alpha
    glow_im = Image.fromarray(np.clip(gr, 0, 255).astype(np.uint8), "RGBA").resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    crisp = hi_reticle.resize((SIZE, SIZE), Image.Resampling.LANCZOS)

    out = base_512.convert("RGBA")
    out = Image.alpha_composite(out, glow_im)
    out = Image.alpha_composite(out, crisp)
    return out


def line(d: ImageDraw.ImageDraw, x0: float, y0: float, x1: float, y1: float, col: tuple, w: int):
    d.line([(round(x0), round(y0)), (round(x1), round(y1))], fill=col, width=w)


def circle(d: ImageDraw.ImageDraw, cx: float, cy: float, r: float, outline=None, fill=None, w: int = 1):
    d.ellipse([round(cx - r), round(cy - r), round(cx + r), round(cy + r)], outline=outline, fill=fill, width=w)


# ---------------------------------------------------------------------------
# 1. AWM 8x: Nightforce FFP Mil-Dot + BDC (2, 4, 6, 8, 10) + illuminated red center dot
# ---------------------------------------------------------------------------
def build_awm_8x() -> Image.Image:
    base = make_glass_base(
        center_rgb=(176, 198, 154), center_alpha=0.13,
        edge_rgb=(8, 12, 9), edge_alpha=0.92,
        vignette_start=0.36, vignette_end=0.475, sheen_strength=0.025,
    )
    hi = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    blk = (12, 14, 12, 248)
    fnt = load_font(38)

    # Outer duplex heavy stadia posts (stop well inside dark vignette ring r=900px = 0.44*HI)
    r_max = 900
    r_thin = 430
    w_heavy = 15
    w_hair = 5
    # Left & Right heavy bars + inner thin mil-hash axis
    line(d, C - r_max, C, C - r_thin, C, blk, w_heavy)
    line(d, C + r_thin, C, C + r_max, C, blk, w_heavy)
    line(d, C - r_thin, C, C - 18, C, blk, w_hair)
    line(d, C + 18, C, C + r_thin, C, blk, w_hair)

    # Upper & Lower vertical stadia (clear thin top, heavy lower base post past stadia)
    line(d, C, C - r_max, C, C - 400, blk, w_heavy)
    line(d, C, C - 400, C, C - 18, blk, w_hair)
    line(d, C, C + 18, C, C + 680, blk, w_hair)
    line(d, C, C + 680, C, C + r_max, blk, w_heavy)

    # Horizontal windage Mil ticks & hollow mildots
    for i in range(1, 6):
        dx = i * 76
        tk = 18 if i % 2 == 0 else 11
        line(d, C - dx, C - tk, C - dx, C + tk, blk, 4)
        line(d, C + dx, C - tk, C + dx, C + tk, blk, 4)
        if i % 2 == 0:
            circle(d, C - dx, C, 8, fill=blk)
            circle(d, C + dx, C, 8, fill=blk)

    # Upper vertical elevation ticks (2 mil up)
    for i in range(1, 5):
        dy = i * 72
        tk = 16 if i % 2 == 0 else 10
        line(d, C - tk, C - dy, C + tk, C - dy, blk, 4)

    # Lower BDC wind-corrected stadia ladder + range numbers (2, 4, 6, 8, 10)
    bdc_rows = [
        (1,  125,  72, "2"),
        (2,  215, 118, None),
        (3,  305, 165, "4"),
        (4,  395, 212, None),
        (5,  485, 258, "6"),
        (6,  575, 305, "8"),
        (7,  660, 348, "10"),
    ]
    for _, dy, hw, lbl in bdc_rows:
        y_pos = C + dy
        line(d, C - hw, y_pos, C + hw, y_pos, blk, 5)
        # sub-dots along BDC bar for moving lead estimation
        for sx in (-0.5, 0.5):
            circle(d, C + hw * sx, y_pos, 7, fill=blk)
        if lbl:
            bbox = d.textbbox((0, 0), lbl, font=fnt)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            d.text((C - hw - tw - 16, y_pos - th // 2 - 4), lbl, fill=blk, font=fnt)

    # Micro illuminated crimson aiming dot at exact optical center (C, C)
    hi_glow = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    dg = ImageDraw.Draw(hi_glow)
    circle(dg, C, C, 12, fill=(255, 38, 38, 255))
    circle(d, C, C, 9, fill=(255, 90, 70, 255))

    out = glow_composite(base, hi, glow_radius_hi=4, glow_alpha=0.20)
    # composite subtle crimson glow center
    g_red = hi_glow.filter(ImageFilter.GaussianBlur(radius=14)).resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    c_red = hi_glow.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    out = Image.alpha_composite(out, g_red)
    out = Image.alpha_composite(out, c_red)
    return out


# ---------------------------------------------------------------------------
# 2. MK14 EBR ACOG 4x32: Trijicon TA31 glowing red Chevron (^) + black BDC 4/6/8
# ---------------------------------------------------------------------------
def build_mk14_acog4x() -> Image.Image:
    base = make_glass_base(
        center_rgb=(150, 205, 195), center_alpha=0.13,
        edge_rgb=(8, 14, 16), edge_alpha=0.88,
        vignette_start=0.37, vignette_end=0.475, sheen_strength=0.03,
    )
    hi_blk = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    db = ImageDraw.Draw(hi_blk)
    blk = (12, 14, 16, 245)
    fnt = load_font(40)

    # Crisp black BDC post below chevron apex + range ladder 4, 6, 8
    line(db, C, C + 55, C, C + 740, blk, 7)
    for dy, hw, lbl in [(190, 125, "4"), (360, 92, "6"), (540, 68, "8")]:
        line(db, C - hw, C + dy, C + hw, C + dy, blk, 6)
        bbox = db.textbbox((0, 0), lbl, font=fnt)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        db.text((C + hw + 18, C + dy - th // 2 - 4), lbl, fill=blk, font=fnt)
    # Horizontal outer stadia ticks
    line(db, C - 760, C, C - 320, C, blk, 8)
    line(db, C + 320, C, C + 760, C, blk, 8)
    for dx in (320, 440, 560):
        line(db, C - dx, C - 16, C - dx, C + 16, blk, 5)
        line(db, C + dx, C - 16, C + dx, C + 16, blk, 5)

    # Glowing fiber-optic Red-Orange TA31 Chevron (^) whose razor tip sits RIGHT at (C, C)!
    hi_red = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    dr = ImageDraw.Draw(hi_red)
    chev_col = (255, 58, 28, 255)
    chev_core = (255, 195, 120, 255)
    arm_w = 78
    arm_h = 78
    poly_outer = [
        (C, C - 4),
        (C + arm_w, C + arm_h),
        (C + arm_w - 22, C + arm_h + 16),
        (C, C + 22),
        (C - arm_w + 22, C + arm_h + 16),
        (C - arm_w, C + arm_h),
    ]
    dr.polygon(poly_outer, fill=chev_col)
    # Subtle hot inner edge inside chevron tip
    line(dr, C - arm_w + 10, C + arm_h + 6, C, C + 7, chev_core, 7)
    line(dr, C, C + 7, C + arm_w - 10, C + arm_h + 6, chev_core, 7)

    out = Image.alpha_composite(base, hi_blk.resize((SIZE, SIZE), Image.Resampling.LANCZOS))
    return glow_composite(out, hi_red, glow_radius_hi=16, glow_alpha=0.72)


# ---------------------------------------------------------------------------
# 3. HK416 EO558: EOTech 68-MOA Segmented Holo Circle + 1-MOA Crimson Center Dot
# ---------------------------------------------------------------------------
def build_hk416_eo558() -> Image.Image:
    # Ultra-clean cool sapphire AR glass tint (alpha=0.10..0.13) -> ZERO border vignette!
    base = make_glass_base(
        center_rgb=(110, 195, 245), center_alpha=0.10,
        edge_rgb=(95, 175, 230), edge_alpha=0.13,
        vignette_start=None, sheen_strength=0.035,
    )
    hi = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    red = (255, 36, 36, 255)
    core = (255, 185, 150, 255)

    r_ring = 350
    w_ring = 16
    # 4 smooth arc quadrants leaving crisp cardinal gaps at 0, 90, 180, 270 deg
    for q in range(4):
        deg0 = q * 90 + 13
        deg1 = (q + 1) * 90 - 13
        pts = []
        for s in range(36):
            a = math.radians(deg0 + (deg1 - deg0) * (s / 35))
            pts.append((C + math.cos(a) * r_ring, C + math.sin(a) * r_ring))
        d.line(pts, fill=red, width=w_ring, joint="curve")

    # 4 iconic inward-pointing EOTech tick bars at N/S/E/W
    for ang_deg in (0, 90, 180, 270):
        a = math.radians(ang_deg)
        ca, sa = math.cos(a), math.sin(a)
        line(d, C + ca * (r_ring - 58), C + sa * (r_ring - 58), C + ca * (r_ring + 58), C + sa * (r_ring + 58), red, 16)

    # Razor-sharp 1-MOA center aiming dot + EXPS3-2 secondary holdover dot slightly below
    circle(d, C, C, 22, fill=red)
    circle(d, C, C, 10, fill=core)
    circle(d, C, C + 125, 12, fill=(255, 48, 48, 220))

    return glow_composite(base, hi, glow_radius_hi=18, glow_alpha=0.65)


# ---------------------------------------------------------------------------
# 4. AKM Zenitco PK-06: Russian T-Bracket Wedge + Emerald/Crimson Crisp Dot
# ---------------------------------------------------------------------------
def build_akm_pk06() -> Image.Image:
    base = make_glass_base(
        center_rgb=(115, 210, 180), center_alpha=0.11,
        edge_rgb=(95, 185, 155), edge_alpha=0.14,
        vignette_start=None, sheen_strength=0.035,
    )
    hi = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    # Vibrant crimson-amber tactical dot + emerald-cyan outer T-bars (distinct high-contrast!)
    grn = (48, 255, 120, 245)
    red = (255, 45, 35, 255)
    core = (255, 225, 160, 255)

    # Tapered Russian T-bracket stadia bars (Left, Right, Bottom vertical)
    for sx in (-1, 1):
        d.polygon([(C + sx * 145, C - 5), (C + sx * 365, C - 13), (C + sx * 365, C + 13), (C + sx * 145, C + 5)], fill=grn)
    d.polygon([(C - 5, C + 135), (C + 5, C + 135), (C + 14, C + 365), (C - 14, C + 365)], fill=grn)
    # Upper delicate range bracket arc ticks
    for sx in (-1, 1):
        line(d, C + sx * 195, C - 195, C + sx * 245, C - 195, grn, 9)
        line(d, C + sx * 195, C - 195, C + sx * 195, C - 145, grn, 9)

    # Crisp Russian center chevron-dot at exact (C, C)
    circle(d, C, C, 24, fill=red)
    circle(d, C, C, 11, fill=core)

    return glow_composite(base, hi, glow_radius_hi=16, glow_alpha=0.60)


# ---------------------------------------------------------------------------
# 5. MP5SD Aimpoint T-2: 2-MOA Crisp Red Dot + Micro Tube Ghost Ticks
# ---------------------------------------------------------------------------
def build_mp5sd_t2() -> Image.Image:
    base = make_glass_base(
        center_rgb=(110, 182, 238), center_alpha=0.11,
        edge_rgb=(42, 85, 132), edge_alpha=0.22,
        vignette_start=0.36, vignette_end=0.47, sheen_strength=0.03,
    )
    hi = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    red = (255, 32, 32, 255)
    core = (255, 210, 185, 255)
    ghost = (255, 65, 65, 195)

    # Ultra-clean fast-snap micro cross ticks well away from center dot
    for r0, r1 in [(185, 285)]:
        line(d, C - r1, C, C - r0, C, ghost, 9)
        line(d, C + r0, C, C + r1, C, ghost, 9)
        line(d, C, C - r1, C, C - r0, ghost, 9)
        line(d, C, C + r0, C, C + r1, ghost, 9)

    # Faint thin Aimpoint precision outer ghost ring
    circle(d, C, C, 315, outline=(255, 55, 55, 120), w=6)

    # Classic blazing 2-MOA Aimpoint Micro T-2 red dot
    circle(d, C, C, 32, fill=red)
    circle(d, C, C, 14, fill=core)

    return glow_composite(base, hi, glow_radius_hi=18, glow_alpha=0.68)


# ---------------------------------------------------------------------------
# 6. Vector .45 Trijicon RMR: Luminous Amber-Gold Delta Triangle + Flanking Micro Ticks
# ---------------------------------------------------------------------------
def build_vector_rmr() -> Image.Image:
    base = make_glass_base(
        center_rgb=(135, 208, 235), center_alpha=0.10,
        edge_rgb=(120, 185, 210), edge_alpha=0.12,
        vignette_start=None, sheen_strength=0.035,
    )
    hi = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    amb = (255, 145, 20, 255)
    core = (255, 240, 145, 255)
    tk = (255, 165, 40, 210)

    # Crisp hollow RMR dual-illumination delta chevron + razor center dot at (C, C)
    tri_r = 68
    d.polygon([
        (C, C - tri_r),
        (C + int(tri_r * 0.94), C + int(tri_r * 0.72)),
        (C - int(tri_r * 0.94), C + int(tri_r * 0.72)),
    ], outline=amb, width=14)
    # Bright glowing center aiming dot right inside delta
    circle(d, C, C + 6, 20, fill=(255, 62, 20, 255))
    circle(d, C, C + 6, 9, fill=core)

    # Clean short horizontal flank ticks for level alignment
    line(d, C - 320, C, C - 175, C, tk, 10)
    line(d, C + 175, C, C + 320, C, tk, 10)

    return glow_composite(base, hi, glow_radius_hi=18, glow_alpha=0.65)


# ---------------------------------------------------------------------------
# 7. M870 Breacher Trijicon SRS: Wide CQB Crimson-Coral Twin Arc Brackets + Center Slug Dot
# ---------------------------------------------------------------------------
def build_m870_srs() -> Image.Image:
    base = make_glass_base(
        center_rgb=(112, 192, 240), center_alpha=0.10,
        edge_rgb=(98, 176, 224), edge_alpha=0.13,
        vignette_start=None, sheen_strength=0.035,
    )
    hi = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    red = (255, 52, 34, 250)
    amber = (255, 165, 55, 220)
    core = (255, 235, 185, 255)

    # Classic wide open CQB dual-parenthesis spread arcs (left & right) + crisp horizontal flank ticks
    r_arc = 330
    for deg0, deg1 in [(-52, 52), (128, 232)]:
        pts = []
        for s in range(36):
            a = math.radians(deg0 + (deg1 - deg0) * (s / 35))
            pts.append((C + math.cos(a) * r_arc, C + math.sin(a) * r_arc))
        d.line(pts, fill=red, width=15, joint="curve")

    # Crisp amber horizontal shotgun gauge bracket bars & top/bottom subtle center ticks
    line(d, C - 400, C, C - 220, C, amber, 12)
    line(d, C + 220, C, C + 400, C, amber, 12)
    line(d, C, C + 170, C, C + 280, amber, 11)
    line(d, C, C - 260, C, C - 175, amber, 11)

    # Blazing crimson slug/buckshot center aiming dot
    circle(d, C, C, 32, fill=red)
    circle(d, C, C, 14, fill=core)

    return glow_composite(base, hi, glow_radius_hi=16, glow_alpha=0.62)


# ---------------------------------------------------------------------------
# 8. Deagle .50 Satin-Gold RMR: Gold Tactical Bracket Ticks + Blazing Ruby Red Dot
# ---------------------------------------------------------------------------
def build_deagle_gold_rmr() -> Image.Image:
    base = make_glass_base(
        center_rgb=(175, 210, 230), center_alpha=0.10,
        edge_rgb=(160, 188, 208), edge_alpha=0.12,
        vignette_start=None, sheen_strength=0.035,
    )
    hi = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    gold = (255, 208, 60, 240)
    ruby = (255, 28, 42, 255)
    core = (255, 225, 210, 255)

    # Luxurious satin-gold geometric corner diamond brackets framing the dot
    r_brk = 260
    for sx in (-1, 1):
        line(d, C + sx * 165, C, C + sx * 310, C, gold, 10)
        line(d, C + sx * 155, C - 28, C + sx * 155, C + 28, gold, 9)
    line(d, C, C + 155, C, C + 285, gold, 10)
    line(d, C - 28, C + 155, C + 28, C + 155, gold, 9)
    line(d, C, C - 285, C, C - 175, gold, 10)

    # Subtle gold octagonal framing ring
    oct_pts = []
    for k in range(9):
        a = math.radians(k * 45 + 22.5)
        oct_pts.append((C + math.cos(a) * r_brk, C + math.sin(a) * r_brk))
    d.line(oct_pts, fill=(255, 208, 60, 110), width=7, joint="curve")

    # Crisp ruby-red 3.25-MOA center aiming dot
    circle(d, C, C, 38, fill=ruby)
    circle(d, C, C, 17, fill=core)

    return glow_composite(base, hi, glow_radius_hi=18, glow_alpha=0.70)


RETICLE_BUILDERS = [
    ("ScopeReticle_AWM_8x.png",        "SR_AWM (8x FFP Mil-Dot)",       build_awm_8x),
    ("ScopeReticle_MK14_ACOG4x.png",   "DMR_MK14 (ACOG 4x Chevron)",    build_mk14_acog4x),
    ("ScopeReticle_HK416_EO558.png",   "AR_HK416 (EO558 68-MOA Holo)",   build_hk416_eo558),
    ("ScopeReticle_AKM_PK06.png",      "AR_AKM (PK-06 T-Bracket)",      build_akm_pk06),
    ("ScopeReticle_MP5SD_T2.png",      "SMG_MP5SD (T-2 2-MOA RedDot)",   build_mp5sd_t2),
    ("ScopeReticle_Vector_RMR.png",    "SMG_Vector (RMR Amber Delta)",  build_vector_rmr),
    ("ScopeReticle_M870_SRS.png",      "SG_M870 (SRS Shotgun Circle)",  build_m870_srs),
    ("ScopeReticle_Deagle_GoldRMR.png","HG_Deagle (GoldRMR RubyDot)",   build_deagle_gold_rmr),
]


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PREVIEW_PATH.parent.mkdir(parents=True, exist_ok=True)

    # Create visual inspection contact sheet over realistic daylight sky + grass horizon!
    cols, rows = 4, 2
    cell = 512
    pad = 24
    lbl_h = 44
    sheet = Image.new("RGBA", (cols * (cell + pad) + pad, rows * (cell + pad + lbl_h) + pad), (24, 28, 34, 255))
    sd = ImageDraw.Draw(sheet)
    fnt = load_font(22)

    # Reusable realistic Mini World sky+grass horizon background per cell
    bg_cell = Image.new("RGBA", (cell, cell), (185, 226, 248, 255))
    bgd = ImageDraw.Draw(bg_cell)
    bgd.rectangle([0, cell // 2, cell, cell], fill=(64, 152, 32, 255))
    # distant target silhouette post near center
    bgd.rectangle([cell // 2 - 14, cell // 2 - 42, cell // 2 + 14, cell // 2], fill=(45, 52, 58, 255))

    for idx, (fname, title, fn) in enumerate(RETICLE_BUILDERS):
        im = fn()
        outp = OUT_DIR / fname
        im.save(outp, "PNG")

        arr = np.array(im)
        c_rgba = arr[256, 256].tolist()
        e_rgba = arr[0, 0].tolist()
        print(f"  [OK] {fname:<34s} center={c_rgba} corner={e_rgba} alpha_range=[{arr[:,:,3].min()}, {arr[:,:,3].max()}]")

        r_idx = idx // cols
        c_idx = idx % cols
        x0 = pad + c_idx * (cell + pad)
        y0 = pad + r_idx * (cell + pad + lbl_h)
        comp = Image.alpha_composite(bg_cell, im)
        sheet.paste(comp, (x0, y0))
        sd.rectangle([x0, y0, x0 + cell - 1, y0 + cell - 1], outline=(90, 105, 125, 255), width=2)
        sd.text((x0 + 6, y0 + cell + 8), title, fill=(235, 240, 248, 255), font=fnt)

    sheet.convert("RGB").save(PREVIEW_PATH, "PNG")
    print(f"\nSaved preview sheet: {PREVIEW_PATH}")


if __name__ == "__main__":
    main()
