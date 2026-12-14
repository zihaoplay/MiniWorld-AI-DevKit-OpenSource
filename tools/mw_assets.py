"""Collection media checks and import reconciliation. Uses the SDK that ships with this skill."""

import hashlib
import json
import os
import re
import sys
import tempfile
import zipfile
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path

TYPES = {".fbx": 16, ".png": 5, ".ogg": 6}


def require(valid, what):
    if not valid:
        raise ValueError(str(what))


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def outside_map(path, root=None):
    path = Path(path).absolute()
    dest = path.resolve()
    require(not path.is_symlink(), f"拒绝写入链接 {path}")
    for parent in [dest, *dest.parents]:
        require(
            not (parent / "resourceList.data").exists() and parent != root, f"输出必须在地图之外 {dest}"
        )
    return path


@contextmanager
def output(path):
    path = outside_map(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as f:
        tmp = Path(f.name)
    try:
        yield tmp
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def write(path, data):
    with output(path) as tmp:
        tmp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf8"
        )


def files(folder, manifest=None):
    folder = Path(folder).resolve(strict=True)
    require(folder.is_dir(), folder)
    found = {}
    for p in sorted(folder.rglob("*")):
        if p.suffix.lower() not in TYPES or not p.is_file():
            continue
        rel = p.relative_to(folder)
        if any(i.lower().endswith(".fbm") for i in rel.parts[:-1]):
            continue
        require(p.resolve().is_relative_to(folder), p)
        found[rel.as_posix()] = p
    require(found, "未找到 FBX、PNG 或 OGG")
    if manifest:
        doc = read(manifest)
        if isinstance(doc, list):
            src = {}
            for row in doc:
                for key, digest in zip(("body", "icon"), row["sha256"], strict=True):
                    hits = [name for name, p in found.items() if p.name == row[key]]
                    require(len(hits) == 1 and hits[0] not in src, row[key])
                    src[hits[0]] = digest
        else:
            src = doc["files_sha256"]
        require(set(src) == set(found), f"目录与清单不一致 {sorted(set(src) ^ set(found))[:12]}")
        for name, p in found.items():
            require(sha(p) == src[name].lower(), f"SHA256 不匹配 {name}")
    return found


def meta(e):
    m = e.get("meta") or {}
    if isinstance(m, str):
        try:
            m = json.loads(m)
        except ValueError:
            return {}
    return m if isinstance(m, dict) else {}


def norm(label):
    s = str(label or "").replace("\\", "/").rsplit("/", 1)[-1].strip().casefold()
    return s.rsplit(".", 1)[0] if Path(s).suffix in TYPES else s


def pair(local, infos, aliases=None):
    aliases = aliases or {}
    require(not set(aliases) - set(local), "别名表包含未知文件")
    lut = defaultdict(set)
    for name, p in local.items():
        kind = TYPES[p.suffix.lower()]
        labels = aliases.get(name, [])
        if isinstance(labels, str):
            labels = [labels]
        for token in [p.name, hashlib.md5(p.read_bytes(), usedforsecurity=False).hexdigest(), *labels]:
            require(norm(token), name)
            lut[kind, norm(token)].add(name)
    candidates = defaultdict(list)
    rejected = []
    counts = Counter(v.get("id") for v in infos)
    for e in infos:
        k = e.get("Type")
        if k not in TYPES.values():
            continue
        hits = set()
        for fields in (e, meta(e)):
            for key in ("Name", "name", "fileName", "srcMd5", "md5"):
                hits.update(lut.get((k, norm(fields.get(key))), ()))
        if not hits:
            continue
        sid = str(e.get("id", ""))
        if not (
            re.fullmatch(r"s_\d+", sid)
            and counts[sid] == 1
            and e.get("status", 0) == 0
            and re.match(r"AssetId://" + sid[2:] + r"(?!\d)", str(e.get("sId", "")))
        ):
            rejected.append(dict(id=sid, files=sorted(hits)))
            continue
        for key in hits:
            candidates[key].append(sid)
    used = Counter(v for group in candidates.values() for v in group)
    ok = {k: v[0] for k, v in candidates.items() if len(v) == 1 and used[v[0]] == 1}
    missing = sorted(set(local) - set(candidates))
    multi = {k: v for k, v in candidates.items() if k not in ok}
    return dict(
        ok=not missing and not multi,
        matched=ok,
        missing=missing,
        ambiguous=multi,
        rejected=rejected,
        summary=dict(files=len(local), matched=len(ok), missing=len(missing), ambiguous=len(multi)),
    )


def audit(args):
    local = files(args.dir, args.manifest)
    hashes = {}
    details = {}
    samples = defaultdict(list)
    issues = []
    for name, p in local.items():
        hashes[name] = sha(p)
        ext = p.suffix.lower()
        info = details[name] = dict(size=p.stat().st_size)
        try:
            if ext == ".png":
                from PIL import Image

                with Image.open(p) as im:
                    im.load()
                    require(im.format == "PNG", "不是 PNG")
                    rgba = im.convert("RGBA")
                    a = rgba.getchannel("A")
                    box = a.getbbox()
                    info.update(mode=im.mode, dimensions=im.size, alpha=a.getextrema(), bounds=box)
                    require(box, "全透明")
                    if args.icons:
                        require(
                            im.mode == "RGBA"
                            and a.getextrema() == (0, 255)
                            and im.size[0] == im.size[1] in args.icons,
                            "图标尺寸或透明度不符",
                        )
                        require(
                            min(box[0], box[1], im.width - box[2], im.height - box[3]) > 0, "图标触边"
                        )
                    fingerprint = hashlib.sha256(str(im.size).encode() + rgba.tobytes()).hexdigest()
            elif ext == ".ogg":
                import numpy as np
                import soundfile as sf
                from scipy.signal import resample_poly

                with sf.SoundFile(p) as data:
                    require(data.format == "OGG" and data.subtype == "VORBIS", "需要 Ogg Vorbis")
                    y = data.read(dtype="float32", always_2d=True)
                    sr = data.samplerate
                require(len(y) > 0 and np.isfinite(y).all() and np.any(y), "空白或非有限音频")
                peak = float(np.max(np.abs(resample_poly(y, 4, 1, axis=0))))
                info.update(
                    channels=y.shape[1],
                    rate=sr,
                    duration=round(len(y) / sr, 4),
                    peak_dbtp=round(float(20 * np.log10(peak)), 3),
                    rms_db=round(float(10 * np.log10(np.mean(y.astype(float) ** 2))), 3),
                )
                if args.audio:
                    require(sr == 44100 and y.shape[1] == 1 and peak < 1, "单声道、采样率或峰值不符")
                fingerprint = hashlib.sha256(str((sr, y.shape)).encode() + y.tobytes()).hexdigest()
            else:
                with p.open("rb") as f:
                    header = f.read(27)
                require(
                    header[:23] == b"Kaydara FBX Binary  \x00\x1a\x00" and len(header) == 27,
                    "无效二进制 FBX 头",
                )
                info["version"] = int.from_bytes(header[23:27], "little")
                require(info["version"] == 7400, "需要 FBX 7.4")
                fingerprint = hashes[name]
            samples[ext, fingerprint].append(name)
        except (OSError, ValueError, RuntimeError) as err:
            issues.append(f"{name} {err}")
    repeats = [names for names in samples.values() if len(names) > 1]
    if args.unique and repeats:
        issues.append("存在重复媒体")
    record = dict(
        ok=not issues,
        summary=dict(
            files=len(local),
            types=Counter(p.suffix.lower() for p in local.values()),
            duplicates=len(repeats),
            errors=len(issues),
        ),
        files_sha256=hashes,
        details=details,
        duplicates=repeats,
        errors=issues,
    )
    if args.zip and not issues:
        with output(args.zip) as tmp:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as z:
                for name, p in local.items():
                    z.write(p, "IMPORT/" + name)
            with zipfile.ZipFile(tmp) as z:
                require(z.testzip() is None and len(z.namelist()) == len(hashes), "ZIP 校验错误")
                for n, h in hashes.items():
                    require(hashlib.sha256(z.read("IMPORT/" + n)).hexdigest() == h, n)
            record["zip_sha256"] = sha(tmp)
    return record


def register(sub):
    def command(name, help, needs_map=False):
        p = sub.add_parser(name, help=help, description=help)
        p.set_defaults(collection=True)
        p.add_argument("--report", help="地图外 JSON 报告，省略则输出到控制台")
        if needs_map:
            p.add_argument("--map", required=True, help="地图号或包含 resourceList.data 的目录")
        return p

    audit_p = command("audit-assets", "核对 FBX 文件头、透明 PNG、OGG 波形、摘要和导入 ZIP")
    match = command("match-imports", "只读匹配导入文件与地图中的真实媒体编号", True)
    for p in (audit_p, match):
        p.add_argument("--dir", required=True)
        p.add_argument("--manifest", help="含 files_sha256 的清单，或含 body、icon、sha256 的配对清单")
    audit_p.add_argument("--zip", help="通过检查后导出导入 ZIP")
    audit_p.add_argument("--icons", nargs="+", type=int, help="严格 RGBA 正方形图标允许的边长")
    audit_p.add_argument(
        "--audio", action="store_true", help="要求 44.1 kHz 单声道，四倍过采样峰值低于 0 dB"
    )
    audit_p.add_argument("--unique", action="store_true", help="重复媒体视为错误")
    match.add_argument("--aliases", help="JSON，相对文件名映射到编辑器别名列表")
    clips = command("map-clips", "按源动作名批量核对已导入模型的真实动画槽位", True)
    clips.add_argument("--manifest", required=True)
    clips.add_argument("--cache", help="本地导入缓存目录")
    check = command("check-items", "只读批量检查原生道具登记、引用、缩略图及依赖", True)
    check.add_argument("--record", required=True)
    check.add_argument("--clips", help="map-clips 生成的 JSON")
    check.add_argument("--csv", help="输出道具编号对照表")
    swap = command("replace-models", "预演或应用指定道具的静态外观模型替换", True)
    swap.add_argument("--plan", required=True)
    swap.add_argument("--apply", action="store_true", help="写入前需确认已授权目标地图和替换范围")
    swap.add_argument("--backup-dir", help="实际应用时指定地图外备份父目录")


def run(a, cli):
    try:
        for key, ext in [("report", ".json"), ("csv", ".csv"), ("zip", ".zip")]:
            out = getattr(a, key, None)
            if not out:
                continue
            p = outside_map(out)
            require(p.suffix.lower() == ext and not p.is_dir(), f"输出文件应使用 {ext}")
            for src in ["manifest", "record", "aliases", "plan", "clips"]:
                path = getattr(a, src, None)
                require(not path or p.resolve() != Path(path).resolve(), "禁止覆盖输入清单")
        if a.cmd == "audit-assets":
            report = audit(a)
        else:
            from mw_items import Map, check_items, map_clips, replace_models

            m = Map(cli.resolve_map_dir(a.map))
            if re.fullmatch(r"w?\d+", a.map):
                require(a.map.lstrip("w") == m.id, "指定地图号与实际地图不符")
            if a.cmd == "match-imports":
                report = pair(files(a.dir, a.manifest), m.infos, read(a.aliases) if a.aliases else None)
            elif a.cmd == "map-clips":
                report = map_clips(
                    m, read(a.manifest), Path(a.cache) if a.cache else cli._animation_upload_dir(), cli
                )
            elif a.cmd == "replace-models":
                report = replace_models(m, read(a.plan), a, cli)
            else:
                report = check_items(m, read(a.record), read(a.clips) if a.clips else None, a.csv)
            report["map"] = m.id
        if a.report:
            write(a.report, report)
            print(
                json.dumps(
                    {"ok": report["ok"], "report": a.report, **report["summary"]}, ensure_ascii=False
                )
            )
        else:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 2
    except Exception as e:
        print(f"[FAIL] {type(e).__name__} {e}", file=sys.stderr)
        return 2
