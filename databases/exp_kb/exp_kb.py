# -*- coding: utf-8 -*-
"""
迷你世界 3.0 实战经验向量知识库 (MiniWorld Experience Vector KB)
核心特性:
  1. 双 2048 维向量检索（火山方舟 doubao-embedding-vision-251215）：
     - symptom_vec（问题/症状/报错向量）：按遇到的问题现象、红字报错直接精准匹配同类故障
     - full_vec（全量经验向量）：包含根因、解决方案、预防措施、关键词，按技术名词/做法精准召回
  2. Okapi BM25 倒排打分（中文字元 2-gram/3-gram + 英文/驼峰/十六进制标签分词）+ RRF 混合融合
  3. 完整生命周期 CLI：
     - python exp_kb.py build                           全量/增量构建向量库（内置哈希缓存，零重复计费）
     - python exp_kb.py query "问题/报错/关键词" [--top 4] [--category ...] [--severity ...] [--brief] [--json]
     - python exp_kb.py add --id ... --category ... --severity ... --title ... --symptom ... --cause ... --solution ... [--prevention ...] [--tags ...]
     - python exp_kb.py import extra.json               批量追加/更新
     - python exp_kb.py list / show <ID> / delete <ID>
"""
import argparse
import concurrent.futures
import hashlib
import json
import math
import os
import re
import struct
import sys
import time
import urllib.error
import urllib.request

KB_DIR = os.path.dirname(os.path.abspath(__file__))
EXP_JSON = os.path.join(KB_DIR, "experiences.json")
VEC_SYMPTOM_BIN = os.path.join(KB_DIR, "embeddings_symptom.bin")
VEC_FULL_BIN = os.path.join(KB_DIR, "embeddings_full.bin")
BM25_JSON = os.path.join(KB_DIR, "bm25_index.json")
META_JSON = os.path.join(KB_DIR, "kb_meta.json")
VEC_CACHE_JSON = os.path.join(KB_DIR, "vec_cache.json")
Q_CACHE_JSON = os.path.join(KB_DIR, "query_vec_cache.json")
CATALOG_MD = os.path.join(KB_DIR, "CATALOG.md")
SHARED_CFG_JSON = os.path.join(os.path.dirname(KB_DIR), "kb_config.json")

CATEGORY_CN = {
    "script_closure":  "脚本挂载与四文件注册闭环",
    "binary_protocol": "底层二进制与编解码协议",
    "ui_rendering":    "UI 渲染、布局与交互体验",
    "lua_runtime":     "3.0 LuaJIT 运行时与 AI 性能",
    "custom_assets":   "自研素材上传与图片处理",
    "architecture_3d": "离线 3D 建筑方块与预览",
    "store_publishing": "资源中心商业化与商店发布",
}

SEVERITY_CN = {
    "critical": "🔴 红线阻断",
    "high":     "🟠 高发重点",
    "medium":   "🟡 最佳实践",
}


def load_ark_config(require_key: bool = True):
    cfg = {
        "ark_endpoint": os.environ.get("ARK_ENDPOINT", "https://ark.cn-beijing.volces.com/api/v3/embeddings/multimodal"),
        "ark_model": os.environ.get("ARK_MODEL", "doubao-embedding-vision-251215"),
        "ark_api_key": os.environ.get("ARK_API_KEY") or os.environ.get("MINIWORLD_ARK_API_KEY", ""),
    }
    env_file = os.path.join(os.path.dirname(os.path.dirname(KB_DIR)), ".env")
    if not cfg["ark_api_key"] and os.path.exists(env_file):
        for ln in open(env_file, "r", encoding="utf-8", errors="ignore"):
            ln = ln.strip()
            if ln.startswith("ARK_API_KEY=") and not ln.endswith("here"):
                cfg["ark_api_key"] = ln.split("=", 1)[1].strip().strip("\"'")
    for p in (os.path.join(KB_DIR, "kb_config.json"), SHARED_CFG_JSON):
        if os.path.exists(p):
            try:
                data = json.load(open(p, "r", encoding="utf-8"))
                for k in ("ark_endpoint", "ark_model", "ark_api_key"):
                    if data.get(k):
                        cfg[k] = data[k]
            except Exception:
                pass
    env_key = os.environ.get("ARK_API_KEY") or os.environ.get("MINIWORLD_ARK_API_KEY")
    if env_key:
        cfg["ark_api_key"] = env_key
    if require_key and not cfg["ark_api_key"]:
        raise RuntimeError("未找到 ARK_API_KEY：请设置环境变量 ARK_API_KEY 或创建 databases/kb_config.json")
    return cfg


def l2_normalize(vec):
    norm = math.sqrt(sum(x * x for x in vec))
    if norm <= 1e-12:
        return vec
    return [x / norm for x in vec]


def embed_text(text: str, cfg: dict, retries: int = 4):
    payload = json.dumps({
        "model": cfg["ark_model"],
        "input": [{"type": "text", "text": text}],
    }, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {cfg['ark_api_key']}",
    }
    last_err = None
    for attempt in range(retries):
        req = urllib.request.Request(cfg["ark_endpoint"], data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                obj = json.loads(resp.read().decode("utf-8"))
            data = obj.get("data")
            if isinstance(data, dict) and "embedding" in data:
                vec = data["embedding"]
            elif isinstance(data, list) and data and "embedding" in data[0]:
                vec = data[0]["embedding"]
            else:
                raise ValueError(f"Unexpected embedding response: {str(obj)[:200]}")
            return l2_normalize([float(x) for x in vec])
        except Exception as e:
            last_err = e
            time.sleep(0.8 * (attempt + 1))
    raise RuntimeError(f"Embedding 请求失败: {last_err}")


def split_camel(name: str) -> str:
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", s)
    return s.replace("_", " ").replace(".", " ")


def tokenize_bm25(text: str):
    toks = []
    for m in re.finditer(r"0x[0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9_.:-]{1,}", text):
        raw = m.group(0)
        low = raw.lower()
        toks.append(low)
        for sub in split_camel(raw).lower().split():
            if len(sub) >= 2 and sub != low:
                toks.append(sub)
    for m in re.finditer(r"[\u4e00-\u9fff]+", text):
        s = m.group(0)
        n = len(s)
        if n == 1:
            toks.append(s)
        else:
            for i in range(n - 1):
                toks.append(s[i:i + 2])
            for i in range(n - 2):
                toks.append(s[i:i + 3])
    return toks


def make_symptom_text(e: dict) -> str:
    tags = ", ".join(e.get("tags", []))
    cat_cn = CATEGORY_CN.get(e.get("category", ""), e.get("category", ""))
    return (
        f"[迷你世界实战故障与问题] 分类:{cat_cn}\n"
        f"标题: {e['title']}\n"
        f"问题现象与报错: {e['symptom']}\n"
        f"关键词: {tags}"
    )


def make_full_text(e: dict) -> str:
    tags = ", ".join(e.get("tags", []))
    cat_cn = CATEGORY_CN.get(e.get("category", ""), e.get("category", ""))
    return (
        f"[迷你世界实战经验] ID:{e['id']} 分类:{cat_cn} 级别:{e.get('severity', 'high')}\n"
        f"标题: {e['title']}\n"
        f"问题现象: {e['symptom']}\n"
        f"根因分析: {e['root_cause']}\n"
        f"解决方案: {e['solution']}\n"
        f"防复发规程: {e.get('prevention', '')}\n"
        f"关键词: {tags}"
    )


def save_vecs_bin(path: str, vecs: list):
    dim = len(vecs[0]) if vecs else 2048
    buf = bytearray(struct.pack("<II", len(vecs), dim))
    fmt = f"<{dim}f"
    for v in vecs:
        buf.extend(struct.pack(fmt, *v))
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(buf)
    os.replace(tmp, path)


def load_vecs_bin(path: str):
    raw = open(path, "rb").read()
    n, dim = struct.unpack_from("<II", raw, 0)
    fmt = f"<{dim}f"
    step = dim * 4
    vecs = []
    off = 8
    for _ in range(n):
        vecs.append(struct.unpack_from(fmt, raw, off))
        off += step
    return vecs, dim


def build_bm25(entries: list) -> dict:
    docs_tf = []
    df = {}
    total_len = 0
    for e in entries:
        text = make_full_text(e) + "\n" + e["title"] + " " + " ".join(e.get("tags", []))
        toks = tokenize_bm25(text)
        total_len += len(toks)
        tf = {}
        for t in toks:
            tf[t] = tf.get(t, 0) + 1
        docs_tf.append({"len": len(toks), "tf": tf})
        for t in tf:
            df[t] = df.get(t, 0) + 1
    avgdl = total_len / max(1, len(entries))
    return {"n_docs": len(entries), "avgdl": avgdl, "df": df, "docs": docs_tf}


def export_catalog_md(entries: list):
    lines = [
        "# 迷你世界 3.0 实战经验向量知识库目录\n",
        f"> 共收录 **{len(entries)}** 条高密度实战避坑与解决方案（双 2048 维向量 + BM25 + RRF 混合检索）\n",
        "```powershell",
        'python databases/exp_kb\\exp_kb.py query "你遇到的问题或报错"',
        'python databases/exp_kb\\exp_kb.py add --id EXP_XXX --category lua_runtime --severity high --title "..." --symptom "..." --cause "..." --solution "..." --tags "..."',
        "```\n",
    ]
    by_cat = {}
    for e in entries:
        by_cat.setdefault(e["category"], []).append(e)
    for cat, items in by_cat.items():
        lines.append(f"## {CATEGORY_CN.get(cat, cat)} (`{cat}`, {len(items)} 条)\n")
        for e in items:
            sev = SEVERITY_CN.get(e.get("severity", "medium"), e.get("severity", ""))
            lines.append(f"- **`{e['id']}`** [{sev}] {e['title']}")
        lines.append("")
    tmp = CATALOG_MD + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    os.replace(tmp, CATALOG_MD)


def rebuild_index(entries: list):
    cfg = load_ark_config()
    cache = {}
    if os.path.exists(VEC_CACHE_JSON):
        try:
            cache = json.load(open(VEC_CACHE_JSON, "r", encoding="utf-8"))
        except Exception:
            cache = {}

    tasks = []
    keys = []
    for e in entries:
        for kind, txt in (("sym", make_symptom_text(e)), ("full", make_full_text(e))):
            h = hashlib.md5((cfg["ark_model"] + "|" + txt).encode("utf-8")).hexdigest()
            keys.append((e["id"], kind, h, txt))
            if h not in cache:
                tasks.append((h, txt))

    # 去重待编码文本并并发请求
    uniq_tasks = list({h: txt for h, txt in tasks}.items())
    if uniq_tasks:
        print(f"[EMBED] 正在调用 {cfg['ark_model']} 编码 {len(uniq_tasks)} 条新向量（缓存命中 {len(keys) - len(tasks)} 条）...")
        t0 = time.time()
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            futs = {ex.submit(embed_text, txt, cfg): h for h, txt in uniq_tasks}
            for fut in concurrent.futures.as_completed(futs):
                h = futs[fut]
                cache[h] = fut.result()
        print(f"[EMBED OK] 编码完成，耗时 {time.time() - t0:.2f}s")
        tmp_c = VEC_CACHE_JSON + ".tmp"
        with open(tmp_c, "w", encoding="utf-8") as f:
            json.dump(cache, f)
        os.replace(tmp_c, VEC_CACHE_JSON)
    else:
        print(f"[EMBED] 全部 {len(keys)} 条向量命中本地缓存，0 API 调用！")

    sym_vecs, full_vecs = [], []
    by_id_kind = {(eid, kind): h for eid, kind, h, _ in keys}
    for e in entries:
        sym_vecs.append(cache[by_id_kind[(e["id"], "sym")]])
        full_vecs.append(cache[by_id_kind[(e["id"], "full")]])

    save_vecs_bin(VEC_SYMPTOM_BIN, sym_vecs)
    save_vecs_bin(VEC_FULL_BIN, full_vecs)

    bm25 = build_bm25(entries)
    tmp_b = BM25_JSON + ".tmp"
    with open(tmp_b, "w", encoding="utf-8") as f:
        json.dump(bm25, f, ensure_ascii=False)
    os.replace(tmp_b, BM25_JSON)

    meta = {
        "model": cfg["ark_model"],
        "dim": len(sym_vecs[0]) if sym_vecs else 2048,
        "count": len(entries),
        "categories": {k: sum(1 for e in entries if e["category"] == k) for k in CATEGORY_CN},
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    tmp_m = META_JSON + ".tmp"
    with open(tmp_m, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    os.replace(tmp_m, META_JSON)

    export_catalog_md(entries)
    print(f"[BUILD PASS] 经验向量知识库构建完成：{len(entries)} 条经验 × 双 {meta['dim']} 维向量 + BM25 索引 + CATALOG.md")


def load_entries():
    if not os.path.exists(EXP_JSON):
        return []
    return json.load(open(EXP_JSON, "r", encoding="utf-8"))


def save_entries(entries: list):
    tmp = EXP_JSON + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)
    os.replace(tmp, EXP_JSON)


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def query_kb(query_text: str, top_k: int = 4, category: str = None, severity: str = None):
    entries = load_entries()
    sym_vecs, _ = load_vecs_bin(VEC_SYMPTOM_BIN)
    full_vecs, _ = load_vecs_bin(VEC_FULL_BIN)
    bm25 = json.load(open(BM25_JSON, "r", encoding="utf-8"))

    cfg = load_ark_config(require_key=False)
    has_key = bool(cfg.get("ark_api_key")) and len(sym_vecs) > 0 and len(full_vecs) > 0
    if has_key:
        q_cache = {}
        if os.path.exists(Q_CACHE_JSON):
            try:
                q_cache = json.load(open(Q_CACHE_JSON, "r", encoding="utf-8"))
            except Exception:
                q_cache = {}
        qh = hashlib.md5((cfg["ark_model"] + "|" + query_text).encode("utf-8")).hexdigest()
        if qh in q_cache:
            q_vec = q_cache[qh]
        else:
            q_vec = embed_text(query_text, cfg)
            q_cache[qh] = q_vec
            tmp_q = Q_CACHE_JSON + ".tmp"
            with open(tmp_q, "w", encoding="utf-8") as f:
                json.dump(q_cache, f)
            os.replace(tmp_q, Q_CACHE_JSON)

        # 1. 双向量余弦打分（兼容部分新增条目尚未向量化的安全回退）
        vec_scores = []
        n_vecs = min(len(sym_vecs), len(full_vecs))
        for i in range(len(entries)):
            if i < n_vecs:
                s_sym = dot(q_vec, sym_vecs[i])
                s_full = dot(q_vec, full_vecs[i])
                vec_scores.append((0.58 * s_sym + 0.42 * s_full, s_sym, s_full))
            else:
                vec_scores.append((0.0, 0.0, 0.0))
    else:
        print("[INFO] 未检测到 ARK_API_KEY，已自动降级为纯本地 Okapi BM25 离线检索（配置 ARK_API_KEY 可启用 2048 维双向量）", file=sys.stderr)
        vec_scores = [(0.0, 0.0, 0.0) for _ in entries]

    # 2. Okapi BM25 打分
    q_toks = tokenize_bm25(query_text)
    N = bm25["n_docs"]
    avgdl = bm25["avgdl"]
    df = bm25["df"]
    k1, b = 1.5, 0.75
    bm_scores = []
    for i, d in enumerate(bm25["docs"]):
        sc = 0.0
        dl = d["len"]
        tf_map = d["tf"]
        for t in q_toks:
            tf = tf_map.get(t, 0)
            if tf > 0:
                n_qi = df.get(t, 0)
                idf = math.log((N - n_qi + 0.5) / (n_qi + 0.5) + 1.0)
                sc += idf * (tf * (k1 + 1.0)) / (tf + k1 * (1.0 - b + b * dl / max(1.0, avgdl)))
        bm_scores.append(sc)

    # 3. RRF 排名融合 + 精确 tag/报错词加权
    vec_order = sorted(range(len(entries)), key=lambda i: vec_scores[i][0], reverse=True)
    bm_order = sorted(range(len(entries)), key=lambda i: bm_scores[i], reverse=True)
    vec_rank = {idx: r + 1 for r, idx in enumerate(vec_order)}
    bm_rank = {idx: r + 1 for r, idx in enumerate(bm_order)}

    q_low = query_text.lower()
    results = []
    for i, e in enumerate(entries):
        if category and e.get("category") != category:
            continue
        if severity and e.get("severity") != severity:
            continue
        v_blend, s_sym, s_full = vec_scores[i]
        rrf = (1.0 / (25 + vec_rank[i]) if has_key else 0.0) + (0.65 / (25 + bm_rank[i]) if bm_scores[i] > 0 else 0.0)
        tag_bonus = 0.0
        for tg in e.get("tags", []):
            if len(tg) >= 2 and tg.lower() in q_low:
                tag_bonus += 0.08
        tag_bonus = min(tag_bonus, 0.24)
        final_score = (v_blend * 0.72 + rrf * 10.0 + tag_bonus) if has_key else (bm_scores[i] + tag_bonus * 10.0)
        results.append({
            "score": round(final_score, 4),
            "vec_sym": round(s_sym, 4),
            "vec_full": round(s_full, 4),
            "bm25": round(bm_scores[i], 2),
            "entry": e,
        })

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:top_k]


def cmd_query(args):
    hits = query_kb(args.q, top_k=args.top, category=args.category, severity=args.severity)
    if args.json:
        print(json.dumps(hits, ensure_ascii=False, indent=2))
        return
    print(f"=== 经验知识库检索：{args.q} (Top-{len(hits)}) ===\n")
    for idx, h in enumerate(hits, 1):
        e = h["entry"]
        sev = SEVERITY_CN.get(e.get("severity", ""), e.get("severity", ""))
        cat = CATEGORY_CN.get(e.get("category", ""), e.get("category", ""))
        print(f"【#{idx}】{e['id']} | {sev} | {cat}")
        print(f"  标题: {e['title']}")
        print(f"  匹配分: {h['score']:.4f} (症状向量={h['vec_sym']:.4f}, 全文向量={h['vec_full']:.4f}, BM25={h['bm25']:.2f})")
        if not args.brief:
            print(f"  现象: {e['symptom']}")
            print(f"  根因: {e['root_cause']}")
            print(f"  解法: {e['solution']}")
            if e.get("prevention"):
                print(f"  防复发: {e['prevention']}")
        print("-" * 76)


def cmd_add(args):
    entries = load_entries()
    tags = [t.strip() for t in re.split(r"[,，;；]+", args.tags or "") if t.strip()]
    new_e = {
        "id": args.id.strip(),
        "category": args.category.strip(),
        "severity": args.severity.strip(),
        "title": args.title.strip(),
        "symptom": args.symptom.strip(),
        "root_cause": args.cause.strip(),
        "solution": args.solution.strip(),
        "prevention": (args.prevention or "").strip(),
        "tags": tags,
    }
    replaced = False
    for i, e in enumerate(entries):
        if e["id"] == new_e["id"]:
            entries[i] = new_e
            replaced = True
            break
    if not replaced:
        entries.append(new_e)
    save_entries(entries)
    rebuild_index(entries)
    print(f"[{'UPDATE' if replaced else 'ADD'} OK] {new_e['id']} 已写入经验向量库！")


def cmd_import(args):
    entries = load_entries()
    by_id = {e["id"]: i for i, e in enumerate(entries)}
    raw = json.load(open(args.file, "r", encoding="utf-8"))
    items = raw if isinstance(raw, list) else [raw]
    added, updated = 0, 0
    for it in items:
        assert all(k in it for k in ("id", "category", "title", "symptom", "root_cause", "solution")), f"缺少必填字段: {it}"
        if it["id"] in by_id:
            entries[by_id[it["id"]]] = it
            updated += 1
        else:
            by_id[it["id"]] = len(entries)
            entries.append(it)
            added += 1
    save_entries(entries)
    rebuild_index(entries)
    print(f"[IMPORT OK] 新增 {added} 条，更新 {updated} 条，总计 {len(entries)} 条经验。")


def cmd_list(args):
    entries = load_entries()
    print(f"共 {len(entries)} 条实战经验：")
    for e in entries:
        if args.category and e["category"] != args.category:
            continue
        sev = SEVERITY_CN.get(e.get("severity", ""), e.get("severity", ""))
        print(f"  {e['id']:32s} | {sev} | [{e['category']:15s}] {e['title']}")


def cmd_show(args):
    for e in load_entries():
        if e["id"] == args.id:
            print(json.dumps(e, ensure_ascii=False, indent=2))
            return
    raise SystemExit(f"未找到经验 ID: {args.id}")


def cmd_delete(args):
    entries = load_entries()
    new_entries = [e for e in entries if e["id"] != args.id]
    if len(new_entries) == len(entries):
        raise SystemExit(f"未找到经验 ID: {args.id}")
    save_entries(new_entries)
    rebuild_index(new_entries)
    print(f"[DELETE OK] 已删除 {args.id}")


def main():
    p = argparse.ArgumentParser(description="迷你世界 3.0 实战经验向量知识库 CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("build", help="构建/重建双向量与 BM25 索引")

    pq = sub.add_parser("query", help="混合检索实战经验")
    pq.add_argument("q", help="问题现象、报错原文或技术关键词")
    pq.add_argument("--top", type=int, default=4)
    pq.add_argument("--category", choices=list(CATEGORY_CN.keys()), default=None)
    pq.add_argument("--severity", choices=list(SEVERITY_CN.keys()), default=None)
    pq.add_argument("--brief", action="store_true")
    pq.add_argument("--json", action="store_true")

    pa = sub.add_parser("add", help="增量新增或更新一条经验")
    pa.add_argument("--id", required=True)
    pa.add_argument("--category", required=True, choices=list(CATEGORY_CN.keys()))
    pa.add_argument("--severity", default="high", choices=list(SEVERITY_CN.keys()))
    pa.add_argument("--title", required=True)
    pa.add_argument("--symptom", required=True)
    pa.add_argument("--cause", required=True)
    pa.add_argument("--solution", required=True)
    pa.add_argument("--prevention", default="")
    pa.add_argument("--tags", default="")

    pi = sub.add_parser("import", help="从 JSON 文件批量导入/更新")
    pi.add_argument("file")

    pl = sub.add_parser("list", help="列出全部经验")
    pl.add_argument("--category", choices=list(CATEGORY_CN.keys()), default=None)

    ps = sub.add_parser("show", help="查看单条经验详情")
    ps.add_argument("id")

    pd = sub.add_parser("delete", help="删除单条经验")
    pd.add_argument("id")

    args = p.parse_args()
    if args.cmd == "build":
        rebuild_index(load_entries())
    elif args.cmd == "query":
        cmd_query(args)
    elif args.cmd == "add":
        cmd_add(args)
    elif args.cmd == "import":
        cmd_import(args)
    elif args.cmd == "list":
        cmd_list(args)
    elif args.cmd == "show":
        cmd_show(args)
    elif args.cmd == "delete":
        cmd_delete(args)


if __name__ == "__main__":
    main()
