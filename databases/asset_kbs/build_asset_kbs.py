# -*- coding: utf-8 -*-
r"""
迷你世界 3.0 全生态多模态资产向量库构建器 (生物 / 其它道具 / UI图片资源)
使用火山方舟多模态向量模型 doubao-embedding-vision-251215（2048维），将每个资产的
「官方结构化文本元数据（ID/中文名/英文名/官方描述/分类/属性）」与「真实离线高清图片」联合编码入库！

支持三大独立向量库（与既有 <REPO_ROOT>\miniworld_block_kb 方块库并列）：
  1. --kb mob  -> <REPO_ROOT>\miniworld_mob_kb\    (官方生物/怪物/动物/NPC/BOSS 567 项，含真实 ActorID 与属性)
  2. --kb item -> <REPO_ROOT>\miniworld_item_kb\   (官方非方块道具 3,924 项，含真实 ItemID、道具类型与官方描述)
  3. --kb ui   -> <REPO_ROOT>\miniworld_ui_img_kb\ (UI 图片资源 2,063 项：0_内置UI + 4_状态技能图标 + 5_角色 + 6_皮肤，含九宫格)
"""
import argparse
import base64
import concurrent.futures
import csv
import hashlib
import io
import json
import math
import os
import struct
import time
import lz4.block
import requests
from PIL import Image

ASSET_KB_ROOT = os.path.dirname(os.path.abspath(__file__))
DB_ROOT = os.path.dirname(ASSET_KB_ROOT)
REPO_ROOT = os.path.dirname(DB_ROOT)
UI_LIB = os.environ.get("MINIWORLD_UI_LIB_DIR", os.path.join(REPO_ROOT, "local_assets", "offline_ui_resources"))
BLOCKS_CAT = os.path.join(os.environ.get("MINIWORLD_BLOCK_TEXTURES_DIR", os.path.join(REPO_ROOT, "local_assets", "block_textures")), "blocks_catalog.json")
API_KB_CFG = os.path.join(DB_ROOT, "kb_config.json")
PKG_DIR = os.path.join(os.path.expandvars(r"%APPDATA%"), "miniworddata110", "pkg_assets")

KB_DIRS = {
    "mob":  os.path.join(ASSET_KB_ROOT, "mob"),
    "item": os.path.join(ASSET_KB_ROOT, "item"),
    "ui":   os.path.join(ASSET_KB_ROOT, "ui"),
}

MOB_TYPE_MAP = {
    "0": "怪物", "1": "动物", "2": "稀有动物", "3": "水生生物",
    "4": "移动载具", "5": "村民/商人", "6": "BOSS", "7": "NPC",
}
MOB_TRIG_MAP = {
    "1": "动物", "2": "怪物", "3": "坐骑", "4": "村民人形", "5": "载具",
}
MOB_NATURE_MAP = {
    "0": "NPC/中立", "1": "野兽", "2": "野人", "3": "精英",
    "4": "虚空", "5": "机械", "6": "外星", "7": "水生",
}
MOB_ATK_TYPE = {"0": "近战", "1": "远程", "2": "爆炸"}

ITEM_EDIT_MAP = {
    "21": "动物", "22": "怪物", "23": "NPC", "24": "载具",
    "31": "装备", "32": "功能道具", "33": "食物", "34": "材料",
    "35": "武器", "36": "工具", "41": "功能", "42": "创造",
}
ITEM_TRIG_MAP = {
    "6": "消耗品", "7": "材料", "8": "武器", "9": "装备",
    "10": "工具", "11": "生物蛋", "12": "投掷物", "13": "乐器",
}
ITEM_TYPE_MAP = {
    "2": "杂物", "3": "工具", "4": "物品组", "5": "生物蛋/召唤物",
    "6": "账号道具", "7": "弓箭", "8": "投掷物", "9": "穿戴装备", "10": "枪械热武器",
}


class MiniPkgArchive:
    def __init__(self, pkg_path: str):
        self.pkg_path = pkg_path
        with open(pkg_path, "rb") as f:
            _, _, tbl_off, tbl_sz = struct.unpack("<IIII", f.read(16))
            f.seek(tbl_off)
            raw = f.read(tbl_sz)
        usz = struct.unpack("<I", raw[:4])[0]
        tbl = lz4.block.decompress(raw[4:], uncompressed_size=usz)
        cur = 0
        n1 = struct.unpack_from("<I", tbl, cur)[0]; cur += 4
        recs1 = [
            (struct.unpack_from("<II", tbl, cur + i * 44 + 16)[0],
             struct.unpack_from("<II", tbl, cur + i * 44 + 16)[1],
             struct.unpack_from("<I", tbl, cur + i * 44 + 40)[0])
            for i in range(n1)
        ]
        cur += n1 * 44
        n2 = struct.unpack_from("<I", tbl, cur)[0]; cur += 4
        recs2 = [struct.unpack_from("<III", tbl, cur + i * 12) for i in range(n2)]
        cur += n2 * 12
        n_paths = struct.unpack_from("<I", tbl, cur)[0]; cur += 4
        self.files = {}
        for _ in range(n_paths):
            slen = struct.unpack_from("<I", tbl, cur)[0]; cur += 4
            path = tbl[cur:cur + slen].decode("utf-8", errors="replace")
            cur += (slen + 3) & ~3
            raw_idx = struct.unpack_from("<I", tbl, cur)[0]; cur += 4
            self.files[path] = recs2[raw_idx & 0x7FFFFFFF] if (raw_idx & 0x80000000) else recs1[raw_idx]
        n_blks = struct.unpack_from("<I", tbl, cur)[0]; cur += 4
        self.blocks = []
        fo, vo = 16, 16
        for _ in range(n_blks):
            us, cs = struct.unpack_from("<II", tbl, cur); cur += 8
            self.blocks.append((vo, us, fo, cs)); vo += us; fo += cs

    def read(self, path: str) -> bytes:
        off, sz, _ = self.files[path]
        out = bytearray()
        with open(self.pkg_path, "rb") as f:
            for vo, us, fo, cs in self.blocks:
                if vo + us <= off or vo >= off + sz:
                    continue
                f.seek(fo)
                cd = f.read(cs)
                ud = lz4.block.decompress(cd, uncompressed_size=us) if cs != us else cd
                out.extend(ud[max(0, off - vo):min(us, off + sz - vo)])
        return bytes(out)


def load_csv_by_id(csv_rel_path: str) -> dict:
    pgs = MiniPkgArchive(os.path.join(PKG_DIR, "patch_game_script.pkg"))
    if csv_rel_path in pgs.files:
        raw = pgs.read(csv_rel_path)
    else:
        gs = MiniPkgArchive(os.path.join(PKG_DIR, "game_script.pkg"))
        raw = gs.read(csv_rel_path)
    text = raw.decode("utf-8-sig", errors="replace")
    rows = list(csv.reader(text.splitlines()))
    hdr = rows[1]
    out = {}
    for r in rows[2:]:
        if r and r[0].isdigit():
            out[int(r[0])] = dict(zip(hdr, r))
    return out


def load_cfg():
    with open(API_KB_CFG, "r", encoding="utf-8") as f:
        return json.load(f)


def l2_norm(vec: list) -> list:
    n = math.sqrt(sum(x * x for x in vec))
    return [x / n for x in vec] if n > 1e-12 else vec


def img_to_data_uri(path: str, size=(160, 160), bg_rgb=(28, 34, 44)) -> str:
    im = Image.open(path).convert("RGBA")
    im.thumbnail(size, Image.LANCZOS)
    canvas = Image.new("RGBA", size, (*bg_rgb, 255))
    ox = (size[0] - im.width) // 2
    oy = (size[1] - im.height) // 2
    canvas.alpha_composite(im, (ox, oy))
    buf = io.BytesIO()
    canvas.convert("RGB").save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def prepare_mob_records(ui_cat: list) -> list:
    mdefs = load_csv_by_id("../script/csvdef/utf8/monster.csv")
    recs = []
    for it in ui_cat:
        if it.get("cat") != "3_monster":
            continue
        img_abs = os.path.normpath(os.path.join(UI_LIB, it["img"]))
        if not os.path.exists(img_abs):
            continue
        res_id = it["resId"]
        num_s = res_id.split("_", 1)[1]
        mob_id = int(num_s) if num_s.isdigit() else 0
        md = mdefs.get(mob_id, {})

        name = (md.get("Name") or it.get("name") or "").strip()
        en = (md.get("ENName") or "").strip()
        desc = (md.get("Desc") or "").strip().replace("\n", " ")[:120]
        mtype = MOB_TYPE_MAP.get((md.get("Type") or "").strip(), "")
        mtrig = MOB_TRIG_MAP.get((md.get("TriggerType") or "").strip(), "")
        mnat = MOB_NATURE_MAP.get((md.get("Nature") or "").strip(), "")
        sub_cat = mtype or mtrig or it.get("sub", "生物")
        hp = (md.get("Life") or "").strip()
        atk = (md.get("Attack") or "").strip()
        atk_t = MOB_ATK_TYPE.get((md.get("AttackType") or "").strip(), "")
        spd = (md.get("Speed") or "").strip()
        move_ab = (md.get("MoveAbility") or "").strip()
        tag = (md.get("Tag") or "").strip()

        parts = [f"迷你世界官方生物：{name}", f"生物ActorID:{mob_id}", f"头像ID:{res_id}"]
        if en:
            parts.append(f"英文:{en}")
        parts.append(f"分类:{sub_cat}")
        if mnat:
            parts.append(f"属性:{mnat}")
        if hp and hp != "0":
            parts.append(f"生命值:{hp}")
        if atk and atk != "0":
            parts.append(f"攻击力:{atk}({atk_t})" if atk_t else f"攻击力:{atk}")
        if move_ab:
            parts.append(f"移动能力:{move_ab}")
        if desc:
            parts.append(f"描述:{desc}")
        if tag:
            parts.append(f"标签:{tag}")

        recs.append({
            "kb": "mob",
            "id": mob_id,
            "resId": res_id,
            "name": name,
            "en": en,
            "cat": sub_cat,
            "sub": it.get("sub", ""),
            "nature": mnat,
            "hp": hp,
            "atk": atk,
            "atkType": atk_t,
            "speed": spd,
            "moveAbility": move_ab,
            "desc": desc,
            "w": it.get("w", 0),
            "h": it.get("h", 0),
            "img_path": img_abs,
            "input_text": " | ".join(parts),
        })
    return recs


def prepare_item_records(ui_cat: list) -> list:
    idefs = load_csv_by_id("../script/csvdef/utf8/itemdef.csv")
    blocks_cat = json.load(open(BLOCKS_CAT, "r", encoding="utf-8"))
    block_ids = {int(b["id"]) for b in blocks_cat}

    recs = []
    for it in ui_cat:
        if it.get("cat") != "1_item":
            continue
        res_id = it["resId"]
        num_s = res_id.split("_", 1)[1]
        if not num_s.isdigit():
            continue
        item_id = int(num_s)
        if item_id in block_ids:
            continue  # 已在方块多模态向量库中，此处专注非方块道具！
        img_abs = os.path.normpath(os.path.join(UI_LIB, it["img"]))
        if not os.path.exists(img_abs):
            continue

        id_row = idefs.get(item_id, {})
        name = (id_row.get("Name") or it.get("name") or "").strip()
        if not name or "备用" in name or "废弃" in name:
            continue
        desc = (id_row.get("Desc") or "").strip().replace("\n", " ")[:120]
        ed_cat = ITEM_EDIT_MAP.get((id_row.get("EditType") or "").strip(), "")
        tr_cat = ITEM_TRIG_MAP.get((id_row.get("TriggerType") or "").strip(), "")
        tp_cat = ITEM_TYPE_MAP.get((id_row.get("Type") or "").strip(), "")
        sub_cat = tr_cat or ed_cat or tp_cat or it.get("sub", "道具")
        stack_max = (id_row.get("StackMax") or "").strip()
        tag = (id_row.get("Tag") or "").strip()

        parts = [f"迷你世界官方道具：{name}", f"道具ItemID:{item_id}", f"图标ID:{res_id}", f"分类:{sub_cat}"]
        if tp_cat and tp_cat != sub_cat:
            parts.append(f"类型:{tp_cat}")
        if ed_cat and ed_cat not in (sub_cat, tp_cat):
            parts.append(f"背包类:{ed_cat}")
        if stack_max:
            parts.append(f"最大堆叠:{stack_max}")
        if desc:
            parts.append(f"描述:{desc}")
        if tag:
            parts.append(f"标签:{tag}")

        recs.append({
            "kb": "item",
            "id": item_id,
            "resId": res_id,
            "name": name,
            "cat": sub_cat,
            "itemType": tp_cat,
            "sub": it.get("sub", ""),
            "stackMax": stack_max,
            "desc": desc,
            "w": it.get("w", 0),
            "h": it.get("h", 0),
            "img_path": img_abs,
            "input_text": " | ".join(parts),
        })
    return recs


def prepare_ui_records(ui_cat: list) -> list:
    UI_CAT_NAMES = {
        "0_ui": "内置UI图库",
        "4_iconbank": "状态技能图标",
        "5_role": "基础角色头像",
        "6_skin": "官方皮肤头像",
    }
    recs = []
    for it in ui_cat:
        c = it.get("cat", "")
        if c not in UI_CAT_NAMES:
            continue
        img_abs = os.path.normpath(os.path.join(UI_LIB, it["img"]))
        if not os.path.exists(img_abs):
            continue
        res_id = it["resId"]
        name = (it.get("name") or "").strip()
        sub = (it.get("sub") or "").strip()
        res_name = (it.get("res") or "").strip()
        w, h = it.get("w", 0), it.get("h", 0)
        scale9 = it.get("scale9")

        parts = [
            f"迷你世界UI图片资源：{name}",
            f"资源ID:{res_id}",
            f"大类:{UI_CAT_NAMES[c]}",
            f"细分:{sub}",
            f"尺寸:{w}x{h}",
        ]
        if scale9:
            parts.append("支持九宫格拉伸(Scale9)")
        if res_name:
            parts.append(f"精灵名:{res_name}")

        recs.append({
            "kb": "ui",
            "id": res_id,
            "resId": res_id,
            "name": name,
            "cat": sub or UI_CAT_NAMES[c],
            "uiGroup": c,
            "uiGroupName": UI_CAT_NAMES[c],
            "resName": res_name,
            "scale9": scale9,
            "w": w,
            "h": h,
            "img_path": img_abs,
            "input_text": " | ".join(parts),
        })
    return recs


def embed_one(rec: dict, cfg: dict, sess: requests.Session, retries: int = 6):
    uri = img_to_data_uri(rec["img_path"], size=(160, 160))
    body = {
        "model": cfg["ark_model"],
        "input": [
            {"type": "text", "text": rec["input_text"]},
            {"type": "image_url", "image_url": {"url": uri}},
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
            return l2_norm(data["data"]["embedding"]), data.get("usage", {}).get("total_tokens", 0)
        except Exception as e:
            if attempt == retries - 1:
                raise RuntimeError(f"{rec['resId']} ({rec['name']}) failed: {e}")
            time.sleep(min(8.0, 0.8 * (2 ** attempt)))


def build_single_kb(kb_name: str, ui_cat: list, cfg: dict, workers: int = 16):
    kb_dir = KB_DIRS[kb_name]
    os.makedirs(kb_dir, exist_ok=True)
    index_json = os.path.join(kb_dir, "items_index.json")
    embed_bin = os.path.join(kb_dir, "embeddings_mm.bin")
    cache_json = os.path.join(kb_dir, "embed_cache.json")
    meta_json = os.path.join(kb_dir, "kb_meta.json")

    t0 = time.time()
    if kb_name == "mob":
        records = prepare_mob_records(ui_cat)
    elif kb_name == "item":
        records = prepare_item_records(ui_cat)
    elif kb_name == "ui":
        records = prepare_ui_records(ui_cat)
    else:
        raise ValueError(kb_name)

    cache = {}
    if os.path.exists(cache_json):
        try:
            cache = json.load(open(cache_json, "r", encoding="utf-8"))
        except Exception:
            cache = {}

    for r in records:
        fp = f"{cfg['ark_model']}|v1|{r['input_text']}|{os.path.getsize(r['img_path'])}"
        r["cache_key"] = hashlib.sha256(fp.encode("utf-8")).hexdigest()

    to_embed = [r for r in records if r["cache_key"] not in cache]
    print(f"\n[BUILD-{kb_name.upper()}] 目标={len(records)} | 缓存命中={len(records)-len(to_embed)} | 待向量化={len(to_embed)}", flush=True)

    sess = requests.Session()
    adapter = requests.adapters.HTTPAdapter(pool_connections=workers + 4, pool_maxsize=workers + 4)
    sess.mount("https://", adapter)

    total_tokens = 0
    done = 0
    failed = []
    if to_embed:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(embed_one, r, cfg, sess): r for r in to_embed}
            for fut in concurrent.futures.as_completed(futs):
                r = futs[fut]
                try:
                    vec, toks = fut.result()
                    cache[r["cache_key"]] = vec
                    total_tokens += toks
                except Exception as exc:
                    failed.append((r["resId"], r["name"], str(exc)))
                done += 1
                if done % 100 == 0 or done == len(to_embed):
                    print(f"  [{kb_name.upper()}] 进度: {done}/{len(to_embed)} (失败={len(failed)}) | tokens={total_tokens:,} | {time.time()-t0:.1f}s", flush=True)
                if done % 400 == 0:
                    with open(cache_json + ".tmp", "w", encoding="utf-8") as f:
                        json.dump(cache, f)
                    os.replace(cache_json + ".tmp", cache_json)

        with open(cache_json + ".tmp", "w", encoding="utf-8") as f:
            json.dump(cache, f)
        os.replace(cache_json + ".tmp", cache_json)

    if failed:
        print(f"  [WARN] {kb_name} 失败 {len(failed)} 项: {failed[:5]}")
        records = [r for r in records if r["cache_key"] in cache]

    dim = len(cache[records[0]["cache_key"]])
    buf = bytearray()
    for r in records:
        buf.extend(struct.pack(f"<{dim}f", *cache[r["cache_key"]]))
    with open(embed_bin + ".tmp", "wb") as f:
        f.write(buf)
    os.replace(embed_bin + ".tmp", embed_bin)

    clean = [{k: v for k, v in r.items() if k != "cache_key"} for r in records]
    with open(index_json + ".tmp", "w", encoding="utf-8") as f:
        json.dump(clean, f, ensure_ascii=False, indent=2)
    os.replace(index_json + ".tmp", index_json)

    meta = {
        "kb": kb_name,
        "model": cfg["ark_model"],
        "count": len(records),
        "dim": dim,
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with open(meta_json, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print(f"[DONE-{kb_name.upper()}] 入库 {len(records)} 项 × {dim} 维 -> {kb_dir} (耗时 {time.time()-t0:.1f}s, 本次 tokens={total_tokens:,}, 失败={len(failed)})", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--kb", choices=["mob", "item", "ui", "all"], required=True)
    parser.add_argument("--workers", type=int, default=16)
    args = parser.parse_args()

    cfg = load_cfg()
    ui_cat = json.load(open(os.path.join(UI_LIB, "catalog.json"), "r", encoding="utf-8"))

    targets = ["mob", "ui", "item"] if args.kb == "all" else [args.kb]
    for kb in targets:
        build_single_kb(kb, ui_cat, cfg, workers=args.workers)


if __name__ == "__main__":
    main()
