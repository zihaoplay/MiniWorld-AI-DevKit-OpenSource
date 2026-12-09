# -*- coding: utf-8 -*-
r"""
迷你世界 3.0 方块多模态向量检索引擎 & 大尺寸高清图文矩阵图生成器
用法示例：
  python <REPO_ROOT>\miniworld_block_kb\query_blocks.py "粉嫩的樱花树叶" --top 6
  python <REPO_ROOT>\miniworld_block_kb\query_blocks.py "复古红砖外墙" --top 6 --out result_brick.png
  python <REPO_ROOT>\miniworld_block_kb\query_blocks.py "白色高级大理石墙面" --top 6 --cols 3
  python <REPO_ROOT>\miniworld_block_kb\query_blocks.py --image ref_wall.png --top 6
"""
import argparse
import base64
import hashlib
import io
import json
import math
import os
import struct
import time
import requests
from PIL import Image, ImageDraw, ImageFont

KB_DIR = os.path.dirname(os.path.abspath(__file__))
DB_ROOT = os.path.dirname(os.path.dirname(KB_DIR))
API_KB_CFG = os.path.join(DB_ROOT, "kb_config.json")
INDEX_JSON = os.path.join(KB_DIR, "blocks_index.json")
EMBED_BIN = os.path.join(KB_DIR, "embeddings_mm.bin")
META_JSON = os.path.join(KB_DIR, "kb_meta.json")
Q_CACHE_JSON = os.path.join(KB_DIR, "query_cache.json")
OUT_RESULT_DIR = os.path.join(KB_DIR, "search_results")
FONT_PATH = next((p for p in [r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\Dengb.ttf"] if os.path.exists(p)), "")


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


def embed_query(text: str, image_path: str, cfg: dict):
    qcache = {}
    if os.path.exists(Q_CACHE_JSON):
        try:
            qcache = json.load(open(Q_CACHE_JSON, "r", encoding="utf-8"))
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
    assert inp, "必须提供查询文本或参考图片"

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {cfg['ark_api_key']}",
    }
    r = requests.post(cfg["ark_endpoint"], headers=headers, json={"model": cfg["ark_model"], "input": inp}, timeout=15)
    r.raise_for_status()
    vec = l2_norm(r.json()["data"]["embedding"])
    qcache[key] = vec
    with open(Q_CACHE_JSON + ".tmp", "w", encoding="utf-8") as f:
        json.dump(qcache, f)
    os.replace(Q_CACHE_JSON + ".tmp", Q_CACHE_JSON)
    return vec


def load_kb():
    meta = json.load(open(META_JSON, "r", encoding="utf-8"))
    records = json.load(open(INDEX_JSON, "r", encoding="utf-8"))
    dim = meta["dim"]
    raw = open(EMBED_BIN, "rb").read()
    vecs = []
    stride = dim * 4
    for i in range(len(records)):
        vecs.append(struct.unpack_from(f"<{dim}f", raw, i * stride))
    return meta, records, vecs


def _lexical_score(query_text: str, rec: dict) -> float:
    import re
    blob = f"{rec.get('name','')} {rec.get('en','')} {rec.get('cat','')} {rec.get('tex1','')} {rec.get('input_text','')}".lower()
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


def search_blocks(query_text: str = "", image_path: str = "", top_k: int = 6, only_full: bool = False):
    import sys
    cfg = load_cfg()
    meta, records, vecs = load_kb()
    use_vec = bool(cfg.get("ark_api_key")) and len(vecs) == len(records)
    if use_vec:
        qvec = embed_query(query_text, image_path, cfg)
    else:
        print("[INFO] 未配置 ARK_API_KEY，已自动走本地块索引离线检索", file=sys.stderr)
        qvec = []

    scored = []
    for rec, v in zip(records, vecs):
        if only_full and not rec.get("fullCube"):
            continue
        sc = sum(a * b for a, b in zip(qvec, v)) if use_vec else _lexical_score(query_text, rec)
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


def render_result_matrix(results, query_label: str, out_png: str, cols: int = 3):
    """
    将检索到的 Top-X 方块渲染为超大、超高清晰度矩阵对照图！
    单张卡片尺寸 440 × 276 px，左右并排高清展示：
      - 左框 (186×164): 立体方块图标 / 官方道具图标 (放大至 124×124)
      - 右框 (186×164): 真实方块原始纹理贴图 (放大至 124×124，保留清晰像素/细节)
      - 顶部: 排名徽章 + 醒目 ID + 中文名称 + 相似度分值
      - 底部: 分类 + 英文/贴图名 + 满格/发光标签 + 真实色卡
    """
    n = len(results)
    cols = max(1, min(cols, n))
    rows = max(1, (n + cols - 1) // cols)

    card_w, card_h = 440, 276
    gap = 18
    pad_x, pad_top, pad_bot = 24, 74, 24

    W = pad_x * 2 + cols * card_w + (cols - 1) * gap
    H = pad_top + rows * card_h + (rows - 1) * gap + pad_bot

    img = Image.new("RGB", (W, H), (14, 18, 26))
    draw = ImageDraw.Draw(img)

    f_title = ImageFont.truetype(FONT_PATH, 26) if os.path.exists(FONT_PATH) else ImageFont.load_default()
    f_name  = ImageFont.truetype(FONT_PATH, 20) if os.path.exists(FONT_PATH) else ImageFont.load_default()
    f_id    = ImageFont.truetype(FONT_PATH, 18) if os.path.exists(FONT_PATH) else ImageFont.load_default()
    f_sm    = ImageFont.truetype(FONT_PATH, 14) if os.path.exists(FONT_PATH) else ImageFont.load_default()
    f_xs    = ImageFont.truetype(FONT_PATH, 12) if os.path.exists(FONT_PATH) else ImageFont.load_default()

    # 顶栏标题
    draw.rectangle([0, 0, W, 60], fill=(20, 26, 38))
    draw.line([(0, 60), (W, 60)], fill=(45, 58, 80), width=2)
    draw.text((24, 16), f"多模态方块检索 Top-{n}  |  查询：「{query_label}」", fill=(255, 240, 196), font=f_title)

    rank_colors = [
        ((245, 185, 66), (20, 24, 32)),   # #1 金
        ((196, 208, 224), (20, 24, 32)),  # #2 银
        ((212, 140, 92), (20, 24, 32)),   # #3 铜
    ]

    for idx, (score, rec) in enumerate(results):
        r, c = divmod(idx, cols)
        ox = pad_x + c * (card_w + gap)
        oy = pad_top + r * (card_h + gap)

        # 卡片底板与边框（Top1 金色高亮描边）
        border_col = (245, 185, 66) if idx == 0 else (54, 68, 92)
        draw.rounded_rectangle([ox, oy, ox + card_w, oy + card_h], radius=12, fill=(25, 32, 44), outline=border_col, width=2 if idx == 0 else 1)

        # 1) 卡片顶部：排名徽章 + ID + 名称 + 相似度分值
        rb_bg, rb_fg = rank_colors[idx] if idx < 3 else ((56, 86, 142), (240, 246, 255))
        draw.rounded_rectangle([ox + 12, oy + 10, ox + 56, oy + 38], radius=6, fill=rb_bg)
        draw.text((ox + 20, oy + 14), f"#{idx + 1}", fill=rb_fg, font=f_id)

        draw.text((ox + 66, oy + 13), f"ID:{rec['id']}", fill=(248, 200, 86), font=f_id)
        nm_x = ox + 66 + (96 if rec["id"] < 10000 else 128)
        draw.text((nm_x, oy + 12), rec["name"][:10], fill=(245, 248, 255), font=f_name)

        sc_txt = f"{score:.3f}"
        draw.rounded_rectangle([ox + card_w - 72, oy + 12, ox + card_w - 12, oy + 36], radius=5, fill=(32, 48, 72))
        draw.text((ox + card_w - 64, oy + 16), sc_txt, fill=(134, 210, 255), font=f_sm)

        # 2) 中部左右双大框：左=立体/道具图标，右=真实方块纹理贴图
        box_y1, box_y2 = oy + 48, oy + 216
        left_box  = (ox + 14, box_y1, ox + 212, box_y2)
        right_box = (ox + 228, box_y1, ox + 426, box_y2)

        for b_rect, lbl in [(left_box, "3D 立体 / 道具图标"), (right_box, "方块原始纹理贴图")]:
            _draw_checker(img, b_rect, cell=12)
            draw.rectangle(b_rect, outline=(62, 76, 102), width=1)
            # 角标小标签
            draw.rectangle([b_rect[0], b_rect[1], b_rect[0] + 126, b_rect[1] + 22], fill=(16, 22, 32))
            draw.text((b_rect[0] + 6, b_rect[1] + 4), lbl, fill=(176, 194, 220), font=f_xs)

        # 绘制左框 3D 图标 (等比放大/缩放到 116x116，与右侧大纹理图视觉平衡、清晰可见！)
        ip = rec.get("icon_path", "")
        if ip and os.path.exists(ip):
            ic = Image.open(ip).convert("RGBA")
            scale = min(116 / max(1, ic.width), 116 / max(1, ic.height))
            nw, nh = max(1, int(round(ic.width * scale))), max(1, int(round(ic.height * scale)))
            ic = ic.resize((nw, nh), Image.LANCZOS)
            ix = left_box[0] + (198 - ic.width) // 2
            iy = left_box[1] + 24 + (140 - ic.height) // 2
            img.paste(ic, (ix, iy), ic)

        # 绘制右框真实平面纹理 (最大 126x126)
        fp = rec.get("flat_tex_path", "")
        if fp and os.path.exists(fp):
            ft = Image.open(fp).convert("RGBA")
            ft = ft.resize((126, 126), Image.LANCZOS)
            fx = right_box[0] + (198 - ft.width) // 2
            fy = right_box[1] + 24 + (140 - ft.height) // 2
            img.paste(ft, (fx, fy), ft)

        # 3) 底部元数据栏（分类 + 贴图名 + 形态/发光标签 + 真实色块）
        draw.line([(ox + 12, oy + 226), (ox + card_w - 12, oy + 226)], fill=(42, 52, 72), width=1)
        tags = []
        tags.append(rec.get("cat", ""))
        tags.append("满格" if rec.get("fullCube") else "异形/家具")
        if rec.get("light", 0) > 0:
            tags.append(f"发光{rec['light']}")
        tag_str = " · ".join(t for t in tags if t)
        draw.text((ox + 14, oy + 234), tag_str, fill=(172, 192, 220), font=f_sm)

        sub_str = f"tex: {rec.get('tex1') or '-'}  ({rec.get('en') or '-'})"
        draw.text((ox + 14, oy + 253), sub_str[:38], fill=(122, 138, 165), font=f_xs)

        # 右下角小色卡
        hx = (rec.get("tint") or rec.get("farColor") or rec.get("miniColor") or "").lstrip("#")
        if len(hx) in (6, 8):
            try:
                rgb_s = hx[-6:]
                rgb = (int(rgb_s[0:2], 16), int(rgb_s[2:4], 16), int(rgb_s[4:6], 16))
                draw.rounded_rectangle([ox + card_w - 38, oy + 236, ox + card_w - 14, oy + 260], radius=4, fill=rgb, outline=(180, 190, 210))
            except Exception:
                pass

    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    img.save(out_png)
    return out_png


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("query", nargs="?", default="", help="自然语言查询（颜色/材质/风格/用途/名称）")
    parser.add_argument("--image", default="", help="可选：以图搜方块参考图片路径")
    parser.add_argument("--top", type=int, default=6, help="返回前 X 个方块")
    parser.add_argument("--cols", type=int, default=3, help="矩阵每行列数（默认3列，单卡超大超清晰）")
    parser.add_argument("--full-only", action="store_true", help="仅检索满格实体建筑方块")
    parser.add_argument("--out", default="", help="输出矩阵图片路径")
    args = parser.parse_args()

    t0 = time.time()
    meta, results = search_blocks(args.query, args.image, top_k=args.top, only_full=args.full_only)
    q_label = args.query or os.path.basename(args.image)

    print(f"=== 多模态方块检索 ({meta['mode']} 库共 {meta['count']} 块) | 查询: {q_label} | 耗时 {time.time()-t0:.2f}s ===")
    for i, (sc, rec) in enumerate(results, 1):
        print(f"  #{i}  score={sc:.4f} | ID:{rec['id']:6d} | {rec['name']:10s} | {rec['cat']} | tex={rec['tex1']}")

    if args.out:
        out_png = args.out
    else:
        safe = hashlib.md5(q_label.encode("utf-8")).hexdigest()[:8]
        out_png = os.path.join(OUT_RESULT_DIR, f"search_{safe}_top{args.top}.png")

    saved = render_result_matrix(results, q_label, out_png, cols=args.cols)
    print(f"[MATRIX] 已生成高清检索矩阵图: {saved}")


if __name__ == "__main__":
    main()
