# -*- coding: utf-8 -*-
r"""
迷你世界 3.0 方块多模态向量知识库构建器
核心能力：
  将每个方块的「方块名称+元数据文本」+「3D 立体/道具图标」+「真实着色平面纹理」三路联合输入
  火山方舟多模态向量模型 doubao-embedding-vision-251215（2048维），建立图文融合向量库！
  - 支持 `--pilot` 先向量化精选 30 个代表性方块（含名称与外观反差测试块）进行效果验证
  - 支持 `--all` 并发全量向量化全部 3,414 个官方方块（自动复用 embed_cache.json，断点续跑零浪费）

目录结构: <REPO_ROOT>\miniworld_block_kb\
  - flat_textures/     : 已按官方 FarTerrainColor 精确着色的方块平面纹理图（与原始输入一致）
  - blocks_index.json  : 已入库方块的原始输入记录（文本描述 + 图标路径 + 纹理路径 + 全部属性）
  - embeddings_mm.bin  : 归一化 float32 2048维多模态向量矩阵
  - embed_cache.json   : 按内容指纹缓存的向量（支持增量/全量无缝复用）
"""
import argparse
import base64
import concurrent.futures
import hashlib
import io
import json
import math
import os
import struct
import time
import requests
from PIL import Image, ImageChops

KB_DIR = os.path.dirname(os.path.abspath(__file__))
DB_ROOT = os.path.dirname(os.path.dirname(KB_DIR))
REPO_ROOT = os.path.dirname(DB_ROOT)
TEX_LIB_DIR = os.environ.get("MINIWORLD_BLOCK_TEXTURES_DIR", os.path.join(REPO_ROOT, "local_assets", "block_textures"))
CATALOG_JSON = os.path.join(TEX_LIB_DIR, "blocks_catalog.json")
API_KB_CFG = os.path.join(DB_ROOT, "kb_config.json")

FLAT_TEX_DIR = os.path.join(KB_DIR, "flat_textures")
INDEX_JSON = os.path.join(KB_DIR, "blocks_index.json")
EMBED_BIN = os.path.join(KB_DIR, "embeddings_mm.bin")
CACHE_JSON = os.path.join(KB_DIR, "embed_cache.json")
META_JSON = os.path.join(KB_DIR, "kb_meta.json")

# 精选 30 个首批验证方块（刻意涵盖建筑核心大类 + 名称与视觉反差陷阱！）
PILOT_BLOCK_IDS = [
    # 1) 树叶/花卉/自然（名称陷阱：218樱桃木树叶实为绿叶 vs 255桃花树叶实为粉嫩樱花！）
    255, 218, 220, 221, 100, 3, 250, 313,
    # 2) 墙体/砖石（名称陷阱：547水泥砖块实为红砖 vs 501精制石砖为灰石砖！）
    547, 501, 412, 413, 426, 160006, 160008, 983,
    # 3) 彩色水泥家族（全共享 cement_normal，强检验真实着色视觉区分能力！）
    667, 670, 671, 673, 674, 681, 682,
    # 4) 木材地板/玻璃/照明/金属/家具
    206, 208, 211, 418, 632, 550, 526, 1144,
]


def load_cfg():
    with open(API_KB_CFG, "r", encoding="utf-8") as f:
        return json.load(f)


def parse_hex(s: str):
    s = (s or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), None)
        except ValueError:
            return None
    if len(s) == 8:
        try:
            return (int(s[2:4], 16), int(s[4:6], 16), int(s[6:8], 16), int(s[0:2], 16))
        except ValueError:
            return None
    return None


def tint_tex(im: Image.Image, rgb, alpha_ov=None) -> Image.Image:
    im = im.convert("RGBA")
    r, g, b, a = im.split()
    t = ImageChops.multiply(Image.merge("RGB", (r, g, b)), Image.new("RGB", im.size, rgb))
    if alpha_ov is not None:
        a = a.point(lambda p: int(p * alpha_ov / 255))
    return Image.merge("RGBA", (*t.split(), a))


def resolve_abs_path(rel_path: str) -> str:
    if not rel_path:
        return ""
    if os.path.isabs(rel_path):
        return rel_path
    return os.path.normpath(os.path.join(TEX_LIB_DIR, rel_path))


def prepare_tinted_flat_texture(b: dict) -> str:
    """生成并缓存该方块在游戏里真实着色后的平面纹理图（用于送入多模态模型 + 检索矩阵高清展示）"""
    os.makedirs(FLAT_TEX_DIR, exist_ok=True)
    bid = int(b["id"])
    out_path = os.path.join(FLAT_TEX_DIR, f"flat_{bid}.png")
    if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
        return out_path

    top_abs = resolve_abs_path(b.get("topTex", ""))
    side_abs = resolve_abs_path(b.get("sideTex", "")) or top_abs
    if not top_abs or not os.path.exists(top_abs):
        # 兜底：使用官方道具图标或纯色 FarTerrainColor
        if b.get("preview"):
            p_abs = resolve_abs_path(b["preview"])
            if os.path.exists(p_abs):
                Image.open(p_abs).convert("RGBA").resize((128, 128), Image.LANCZOS).save(out_path)
                return out_path
        col = parse_hex(b.get("farColor") or b.get("miniColor") or "999999") or (153, 153, 153, 255)
        Image.new("RGBA", (128, 128), (*col[:3], 255)).save(out_path)
        return out_path

    top_im = Image.open(top_abs).convert("RGBA")
    side_im = Image.open(side_abs).convert("RGBA") if (side_abs and os.path.exists(side_abs)) else top_im

    btype = (b.get("type") or "").lower()
    tint = parse_hex(b.get("tint") or "")
    alpha_ov = 190 if btype in ("stillfluidwater", "fluidwater") else (135 if btype in ("glass", "glasspane") else None)

    if tint is not None:
        if btype in ("grayleaf", "grayleaffast"):
            pxs = [p for p in top_im.get_flattened_data() if p[3] > 64] if hasattr(top_im, "get_flattened_data") else [p for p in top_im.getdata() if p[3] > 64]
            avg_sat = (sum(max(p[:3]) - min(p[:3]) for p in pxs) / len(pxs)) if pxs else 0
            if avg_sat < 28:
                top_im = tint_tex(top_im, tint[:3], alpha_ov)
                side_im = tint_tex(side_im, tint[:3], alpha_ov)
        elif btype == "grass":
            top_im = tint_tex(top_im, tint[:3], None)
        else:
            top_im = tint_tex(top_im, tint[:3], alpha_ov)
            side_im = tint_tex(side_im, tint[:3], alpha_ov)
    elif alpha_ov is not None:
        top_im = tint_tex(top_im, (255, 255, 255), alpha_ov)
        side_im = tint_tex(side_im, (255, 255, 255), alpha_ov)

    # 若顶面与侧面纹理不同（如草块/原木），拼接为左右双拼 128x128（左顶右测）让模型与人眼一次看全！
    if side_abs != top_abs and os.path.exists(side_abs):
        comb = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
        t_half = top_im.resize((62, 128), Image.LANCZOS)
        s_half = side_im.resize((62, 128), Image.LANCZOS)
        comb.paste(t_half, (0, 0), t_half)
        comb.paste(s_half, (66, 0), s_half)
        comb.save(out_path)
    else:
        top_im.resize((128, 128), Image.LANCZOS).save(out_path)
    return out_path


def img_to_data_uri(path: str, size=(128, 128), bg_rgb=(28, 34, 44)) -> str:
    """将带透明通道的图标/纹理合成到统一中性深灰底并编码为 PNG base64 Data URI"""
    im = Image.open(path).convert("RGBA")
    im.thumbnail(size, Image.LANCZOS)
    canvas = Image.new("RGBA", size, (*bg_rgb, 255))
    ox = (size[0] - im.width) // 2
    oy = (size[1] - im.height) // 2
    canvas.alpha_composite(im, (ox, oy))
    buf = io.BytesIO()
    canvas.convert("RGB").save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def build_input_text(b: dict) -> str:
    """构造送入多模态向量的精炼方块描述文本（不人为剧透颜色，让视觉通道自己看真实纹理与图标！）"""
    parts = [
        f"迷你世界建筑方块：{b['name']}",
        f"ID:{b['id']}",
    ]
    if b.get("en"):
        parts.append(f"英文:{b['en']}")
    parts.append(f"分类:{b.get('cat', '')}")
    parts.append("满格实体建筑方块" if b.get("fullCube") else "装饰/家具/异形方块")
    if b.get("light", 0) > 0:
        parts.append(f"自发光光源强度{b['light']}")
    if (b.get("type") or "").lower() in ("glass", "glasspane"):
        parts.append("透明玻璃材质")
    elif (b.get("type") or "").lower() in ("stillfluidwater", "fluidwater"):
        parts.append("透明流体水材质")
    if b.get("tex1"):
        parts.append(f"贴图:{b['tex1']}")
    return " | ".join(parts)


def l2_norm(vec: list) -> list:
    n = math.sqrt(sum(x * x for x in vec))
    return [x / n for x in vec] if n > 1e-12 else vec


def embed_one_block(rec: dict, cfg: dict, sess: requests.Session, retries: int = 6):
    icon_uri = img_to_data_uri(rec["icon_path"], size=(128, 128))
    tex_uri = img_to_data_uri(rec["flat_tex_path"], size=(128, 128))

    body = {
        "model": cfg["ark_model"],
        "input": [
            {"type": "text", "text": rec["input_text"]},
            {"type": "image_url", "image_url": {"url": icon_uri}},
            {"type": "image_url", "image_url": {"url": tex_uri}},
        ],
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {cfg['ark_api_key']}",
    }
    for attempt in range(retries):
        try:
            r = sess.post(cfg["ark_endpoint"], headers=headers, json=body, timeout=25)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(min(8.0, 0.7 * (2 ** attempt)))
                continue
            r.raise_for_status()
            data = r.json()
            vec = l2_norm(data["data"]["embedding"])
            tokens = data.get("usage", {}).get("total_tokens", 0)
            return vec, tokens
        except Exception as e:
            if attempt == retries - 1:
                raise RuntimeError(f"Block ID {rec['id']} ({rec['name']}) embed failed: {e}")
            time.sleep(min(8.0, 0.8 * (2 ** attempt)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", action="store_true", help="仅向量化精选 30 个验证方块")
    parser.add_argument("--all", action="store_true", help="全量向量化全部官方方块")
    parser.add_argument("--workers", type=int, default=8, help="并发请求数")
    args = parser.parse_args()

    os.makedirs(KB_DIR, exist_ok=True)
    os.makedirs(FLAT_TEX_DIR, exist_ok=True)

    cfg = load_cfg()
    all_blocks = json.load(open(CATALOG_JSON, "r", encoding="utf-8"))
    by_id = {int(b["id"]): b for b in all_blocks}

    if args.all:
        targets = all_blocks
        mode_tag = "all"
    else:
        targets = [by_id[bid] for bid in PILOT_BLOCK_IDS if bid in by_id]
        mode_tag = "pilot"

    # 加载本地缓存，避免重复调用已向量化的方块
    cache = {}
    if os.path.exists(CACHE_JSON):
        try:
            cache = json.load(open(CACHE_JSON, "r", encoding="utf-8"))
        except Exception:
            cache = {}

    t0 = time.time()
    records = []
    for b in targets:
        bid = int(b["id"])
        icon_abs = resolve_abs_path(b.get("preview") or b.get("itemIcon") or b.get("topTex") or "")
        if not icon_abs or not os.path.exists(icon_abs):
            continue
        flat_abs = prepare_tinted_flat_texture(b)
        txt = build_input_text(b)
        # 内容指纹（模型 + 文本 + 图标大小 + 纹理大小）
        fp_src = f"{cfg['ark_model']}|v1|{txt}|{os.path.getsize(icon_abs)}|{os.path.getsize(flat_abs)}"
        cache_key = hashlib.sha256(fp_src.encode("utf-8")).hexdigest()
        records.append({
            "id": bid,
            "name": b["name"],
            "en": b.get("en", ""),
            "cat": b.get("cat", ""),
            "type": b.get("type", ""),
            "tex1": b.get("tex1", ""),
            "fullCube": bool(b.get("fullCube")),
            "light": int(b.get("light", 0)),
            "alpha": int(b.get("alpha", 15)),
            "tint": b.get("tint", ""),
            "farColor": b.get("farColor", ""),
            "miniColor": b.get("miniColor", ""),
            "input_text": txt,
            "icon_path": icon_abs,
            "flat_tex_path": flat_abs,
            "top_tex_path": resolve_abs_path(b.get("topTex", "")),
            "side_tex_path": resolve_abs_path(b.get("sideTex", "")),
            "item_icon_path": resolve_abs_path(b.get("itemIcon", "")),
            "cache_key": cache_key,
        })

    to_embed = [r for r in records if r["cache_key"] not in cache]
    print(f"[BUILD-{mode_tag.upper()}] 目标方块={len(records)} | 缓存命中={len(records)-len(to_embed)} | 待向量化={len(to_embed)}")

    sess = requests.Session()
    adapter = requests.adapters.HTTPAdapter(pool_connections=args.workers + 4, pool_maxsize=args.workers + 4)
    sess.mount("https://", adapter)

    total_tokens = 0
    done = 0
    failed = []
    if to_embed:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            fut_map = {ex.submit(embed_one_block, r, cfg, sess): r for r in to_embed}
            for fut in concurrent.futures.as_completed(fut_map):
                r = fut_map[fut]
                try:
                    vec, toks = fut.result()
                    cache[r["cache_key"]] = vec
                    total_tokens += toks
                except Exception as exc:
                    failed.append((r["id"], r["name"], str(exc)))
                done += 1
                if done % 100 == 0 or done == len(to_embed):
                    print(f"  进度: {done}/{len(to_embed)} (失败={len(failed)}) | 累计 tokens={total_tokens:,} | 耗时={time.time()-t0:.1f}s", flush=True)
                if done % 400 == 0:
                    with open(CACHE_JSON + ".tmp", "w", encoding="utf-8") as f:
                        json.dump(cache, f)
                    os.replace(CACHE_JSON + ".tmp", CACHE_JSON)

        # 原子写入最终缓存
        with open(CACHE_JSON + ".tmp", "w", encoding="utf-8") as f:
            json.dump(cache, f)
        os.replace(CACHE_JSON + ".tmp", CACHE_JSON)

    if failed:
        print(f"[WARN] 有 {len(failed)} 个方块向量化失败，示例: {failed[:5]}")
        records = [r for r in records if r["cache_key"] in cache]

    # 打包 float32 向量矩阵 + blocks_index.json
    dim = len(cache[records[0]["cache_key"]])
    bin_buf = bytearray()
    for r in records:
        vec = cache[r["cache_key"]]
        bin_buf.extend(struct.pack(f"<{dim}f", *vec))

    with open(EMBED_BIN + ".tmp", "wb") as f:
        f.write(bin_buf)
    os.replace(EMBED_BIN + ".tmp", EMBED_BIN)

    # 保存原始输入索引（不含 cache_key，保持整洁可读）
    clean_records = [{k: v for k, v in r.items() if k != "cache_key"} for r in records]
    with open(INDEX_JSON + ".tmp", "w", encoding="utf-8") as f:
        json.dump(clean_records, f, ensure_ascii=False, indent=2)
    os.replace(INDEX_JSON + ".tmp", INDEX_JSON)

    meta = {
        "mode": mode_tag,
        "model": cfg["ark_model"],
        "count": len(records),
        "dim": dim,
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with open(META_JSON, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print(f"[DONE] 方块多模态向量库构建完成: {len(records)} 个方块 × {dim} 维 -> {KB_DIR} (总耗时 {time.time()-t0:.1f}s, 本次消耗 {total_tokens:,} tokens)")


if __name__ == "__main__":
    main()
