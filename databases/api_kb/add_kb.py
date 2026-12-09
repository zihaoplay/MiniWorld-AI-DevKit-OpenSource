# -*- coding: utf-8 -*-
"""
迷你世界 3.0 UGC API 向量知识库 · 增量追加 / 更新 / 批量导入 / 删除接口
特性:
  - 毫秒级增量入库：仅对新增/更新的条目调用方舟 doubao-embedding-vision-251215 编码双向量（~1秒），无需全量重跑
  - 持久防丢失：所有自定义追加的知识统一持久化到 custom_knowledge.json，即使以后执行全量 build_kb.py 也会自动合并保留
  - 原子同步更新：chunks.json + embeddings_intent.bin + embeddings_full.bin + bm25_index.json + kb_meta.json + CATALOG.md + chunks_md/

CLI 用法示例:
  # 1) 单条追加 API 方法（最常用）
  python add_kb.py add --module Script --method "self:ThreadWait" --kind api \
    --desc "阻塞等待指定秒数后再执行后续代码（协程休眠/延迟阻塞函数）" \
    --params "sec:number 等待秒数（支持小数，如 0.1、0.5、2）" \
    --ret "无" \
    --example "self:ThreadWait(2) -- 阻塞等待2秒后再执行下一行" \
    --keywords "等待指定时间, 阻塞函数, 休眠, sleep, wait, 延迟执行, 暂停几秒"

  # 2) 从 JSON 文件批量追加/更新（支持列表或单对象）
  python add_kb.py import my_extra_apis.json

  # 3) 查看所有已追加的自定义知识
  python add_kb.py list

  # 4) 按 ID 删除某条自定义知识
  python add_kb.py delete MW30_CUSTOM_Script_ThreadWait
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import struct
import sys
import time

KB_DIR = os.path.dirname(os.path.abspath(__file__))
if KB_DIR not in sys.path:
    sys.path.insert(0, KB_DIR)

from build_kb import (
    ARK_MODEL,
    BM25_JSON,
    CACHE_JSON,
    CHUNKS_JSON,
    CONFIG_JSON,
    DEFAULT_API_KEY,
    EMBED_FULL_BIN,
    EMBED_INTENT_BIN,
    KIND_CN,
    META_JSON,
    MODULE_META,
    build_bm25_index,
    build_synonyms,
    embed_single,
    export_readable_markdown,
    split_camel,
)

CUSTOM_JSON = os.path.join(KB_DIR, "custom_knowledge.json")


def _load_api_key(cli_key=None):
    if cli_key:
        return cli_key
    if os.environ.get("ARK_API_KEY"):
        return os.environ["ARK_API_KEY"]
    if os.path.exists(CONFIG_JSON):
        try:
            return json.load(open(CONFIG_JSON, "r", encoding="utf-8")).get("ark_api_key", DEFAULT_API_KEY)
        except Exception:
            pass
    return DEFAULT_API_KEY


def _sanitize_id_part(s: str) -> str:
    s = re.sub(r"^self[:.]", "", s.strip())
    s = re.sub(r"[^A-Za-z0-9_\u4e00-\u9fff]+", "_", s).strip("_")
    return s[:40] or hashlib.md5(str(time.time()).encode()).hexdigest()[:8]


def normalize_custom_entry(raw: dict) -> dict:
    """将用户传入的条目规格化为与 build_kb.py 100% 一致的原子知识块（含双向量编码文本）"""
    kind = raw.get("kind", "api")
    if kind not in KIND_CN:
        raise ValueError(f"不支持的 kind={kind}，可选: {list(KIND_CN.keys())}")

    module = raw.get("module", "Script").strip() or "Script"
    method = (raw.get("method") or "").strip()
    desc = (raw.get("desc") or raw.get("one_line_desc") or "").strip()
    if not desc and not raw.get("title"):
        raise ValueError("必须提供 --desc 或 --title")

    # 自动匹配知识域（模块在 MODULE_META 中则归入对应域，否则归入 01_核心对象与生命周期 或 自定义域）
    if raw.get("domain_id") and raw.get("domain"):
        dom_id = str(raw["domain_id"]).zfill(2)
        dom_name = raw["domain"]
        mod_cn = module
        default_applies = "3.0 UGC 组件脚本"
    elif module in MODULE_META:
        dom_id, dom_name, mod_cn, default_applies, _ = MODULE_META[module]
    elif module.lower() in ("script", "component", "lifecycle"):
        dom_id, dom_name, mod_cn, default_applies = "01", "核心对象与生命周期", "组件脚本内置方法", "所有 3.0 UGC 组件脚本 (self)"
    else:
        dom_id, dom_name, mod_cn, default_applies = "09", "用户自定义补充知识", module, "3.0 UGC 开发"

    applies_to = (raw.get("applies_to") or default_applies).strip()
    params_s = (raw.get("params") or "").strip()
    ret_s = (raw.get("ret") or "").strip()
    example_s = (raw.get("example") or "").strip()
    extra_kw = (raw.get("keywords") or "").strip()

    # 构造 ID
    eid = (raw.get("id") or "").strip()
    if not eid:
        key_part = _sanitize_id_part(method or raw.get("title") or desc[:20])
        eid = f"MW30_CUSTOM_{_sanitize_id_part(module)}_{key_part}"

    # 构造标题
    title = (raw.get("title") or "").strip()
    if not title:
        if method:
            title = f"{method}（{module}）— {desc}"
        else:
            title = f"{module} — {desc}"

    # 构造完整正文 content
    content = (raw.get("content") or "").strip()
    if not content:
        body_lines = []
        if method:
            body_lines.append(method)
        if params_s:
            body_lines.append("参数及类型：")
            body_lines.append(params_s)
        if ret_s:
            body_lines.append("返回值及类型：")
            body_lines.append(ret_s)
        if desc:
            body_lines.append(f"该方法的主要作用：{desc}")
        if example_s:
            body_lines.append("具体使用案例如下：\n")
            body_lines.append(example_s)
        content = "\n".join(body_lines).strip()

    # 收集 methods 列表
    methods = list(raw.get("methods") or [])
    if method:
        clean_m = re.sub(r"^self[:.]", "", method).split("(")[0].strip()
        for cand in (method, clean_m, f"{module}:{clean_m}"):
            if cand and cand not in methods:
                methods.append(cand)

    # 构造关键词（自动融合驼峰拆词 + 本体同义词 + 用户自定义同义词）
    camel = " ".join(split_camel(m) for m in methods[:2])
    auto_syn = build_synonyms(f"{module} {method} {desc} {params_s} {extra_kw}")
    kw_parts = [p for p in [module, mod_cn, method, camel, desc, extra_kw, auto_syn] if p]
    keywords = ", ".join(dict.fromkeys(kw_parts))

    k_cn = KIND_CN[kind]
    intent_parts = [
        f"【{k_cn}｜{dom_name}｜{module}】{title}",
        f"作用：{desc or title}",
        f"适用对象：{applies_to}",
        f"常见开发问法与关键词：{keywords}",
    ]
    if params_s:
        intent_parts.append(f"参数：{params_s}")
    if ret_s:
        intent_parts.append(f"返回值：{ret_s}")
    intent_text = "\n".join(intent_parts)

    full_text = (
        f"【{k_cn}｜{dom_name}｜{module}】{title}\n"
        f"关键词：{keywords}\n"
        f"详情：\n{content[:2200]}"
    )

    return {
        "id": eid,
        "kind": kind,
        "domain_id": dom_id,
        "domain": dom_name,
        "module": module,
        "title": title,
        "one_line_desc": desc or title,
        "applies_to": applies_to,
        "params_summary": params_s,
        "ret_summary": ret_s,
        "methods": methods,
        "keywords": keywords,
        "related_ids": list(raw.get("related_ids") or []),
        "source_lines": raw.get("source_lines") or [0, 0],
        "content": content,
        "custom": True,
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "intent_text": intent_text,
        "full_text": full_text,
        "intent_sha": hashlib.sha256(intent_text.encode("utf-8")).hexdigest(),
        "full_sha": hashlib.sha256(full_text.encode("utf-8")).hexdigest(),
    }


def _load_custom_list():
    if os.path.exists(CUSTOM_JSON):
        with open(CUSTOM_JSON, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def _save_custom_list(items):
    with open(CUSTOM_JSON + ".tmp", "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    os.replace(CUSTOM_JSON + ".tmp", CUSTOM_JSON)


def _persist_kb_state(chunks, vecs_i, vecs_f, meta):
    """原子落盘 chunks.json + 双向量 bin + bm25_index.json + kb_meta.json + 可读 Markdown"""
    n = len(chunks)
    dim = meta["dim"]
    assert len(vecs_i) == n and len(vecs_f) == n

    # 1. 双向量二进制矩阵
    with open(EMBED_INTENT_BIN + ".tmp", "wb") as fi, open(EMBED_FULL_BIN + ".tmp", "wb") as ff:
        for i in range(n):
            fi.write(struct.pack(f"<{dim}f", *vecs_i[i]))
            ff.write(struct.pack(f"<{dim}f", *vecs_f[i]))
    os.replace(EMBED_INTENT_BIN + ".tmp", EMBED_INTENT_BIN)
    os.replace(EMBED_FULL_BIN + ".tmp", EMBED_FULL_BIN)

    # 2. chunks.json（去掉临时向量文本字段）
    store_keys = ("id", "kind", "domain_id", "domain", "module", "title", "one_line_desc",
                  "methods", "keywords", "related_ids", "source_lines", "content", "custom")
    chunks_clean = [{k: c[k] for k in store_keys if k in c} for c in chunks]
    with open(CHUNKS_JSON + ".tmp", "w", encoding="utf-8") as f:
        json.dump(chunks_clean, f, ensure_ascii=False, indent=2)
    os.replace(CHUNKS_JSON + ".tmp", CHUNKS_JSON)

    # 3. 重建 BM25 索引（纯本地内存计算，~0.3秒）
    bm25 = build_bm25_index(chunks_clean)
    with open(BM25_JSON + ".tmp", "w", encoding="utf-8") as f:
        json.dump(bm25, f, ensure_ascii=False)
    os.replace(BM25_JSON + ".tmp", BM25_JSON)

    # 4. 更新 kb_meta.json
    by_kind = {}
    by_dom = {}
    for c in chunks_clean:
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + 1
        dk = f"{c['domain_id']}_{c['domain']}"
        by_dom[dk] = by_dom.get(dk, 0) + 1
    meta["num_chunks"] = n
    meta["by_kind"] = by_kind
    meta["domains"] = by_dom
    meta["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    meta["custom_count"] = sum(1 for c in chunks_clean if c.get("custom"))
    with open(META_JSON + ".tmp", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    os.replace(META_JSON + ".tmp", META_JSON)

    # 5. 更新人类可读分类 Markdown 与 CATALOG.md
    export_readable_markdown(chunks_clean)


def _load_existing_vectors(n, dim):
    raw_i = open(EMBED_INTENT_BIN, "rb").read()
    raw_f = open(EMBED_FULL_BIN, "rb").read()
    assert len(raw_i) == n * dim * 4 and len(raw_f) == n * dim * 4
    fmt = f"<{dim}f"
    step = dim * 4
    vi = [list(struct.unpack_from(fmt, raw_i, i * step)) for i in range(n)]
    vf = [list(struct.unpack_from(fmt, raw_f, i * step)) for i in range(n)]
    return vi, vf


def upsert_entries(raw_entries: list, api_key=None, workers: int = 8):
    """增量追加或原地更新一条/多条知识，返回 (新增数, 更新数, 消耗tokens, 耗时秒)"""
    t0 = time.time()
    api_key = _load_api_key(api_key)
    norm_entries = [normalize_custom_entry(e) for e in raw_entries]

    # 1. 并发仅编码新增/更新条目的双向量（同时写入 embed_cache.json 供全量重跑复用）
    cache = {}
    if os.path.exists(CACHE_JSON):
        with open(CACHE_JSON, "r", encoding="utf-8") as f:
            cache = json.load(f)

    pending = {}
    for c in norm_entries:
        if c["intent_sha"] not in cache:
            pending[c["intent_sha"]] = c["intent_text"]
        if c["full_sha"] not in cache:
            pending[c["full_sha"]] = c["full_text"]

    tokens = 0
    if pending:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(workers, len(pending))) as ex:
            futs = {ex.submit(embed_single, txt, api_key): sha for sha, txt in pending.items()}
            for fut in concurrent.futures.as_completed(futs):
                sha = futs[fut]
                vec, tok = fut.result()
                cache[sha] = vec
                tokens += tok
        with open(CACHE_JSON + ".tmp", "w", encoding="utf-8") as f:
            json.dump(cache, f)
        os.replace(CACHE_JSON + ".tmp", CACHE_JSON)

    # 2. 加载现有知识库并执行增量插入/覆盖
    meta = json.load(open(META_JSON, "r", encoding="utf-8"))
    chunks = json.load(open(CHUNKS_JSON, "r", encoding="utf-8"))
    vecs_i, vecs_f = _load_existing_vectors(len(chunks), meta["dim"])

    idx_by_id = {c["id"]: i for i, c in enumerate(chunks)}
    added, updated = 0, 0
    for c in norm_entries:
        vi = cache[c["intent_sha"]]
        vf = cache[c["full_sha"]]
        if c["id"] in idx_by_id:
            pos = idx_by_id[c["id"]]
            chunks[pos] = c
            vecs_i[pos] = vi
            vecs_f[pos] = vf
            updated += 1
        else:
            idx_by_id[c["id"]] = len(chunks)
            chunks.append(c)
            vecs_i.append(vi)
            vecs_f.append(vf)
            added += 1

    # 3. 同步写入持久化 custom_knowledge.json（按 id 去重覆盖，供全量 build_kb.py 自动加载）
    custom_list = _load_custom_list()
    custom_map = {item["id"]: item for item in custom_list}
    for raw, c in zip(raw_entries, norm_entries):
        saved = dict(raw)
        saved["id"] = c["id"]
        saved["module"] = c["module"]
        saved["kind"] = c["kind"]
        saved["title"] = c["title"]
        saved["desc"] = c["one_line_desc"]
        saved["content"] = c["content"]
        saved["methods"] = c["methods"]
        saved["keywords"] = raw.get("keywords") or c["keywords"]
        saved["updated_at"] = c["updated_at"]
        custom_map[c["id"]] = saved
    _save_custom_list(list(custom_map.values()))

    # 4. 原子落盘全部索引文件
    _persist_kb_state(chunks, vecs_i, vecs_f, meta)
    return added, updated, tokens, time.time() - t0, [c["id"] for c in norm_entries]


def delete_entry(entry_id: str) -> bool:
    meta = json.load(open(META_JSON, "r", encoding="utf-8"))
    chunks = json.load(open(CHUNKS_JSON, "r", encoding="utf-8"))
    pos = next((i for i, c in enumerate(chunks) if c["id"] == entry_id), None)
    if pos is None:
        return False
    vecs_i, vecs_f = _load_existing_vectors(len(chunks), meta["dim"])
    chunks.pop(pos)
    vecs_i.pop(pos)
    vecs_f.pop(pos)

    custom_list = [x for x in _load_custom_list() if x.get("id") != entry_id]
    _save_custom_list(custom_list)
    _persist_kb_state(chunks, vecs_i, vecs_f, meta)
    return True


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="迷你世界 3.0 API 向量知识库 · 增量追加/更新/删除工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    # add 子命令
    p_add = sub.add_parser("add", help="追加或更新单条 API / 知识")
    p_add.add_argument("--id", default=None, help="自定义ID（留空自动生成；传已有ID则原地更新）")
    p_add.add_argument("--module", default="Script", help="所属模块（如 Script / CustomUI / Player / Actor）")
    p_add.add_argument("--kind", default="api", choices=list(KIND_CN.keys()), help="知识类型（默认 api）")
    p_add.add_argument("--domain-id", default=None, help="可选域编号（如 01 / 09）")
    p_add.add_argument("--domain", default=None, help="可选域名称")
    p_add.add_argument("--method", default="", help="函数或事件名（如 self:ThreadWait）")
    p_add.add_argument("--title", default="", help="标题（可选，默认由 method + desc 自动拼装）")
    p_add.add_argument("--desc", required=True, help="一句话核心作用说明")
    p_add.add_argument("--params", default="", help="参数及类型说明")
    p_add.add_argument("--ret", default="", help="返回值说明")
    p_add.add_argument("--example", default="", help="Lua 使用示例代码")
    p_add.add_argument("--example-file", default=None, help="从文件读取示例代码")
    p_add.add_argument("--content", default="", help="自定义完整正文（留空则自动拼装标准API格式）")
    p_add.add_argument("--content-file", default=None, help="从文件读取完整正文")
    p_add.add_argument("--keywords", default="", help="额外检索同义词/大白话问法（逗号分隔）")
    p_add.add_argument("--applies-to", default="", help="适用对象说明")
    p_add.add_argument("--api-key", default=None)

    # import 子命令
    p_imp = sub.add_parser("import", help="从 JSON 文件批量追加/更新知识")
    p_imp.add_argument("json_file", help="JSON 文件路径（对象数组或单个对象）")
    p_imp.add_argument("--api-key", default=None)

    # list 子命令
    sub.add_parser("list", help="列出所有自定义追加的知识条目")

    # delete 子命令
    p_del = sub.add_parser("delete", help="按 ID 删除某条知识")
    p_del.add_argument("entry_id", help="要删除的知识块 ID")

    args = parser.parse_args()

    if args.cmd == "add":
        ex_txt = open(args.example_file, "r", encoding="utf-8").read() if args.example_file else args.example
        ct_txt = open(args.content_file, "r", encoding="utf-8").read() if args.content_file else args.content
        entry = {
            "id": args.id,
            "module": args.module,
            "kind": args.kind,
            "domain_id": args.domain_id,
            "domain": args.domain,
            "method": args.method,
            "title": args.title,
            "desc": args.desc,
            "params": args.params,
            "ret": args.ret,
            "example": ex_txt,
            "content": ct_txt,
            "keywords": args.keywords,
            "applies_to": args.applies_to,
        }
        added, updated, tok, dt, ids = upsert_entries([entry], api_key=args.api_key)
        print(f"[OK] 增量入库完成！新增={added}, 更新={updated} | 消耗 tokens={tok} | 耗时 {dt:.2f}s | ID={ids[0]}")

    elif args.cmd == "import":
        data = json.load(open(args.json_file, "r", encoding="utf-8"))
        entries = data if isinstance(data, list) else [data]
        added, updated, tok, dt, ids = upsert_entries(entries, api_key=args.api_key)
        print(f"[OK] 批量增量入库完成！新增={added}, 更新={updated} | 消耗 tokens={tok} | 耗时 {dt:.2f}s")
        for eid in ids:
            print(f"  - {eid}")

    elif args.cmd == "list":
        items = _load_custom_list()
        print(f"=== 自定义追加知识列表（共 {len(items)} 条）===")
        for x in items:
            print(f"  - [{x.get('id')}] ({x.get('kind')}/{x.get('module')}) {x.get('title')}  [{x.get('updated_at', '')}]")

    elif args.cmd == "delete":
        ok = delete_entry(args.entry_id)
        if ok:
            print(f"[OK] 已删除知识块: {args.entry_id}")
        else:
            print(f"[WARN] 未找到 ID: {args.entry_id}")
            sys.exit(1)


if __name__ == "__main__":
    main()
