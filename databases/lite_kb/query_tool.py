# -*- coding: utf-8 -*-
"""
迷你世界 3.0 离线统一知识检索 CLI (纯本地零 API Key 毫秒级检索)
=================================================================
用法（直接发给 Codex / 任意 AI 即可无记忆查表）：
  python kb/query_tool.py api "Backpack PlayShortCutItemParticle" --top 5
  python kb/query_tool.py exp "adsOffset 开镜 镂空 晃动" --top 4
  python kb/query_tool.py particle "能量 蓝 电 循环" --loop-only --top 15
  python kb/query_tool.py all "枪身 粒子 特效" --top 5
"""
import argparse
import json
import os
import re

KB_DIR = os.path.dirname(os.path.abspath(__file__))


def tokenize(text: str):
    text = text.lower()
    words = re.findall(r"[a-z0-9_]+|[\u4e00-\u9fff]+", text)
    toks = []
    for w in words:
        if re.match(r"^[a-z0-9_]+$", w):
            toks.append(w)
            for part in re.split(r"_+", w):
                if len(part) >= 2:
                    toks.append(part)
        else:
            toks.append(w)
            for n in (2, 3):
                for i in range(max(0, len(w) - n + 1)):
                    toks.append(w[i:i + n])
            for ch in w:
                toks.append(ch)
    return list(dict.fromkeys(toks))


def score_text(q_toks, raw_q: str, hay: str, title: str = "") -> float:
    hl = hay.lower()
    tl = title.lower()
    ql = raw_q.lower().strip()
    sc = 0.0
    if ql and ql in tl:
        sc += 25.0
    elif ql and ql in hl:
        sc += 12.0
    for t in q_toks:
        w = 4.0 if len(t) >= 3 else (2.0 if len(t) == 2 else 0.5)
        if t in tl:
            sc += w * 2.2
        if t in hl:
            sc += w
    return sc


def search_api(query: str, top: int = 5, brief: bool = False):
    data = json.load(open(os.path.join(KB_DIR, "api_index_lite.json"), "r", encoding="utf-8"))
    qt = tokenize(query)
    scored = []
    for item in data:
        hay = f"{item['module']} {item['title']} {item['keywords']} {item['body']}"
        s = score_text(qt, query, hay, item["title"])
        if s > 0:
            scored.append((s, item))
    scored.sort(key=lambda x: x[0], reverse=True)
    print(f"=== [3.0 API 离线检索] {query} (Top-{min(top, len(scored))}) ===")
    for i, (s, it) in enumerate(scored[:top], 1):
        print(f"\n[{i}] ({it['kind']}) {it['title']} | 模块={it['module']} | 分={s:.1f}")
        if not brief:
            print(it["body"][:900])


def search_exp(query: str, top: int = 4, brief: bool = False):
    data = json.load(open(os.path.join(KB_DIR, "experiences.json"), "r", encoding="utf-8"))
    qt = tokenize(query)
    scored = []
    for item in data:
        tags = " ".join(item.get("tags", []))
        hay = f"{item['id']} {item['title']} {item.get('symptom','')} {item.get('root_cause','')} {item.get('solution','')} {tags}"
        s = score_text(qt, query, hay, item["title"])
        if s > 0:
            scored.append((s, item))
    scored.sort(key=lambda x: x[0], reverse=True)
    print(f"=== [实战经验避坑库] {query} (Top-{min(top, len(scored))}) ===")
    for i, (s, it) in enumerate(scored[:top], 1):
        print(f"\n[{i}] {it['id']} [{it.get('severity','')}] {it['title']} (分={s:.1f})")
        if not brief:
            print(f"  现象: {it.get('symptom','')}")
            print(f"  根因: {it.get('root_cause','')}")
            print(f"  解法: {it.get('solution','')}")
            print(f"  预防: {it.get('prevention','')}")


def search_particle(query: str, top: int = 15, loop_only: bool = False, trigger_only: bool = True):
    data = json.load(open(os.path.join(KB_DIR, "particles_catalog.json"), "r", encoding="utf-8"))
    qt = tokenize(query)
    scored = []
    for item in data:
        if trigger_only and not item.get("trigger_open"):
            continue
        if loop_only and item.get("play_mode") != "循环":
            continue
        hay = f"{item['id']} {item['name']} {item['category']} {item['play_mode']} {item['effect_file']}"
        s = score_text(qt, query, hay, item["name"])
        if s > 0:
            scored.append((s, item))
    scored.sort(key=lambda x: x[0], reverse=True)
    print(f"=== [官方粒子特效表 2609 条] {query} (Top-{min(top, len(scored))}, loop_only={loop_only}) ===")
    for it in [x[1] for x in scored[:top]]:
        print(f"  ID={it['id']:>5} | {it['name']} | 分类={it['category']} | 模式={it['play_mode']} | 触发器开放={it['trigger_open']}")


def main():
    ap = argparse.ArgumentParser(description="MiniWorld 3.0 Offline Unified KB Search")
    ap.add_argument("domain", choices=["api", "exp", "particle", "all"])
    ap.add_argument("query")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--brief", action="store_true")
    ap.add_argument("--loop-only", action="store_true")
    args = ap.parse_args()

    if args.domain == "api":
        search_api(args.query, args.top, args.brief)
    elif args.domain == "exp":
        search_exp(args.query, args.top, args.brief)
    elif args.domain == "particle":
        search_particle(args.query, args.top, args.loop_only)
    else:
        search_exp(args.query, min(args.top, 3), args.brief)
        print()
        search_api(args.query, min(args.top, 3), args.brief)
        print()
        search_particle(args.query, min(args.top, 8), args.loop_only)


if __name__ == "__main__":
    main()
