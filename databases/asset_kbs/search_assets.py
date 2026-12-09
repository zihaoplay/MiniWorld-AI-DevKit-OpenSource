# -*- coding: utf-8 -*-
r"""
迷你世界 3.0 全生态多模态资产统一检索引擎 & 大尺寸高清可视化矩阵出图器
一键覆盖全部四大视觉资产向量库：
  - mob   : 生物多模态库（返回真实 ActorID / 3_头像ID / HP / 攻击 / 描述，可直接用于脚本生成生物！）
  - item  : 其它道具多模态库（返回真实 ItemID / 1_图标ID / 道具分类 / 堆叠 / 官方描述，可直接给玩家发道具！）
  - ui    : UI 图片资源多模态库（返回 0_/4_/5_/6_ 资源ID / 尺寸 / 九宫格 scale9，可直接用于 .uprefab 与 setTexture！）
  - block : 方块多模态库（自动无缝路由至 <REPO_ROOT>\miniworld_block_kb\query_blocks.py 双图大矩阵！）

用法示例：
  python databases/asset_kbs\search_assets.py mob "会飞的喷火黑龙或天空BOSS" --top 6
  python databases/asset_kbs\search_assets.py item "高伤害狙击枪或科幻激光枪" --top 6
  python databases/asset_kbs\search_assets.py ui "金色圆角弹窗底板" --scale9-only --top 6
  python databases/asset_kbs\search_assets.py block "现代轻奢白色大理石外墙" --top 6
"""
import argparse
import base64
import hashlib
import io
import json
import math
import os
import struct
import sys
import time
import requests
from PIL import Image, ImageDraw, ImageFont

ASSET_KB_ROOT = os.path.dirname(os.path.abspath(__file__))
DB_ROOT = os.path.dirname(ASSET_KB_ROOT)
API_KB_CFG = os.path.join(DB_ROOT, "kb_config.json")
FONT_PATH = next((p for p in [r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\Dengb.ttf"] if os.path.exists(p)), "")

KB_DIRS = {
    "mob":  os.path.join(ASSET_KB_ROOT, "mob"),
    "item": os.path.join(ASSET_KB_ROOT, "item"),
    "ui":   os.path.join(ASSET_KB_ROOT, "ui"),
}
KB_TITLES = {
    "mob":  "生物多模态检索",
    "item": "道具多模态检索",
    "ui":   "UI图片多模态检索",
}


def load_cfg():
    cfg = {
        "ark_endpoint": os.environ.get("ARK_ENDPOINT", "https://ark.cn-beijing.volces.com/api/v3/embeddings/multimodal"),
        "ark_model": os.environ.get("ARK_MODEL", "doubao-embedding-vision-251215"),
        "ark_api_key": os.environ.get("ARK_API_KEY") or os.environ.get("MINIWORLD_ARK_API_KEY", ""),
    }
    env_file = os.path.join(os.path.dirname(DB_ROOT), ".env")
    if not cfg["ark_api_key"] and os.path.exists(env_file):
        for ln in open(env_file, "r", encoding="utf-8", errors="ignore"):
            ln = ln.strip()
            if ln.startswith("ARK_API_KEY=") and not ln.endswith("here"):
                cfg["ark_api_key"] = ln.split("=", 1)[1].strip().strip("\"'")
    if os.path.exists(API_KB_CFG):
        try:
            cfg.update({k: v for k, v in json.load(open(API_KB_CFG, "r", encoding="utf-8")).items() if v})
        except Exception:
            pass
    env_key = os.environ.get("ARK_API_KEY") or os.environ.get("MINIWORLD_ARK_API_KEY")
    if env_key:
        cfg["ark_api_key"] = env_key
    return cfg


def l2_norm(vec):
    n = math.sqrt(sum(x * x for x in vec))
    return [x / n for x in vec] if n > 1e-12 else vec


def img_to_uri(path: str, size=(256, 256)) -> str:
    im = Image.open(path).convert("RGB")
    im.thumbnail(size, Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def embed_query(text: str, image_path: str, cfg: dict, qcache_path: str):
    qcache = {}
    if os.path.exists(qcache_path):
        try:
            qcache = json.load(open(qcache_path, "r", encoding="utf-8"))
        except Exception:
            qcache = {}

    img_sig = f"{image_path}:{os.path.getsize(image_path)}" if (image_path and os.path.exists(image_path)) else ""
    key = hashlib.sha256(f"{cfg['ark_model']}|{text}|{img_sig}".encode("utf-8")).hexdigest()
    if key in qcache:
        return qcache[key]

    inp = []
    if text:
        inp.append({"type": "text", "text": text})
    if image_path and os.path.exists(image_path):
        inp.append({"type": "image_url", "image_url": {"url": img_to_uri(image_path)}})
    assert inp, "必须提供查询词或参考图"

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {cfg['ark_api_key']}",
    }
    r = requests.post(cfg["ark_endpoint"], headers=headers, json={"model": cfg["ark_model"], "input": inp}, timeout=15)
    r.raise_for_status()
    vec = l2_norm(r.json()["data"]["embedding"])
    qcache[key] = vec
    with open(qcache_path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(qcache, f)
    os.replace(qcache_path + ".tmp", qcache_path)
    return vec


def _lexical_score(query_text: str, rec: dict) -> float:
    import re
    blob = f"{rec.get('name','')} {rec.get('en','')} {rec.get('cat','')} {rec.get('desc','')} {rec.get('input_text','')}".lower()
    toks = [t for t in re.split(r"[\s,，、/|]+", query_text.lower()) if t]
    if not toks:
        return 0.0
    sc = 0.0
    for t in toks:
        if t in blob:
            sc += 1.0 + (0.6 if t in str(rec.get("name", "")).lower() else 0.0)
        elif len(t) >= 2:
            sc += 0.35 * sum(1 for i in range(len(t) - 1) if t[i : i + 2] in blob)
    return sc


def search_kb(kb: str, query_text: str = "", image_path: str = "", top_k: int = 6,
              cat_filter: str = "", scale9_only: bool = False, ui_group: str = ""):
    kb_dir = KB_DIRS[kb]
    cfg = load_cfg()
    meta = json.load(open(os.path.join(kb_dir, "kb_meta.json"), "r", encoding="utf-8"))
    records = json.load(open(os.path.join(kb_dir, "items_index.json"), "r", encoding="utf-8"))
    dim = meta["dim"]
    bin_path = os.path.join(kb_dir, "embeddings_mm.bin")
    use_vec = bool(cfg.get("ark_api_key")) and os.path.exists(bin_path)
    if use_vec:
        raw = open(bin_path, "rb").read()
        qvec = embed_query(query_text, image_path, cfg, os.path.join(kb_dir, "query_cache.json"))
    else:
        print("[INFO] 未配置 ARK_API_KEY，已自动走本地资产索引离线检索", file=sys.stderr)
        raw, qvec = b"", []

    scored = []
    stride = dim * 4
    cf = cat_filter.strip().lower()
    ug = ui_group.strip().lower()
    for i, rec in enumerate(records):
        if cf and (cf not in (rec.get("cat", "") + rec.get("sub", "")).lower()):
            continue
        if scale9_only and not rec.get("scale9"):
            continue
        if ug and rec.get("uiGroup", "").lower() != ug:
            continue
        if use_vec:
            v = struct.unpack_from(f"<{dim}f", raw, i * stride)
            sc = sum(a * b for a, b in zip(qvec, v))
        else:
            sc = _lexical_score(query_text, rec)
        scored.append((sc, rec))
    scored.sort(key=lambda x: -x[0])
    return meta, scored[:top_k]


def _draw_checker(img: Image.Image, box, cell: int = 12):
    x1, y1, x2, y2 = box
    draw = ImageDraw.Draw(img)
    for yy in range(y1, y2, cell):
        for xx in range(x1, x2, cell):
            c = (38, 45, 58) if ((xx - x1) // cell + (yy - y1) // cell) % 2 == 0 else (30, 36, 47)
            draw.rectangle([xx, yy, min(x2, xx + cell - 1), min(y2, yy + cell - 1)], fill=c)


def render_asset_matrix(kb: str, results, query_label: str, out_png: str, cols: int = 3):
    """生成超大高清资产检索矩阵图（单卡 380 × 278 px，图片区 352 × 168 px，文字与ID清晰醒目）"""
    n = len(results)
    if n == 0:
        return ""
    cols = max(1, min(cols, n))
    rows = max(1, (n + cols - 1) // cols)

    card_w, card_h = 380, 278
    gap = 18
    pad_x, pad_top, pad_bot = 24, 74, 24

    W = pad_x * 2 + cols * card_w + (cols - 1) * gap
    H = pad_top + rows * card_h + (rows - 1) * gap + pad_bot

    img = Image.new("RGB", (W, H), (14, 18, 26))
    draw = ImageDraw.Draw(img)

    f_title = ImageFont.truetype(FONT_PATH, 25) if os.path.exists(FONT_PATH) else ImageFont.load_default()
    f_name  = ImageFont.truetype(FONT_PATH, 19) if os.path.exists(FONT_PATH) else ImageFont.load_default()
    f_id    = ImageFont.truetype(FONT_PATH, 17) if os.path.exists(FONT_PATH) else ImageFont.load_default()
    f_sm    = ImageFont.truetype(FONT_PATH, 14) if os.path.exists(FONT_PATH) else ImageFont.load_default()
    f_xs    = ImageFont.truetype(FONT_PATH, 12) if os.path.exists(FONT_PATH) else ImageFont.load_default()

    draw.rectangle([0, 0, W, 60], fill=(20, 26, 38))
    draw.line([(0, 60), (W, 60)], fill=(45, 58, 80), width=2)
    draw.text((24, 16), f"{KB_TITLES[kb]} Top-{n}  |  查询：「{query_label}」", fill=(255, 240, 196), font=f_title)

    rank_colors = [
        ((245, 185, 66), (20, 24, 32)),
        ((196, 208, 224), (20, 24, 32)),
        ((212, 140, 92), (20, 24, 32)),
    ]

    for idx, (score, rec) in enumerate(results):
        r, c = divmod(idx, cols)
        ox = pad_x + c * (card_w + gap)
        oy = pad_top + r * (card_h + gap)

        border_col = (245, 185, 66) if idx == 0 else (54, 68, 92)
        draw.rounded_rectangle([ox, oy, ox + card_w, oy + card_h], radius=12, fill=(25, 32, 44), outline=border_col, width=2 if idx == 0 else 1)

        # 顶栏：排名 + 核心可用ID + 分数
        rb_bg, rb_fg = rank_colors[idx] if idx < 3 else ((56, 86, 142), (240, 246, 255))
        draw.rounded_rectangle([ox + 12, oy + 10, ox + 54, oy + 36], radius=6, fill=rb_bg)
        draw.text((ox + 19, oy + 14), f"#{idx + 1}", fill=rb_fg, font=f_id)

        id_label = f"ID:{rec['id']}" if kb != "ui" else f"{rec['resId']}"
        draw.text((ox + 64, oy + 13), id_label, fill=(248, 200, 86), font=f_id)

        sc_txt = f"{score:.3f}"
        draw.rounded_rectangle([ox + card_w - 72, oy + 11, ox + card_w - 12, oy + 35], radius=5, fill=(32, 48, 72))
        draw.text((ox + card_w - 64, oy + 15), sc_txt, fill=(134, 210, 255), font=f_sm)

        # 中央超大高清展示框 (352 x 162)
        box = (ox + 14, oy + 44, ox + card_w - 14, oy + 206)
        _draw_checker(img, box, cell=12)
        draw.rectangle(box, outline=(62, 76, 102), width=1)

        # 左上角标签（九宫格/大类）
        badge = "9宫格" if rec.get("scale9") else rec.get("cat", "")[:8]
        if badge:
            bg_c = (245, 185, 66) if rec.get("scale9") else (16, 22, 32)
            fg_c = (20, 24, 32) if rec.get("scale9") else (176, 194, 220)
            draw.rectangle([box[0], box[1], box[0] + 92, box[1] + 22], fill=bg_c)
            draw.text((box[0] + 6, box[1] + 4), badge, fill=fg_c, font=f_xs)

        ip = rec.get("img_path", "")
        if ip and os.path.exists(ip):
            ic = Image.open(ip).convert("RGBA")
            max_w, max_h = 310, 138
            # 极小图标适当放大至清晰可见，大图等比缩放
            scale = min(max_w / max(1, ic.width), max_h / max(1, ic.height))
            if max(ic.width, ic.height) <= 48:
                scale = min(scale, 3.0)
            elif max(ic.width, ic.height) < 120:
                scale = min(scale, 1.5)
            else:
                scale = min(scale, 1.0)
            nw, nh = max(1, int(round(ic.width * scale))), max(1, int(round(ic.height * scale)))
            ic = ic.resize((nw, nh), Image.LANCZOS)
            ix = box[0] + ((box[2] - box[0]) - ic.width) // 2
            iy = box[1] + 16 + ((box[3] - box[1] - 16) - ic.height) // 2
            img.paste(ic, (ix, iy), ic)

        # 底部信息栏：中文名 + 核心属性/描述（自动剥离迷你世界 #cXXXXXX 颜色标签并按像素宽度截断）
        import re
        def clean_desc(s: str, max_px: int = 350) -> str:
            s = re.sub(r"#[cC][0-9a-fA-F]{6}|#[nNrR]", "", s or "").strip()
            out = ""
            for ch in s:
                cand = out + ch
                if draw.textlength(cand, font=f_xs) > max_px:
                    return out + "…"
                out = cand
            return out

        draw.text((ox + 14, oy + 214), rec.get("name", "")[:15], fill=(245, 248, 255), font=f_name)
        if kb == "mob":
            line2 = f"resId:{rec['resId']} | {rec.get('cat','')} | HP:{rec.get('hp') or '-'} ATK:{rec.get('atk') or '-'}"
            line3 = rec.get("desc") or rec.get("en") or ""
        elif kb == "item":
            line2 = f"resId:{rec['resId']} | {rec.get('cat','')} | 堆叠:{rec.get('stackMax') or '-'}"
            line3 = rec.get("desc") or ""
        else:
            s9 = f"scale9={rec['scale9']}" if rec.get("scale9") else "普通图"
            line2 = f"{rec.get('uiGroupName','')} · {rec.get('cat','')} | {rec.get('w',0)}×{rec.get('h',0)}px"
            line3 = f"{s9} | {rec.get('resName','')}"
        draw.text((ox + 14, oy + 239), clean_desc(line2, 350), fill=(168, 192, 224), font=f_xs)
        draw.text((ox + 14, oy + 256), clean_desc(line3, 350), fill=(122, 138, 165), font=f_xs)

    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    img.save(out_png)
    return out_png


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("kb", choices=["mob", "item", "ui", "block"], help="目标向量库: mob(生物) / item(道具) / ui(图片资源) / block(方块)")
    parser.add_argument("query", nargs="?", default="", help="自然语言查询（外观/用途/名称/风格）")
    parser.add_argument("--image", default="", help="可选：以图搜资产参考图")
    parser.add_argument("--top", type=int, default=6, help="返回前 X 项")
    parser.add_argument("--cols", type=int, default=3, help="矩阵列数")
    parser.add_argument("--cat", default="", help="可选：按分类关键字过滤")
    parser.add_argument("--ui-group", default="", help="仅 ui 库可用: 0_ui / 4_iconbank / 5_role / 6_skin")
    parser.add_argument("--scale9-only", action="store_true", help="仅 ui 库可用: 只搜九宫格底板/按钮")
    parser.add_argument("--out", default="", help="输出矩阵 PNG 路径")
    args = parser.parse_args()

    if args.kb == "block":
        sys.path.insert(0, os.path.join(ASSET_KB_ROOT, "block"))
        import query_blocks as qb
        meta, results = qb.search_blocks(args.query, args.image, top_k=args.top)
        q_label = args.query or os.path.basename(args.image)
        for i, (sc, r) in enumerate(results, 1):
            print(f"  #{i} {sc:.4f} | ID:{r['id']:6d} | {r['name']} | {r['cat']} | tex={r['tex1']}")
        out_p = args.out or os.path.join(ASSET_KB_ROOT, "block", "search_results", f"blk_{hashlib.md5(q_label.encode()).hexdigest()[:8]}_top{args.top}.png")
        qb.render_result_matrix(results, q_label, out_p, cols=args.cols)
        print(f"[MATRIX] {out_p}")
        return

    t0 = time.time()
    meta, results = search_kb(args.kb, args.query, args.image, top_k=args.top,
                              cat_filter=args.cat, scale9_only=args.scale9_only, ui_group=args.ui_group)
    q_label = args.query or os.path.basename(args.image)
    print(f"=== {KB_TITLES[args.kb]} (库共 {meta['count']} 项) | 查询: 「{q_label}」 | {time.time()-t0:.2f}s ===")
    for i, (sc, r) in enumerate(results, 1):
        if args.kb == "mob":
            print(f"  #{i} {sc:.4f} | ActorID:{r['id']:5d} | resId:{r['resId']:8s} | {r['name']:12s} | {r['cat']:6s} | HP:{r['hp'] or '-':5s} ATK:{r['atk'] or '-':4s} | {r['desc'][:35]}")
        elif args.kb == "item":
            print(f"  #{i} {sc:.4f} | ItemID:{r['id']:6d} | resId:{r['resId']:9s} | {r['name']:14s} | {r['cat']:8s} | {r['desc'][:40]}")
        else:
            s9 = f"scale9={r['scale9']}" if r.get("scale9") else ""
            print(f"  #{i} {sc:.4f} | resId:{r['resId']:10s} | {r['name']:16s} | {r['uiGroupName']}/{r['cat']} | {r['w']}x{r['h']} {s9}")

    out_dir = os.path.join(KB_DIRS[args.kb], "search_results")
    os.makedirs(out_dir, exist_ok=True)
    out_p = args.out or os.path.join(out_dir, f"{args.kb}_{hashlib.md5(q_label.encode()).hexdigest()[:8]}_top{args.top}.png")
    saved = render_asset_matrix(args.kb, results, q_label, out_p, cols=args.cols)
    print(f"[MATRIX] 已生成高清检索矩阵图: {saved}")


if __name__ == "__main__":
    main()
