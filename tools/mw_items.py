"""Read-only checks for batches of Mini World collectibles and scoped visual revisions."""

import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

from mw_assets import meta, norm, output, outside_map, require, sha, write

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sdk"))
import creature_sdk as core
import gun_sdk as sdk

ITEMS = Path("ugc/scene/prefabs/item")
ALLOC = Path("ugc/scene/allocatedids.json")
RL = "resourceList.data"


def value(c, key):
    v = c.get(key)
    return v.get("value") if isinstance(v, dict) and "__type__" in v else v


def unpack(path):
    members = core.read_zc_container(str(path))
    parts = dict(members)
    require(
        len(members) == 2 and set(parts) == {"desc.json", path.name}, f"容器有额外或缺少的成员 {path}"
    )
    return json.loads(parts["desc.json"]), core.MiniBinV2Decoder(parts[path.name]).read_val()


def single(rows, key):
    require(len(rows) == 1, f"{key} 期望唯一条目，实际 {len(rows)}")
    return rows[0]


def component(tree, name):
    return single([o["properties"] for o in tree["root"]["components"] if o["name"] == name], name)


class Map:
    def __init__(self, path):
        self.path = Path(path).resolve(strict=True)
        self.desc, self.data = unpack(self.path / RL)
        self.id = str(self.data["mapId"])
        require(
            self.id.isdigit()
            and (not re.fullmatch(r"w\d+", self.path.name) or self.path.name == "w" + self.id),
            "地图号与目录不一致",
        )
        self.infos = self.data["resouceInfos"]
        self.by_id = defaultdict(list)
        for entry in self.infos:
            self.by_id[entry.get("id")].append(entry)
        self.deps = {}

    def get(self, key, kind=None):
        e = single(self.by_id[key], key)
        if kind is not None:
            require(e["Type"] == kind, f"{key} 类型不符")
        if key.startswith("s_"):
            require(
                re.fullmatch(r"s_\d+", key)
                and e.get("status", 0) == 0
                and re.match(r"AssetId://" + key[2:] + r"(?!\d)", str(e.get("sId", ""))),
                f"{key} 导入状态或 sId 异常",
            )
        return e

    def dep(self, key):
        if key not in self.deps:
            self.deps[key] = sdk.extract_asset_depend_str(
                str(self.path), key, resource_infos=self.infos
            )
        return self.deps[key]

    def indexes(self):
        self.ids = defaultdict(list)
        for row in core.decode_allocatedids(str(self.path / ALLOC))[0]["itemIds"]:
            self.ids[row["resid"]].append(row["id"])
        self.counts = Counter(n for v in self.ids.values() for n in v)
        self.lang = [
            json.loads(core.elkr_decode((self.path / f"string/38_{j}.t").read_text(encoding="utf8")))
            for j in range(2)
        ]

    def item(self, rid):
        require(re.fullmatch(r"r2_" + self.id + r"_\d+", rid), f"道具不属于目标地图 {rid}")
        e = self.get(rid, 7)
        file = self.path / ITEMS / (rid + ".uprefab")
        d, b = unpack(file)
        require(
            d["id"] == b["uuid"] == rid
            and e["pType"] == 2
            and e["fSize"] == file.stat().st_size < 65536,
            "编号或 fSize 不符",
        )
        require(
            b["name"] == e["Name"] == b["root"]["name"] == self.lang[1][rid + "?n"]
            and self.lang[0][rid + "?n"] == "1",
            "名称或标签不符",
        )
        runtime = single(self.ids[rid], rid)
        require(self.counts[runtime] == 1, "运行时编号重复")
        require(
            file.with_suffix(".png_").read_bytes().startswith(b"\x89PNG\r\n\x1a\n"), "缺少 PNG 缩略图"
        )
        return d, b, runtime


def ordered(paths):
    def timekey(p):
        st = p.stat()
        return getattr(st, "st_birthtime_ns", st.st_ctime_ns)

    stamps = [timekey(p) for p in paths]
    if len(set(stamps)) == len(stamps):
        return sorted(paths, key=timekey), "birthtime"
    require(os.name == "nt", "创建时间相同且缺少独立顺序证据")
    journal = {}
    for p in paths:
        raw = subprocess.check_output(
            ["fsutil", "usn", "readdata", str(p)], creationflags=subprocess.CREATE_NO_WINDOW
        )
        hit = re.search(rb"(?i)\bUsn\s*:\s*(0x[0-9a-f]+)", raw)
        require(hit, "无法确认 USN 顺序")
        journal[p] = int(hit[1], 16)
    order = sorted(paths, key=journal.get)
    seq = [p.stat().st_ino % (1 << 48) for p in order]
    require(
        len(set(journal.values())) == len(paths)
        and seq == sorted(set(seq))
        and [timekey(p) for p in order] == sorted(stamps),
        "USN、文件序号和时间证据冲突",
    )
    return order, "birthtime+usn+file-index"


def map_clips(m, doc, cache, cli):
    # Only attribute a slot when all exported animation names for that asset are accounted for.
    rows = doc["skins"]
    require(rows and cache.is_dir(), "缺少动作清单或缓存")
    hits = defaultdict(list)
    for e in m.infos:
        if e.get("Type") == 16:
            hits[norm(e.get("Name"))].append(e)
    result = {}
    errors = {}
    seen = {}
    for name, spec in rows.items():
        try:
            asset = spec["files"]["body"]
            entry = (
                m.get(asset, 16) if re.fullmatch(r"s_\d+", asset) else single(hits[norm(asset)], asset)
            )
            sid = entry["id"]
            m.get(sid, 16)
            source = spec["source_actions"]
            num = sum(v["resType"] == 16 for v in meta(entry)["dependInfo"])
            require(
                num == len(source) > 0 and len(set(source.values())) == num, "源动作数与模型依赖不符"
            )
            matches = {}
            paths = []
            for _, label, fn in cli._read_compiled_gun_anims(entry, cache, m.desc["owner"]):
                roles = [
                    role
                    for role, v in source.items()
                    if label == v or label.endswith(("_" + v, "|" + v))
                ]
                if not roles:
                    continue
                role = single(roles, label)
                require(role not in matches, f"重复动作 {label}")
                matches[role] = (label, fn)
                paths.append(cache / fn)
            require(set(matches) == set(source), f"缺少 {set(source) - set(matches)}")
            order, evidence = ordered(paths)
            clips = []
            for i, p in enumerate(order):
                require(p.name not in seen, "缓存也被另一模型匹配 " + seen.get(p.name, ""))
                role = single([r for r, (_, f) in matches.items() if f == p.name], p.name)
                clips.append(dict(role=role, label=matches[role][0], cache=p.name, slot=str(1000 + i)))
            for p in paths:
                seen[p.name] = name
            result[name] = dict(sid=sid, createTime=entry["createTime"], clips=clips, evidence=evidence)
        except Exception as exc:
            errors[name] = str(exc)
    return dict(
        ok=not errors,
        models=result,
        errors=errors,
        summary=dict(
            models=len(result), clips=sum(len(x["clips"]) for x in result.values()), errors=len(errors)
        ),
    )


def anchors(model):
    return [e.get("value", e) for e in (value(model, "anchorMeshGroup") or [])]


def check_one(m, row, clips):
    rid = row["rid"]
    d, b, rt = m.item(rid)
    reg = m.get(rid)
    for key, v in [
        ("runtime", rt),
        ("name", b["name"]),
        ("size", reg["fSize"]),
        ("copyid", b["copyid"]),
    ]:
        require(row.get(key, v) == v, f"{key} 与记录不符")
    model = component(b, "Model")
    item = component(b, "ItemEdit")
    components = {c["name"]: c["properties"] for c in b["root"]["components"]}
    expected = 119 if "GunEdit" in components else 39
    require(reg["FolderIdx"] == expected, "FolderIdx 不符")
    imported = {}

    def bind(key, asset, kind, prefix=""):
        if isinstance(asset, str) and asset.startswith(prefix + "s_"):
            sid = asset.removeprefix(prefix)
            m.get(sid, kind)
            if kind != 6:
                require(d["dependIds"].count(m.dep(sid)) == 1, f"{key} 依赖不符")
            imported[key] = sid

    bind("body", value(model, "model"), 16, "UGCGameObject_")
    bind("icon", value(item, "icon"), 5, "8_")
    if "body" in imported:
        require(value(model, "useCustomModel") is True, "未启用模型")
    if "icon" in imported:
        require(value(item, "customicon") is True, "未启用图标")
    for n, anchor in enumerate(anchors(model)):
        bind("frame" if n == 0 else f"frame{n + 1}", value(anchor, "model"), 16, "UGCGameObject_")
    settings = components.get("GunEdit", {})
    for key, field in [
        ("mark", "scopeXPic"),
        ("shot", "soundFire"),
        ("renew", "soundReloadPhase2"),
        ("renew_empty", "soundReloadPhase2Empty"),
        ("equip", "soundEquip"),
    ]:
        bind(key, value(settings, field), 5 if key == "mark" else 6, "8_" if key == "mark" else "")
    for key, sid in row.get("files", {}).items():
        require(imported.get(key) == sid, f"{key} 资源不符")
    partner = value(settings, "bulletId")
    if isinstance(partner, str) and partner.startswith("r2_"):
        m.get(partner, 7)
        single(m.ids[partner], partner)
        require(d["dependIds"].count(m.dep(partner)) == 1, "配套道具依赖不符")
    else:
        partner = None
    require(row.get("energy", partner) == partner, "配套关系不符")
    for key, path in row.get("expect", {}).items():
        group, field = key.split(".", 1)
        require(field in components[group] and value(components[group], field) == path, key + " 不符")
    slots = row.get("slots", {})
    if clips is not None and (slots or row.get("code") in clips["models"]):
        rec = clips["models"][row["code"]]
        require(
            rec["sid"] == imported["body"] and rec["createTime"] == m.get(rec["sid"])["createTime"],
            "动作报告版本不符",
        )
        compiled = {v["role"]: v["slot"] for v in rec["clips"]}
        require(compiled and (not slots or slots == compiled), "动作表与导入槽位不符")
        slots = compiled
    for key, field in [
        ("shoot", "gunFire"),
        ("reload", "gunReloadPhase2"),
        ("reload_empty", "gunReloadPhase2Empty"),
    ]:
        if key in slots:
            require(str(value(settings, field)) == str(slots[key]), field + " 槽位不符")
    return dict(rid=rid, name=b["name"], runtime=rt, files=imported, energy=partner, size=reg["fSize"])


def check_items(m, doc, clips=None, csv_file=None):
    m.indexes()
    rows = doc["items"] if isinstance(doc, dict) else doc
    require(
        rows and (not isinstance(doc, dict) or str(doc.get("map", m.id)) == m.id), "空记录或地图号不符"
    )
    if clips is not None:
        require(clips["ok"] and str(clips["map"]) == m.id, "动作报告未通过或地图号不符")
    if clips is not None:
        require(
            clips["models"] and set(clips["models"]) <= {r.get("code") for r in rows},
            "动作报告与装配记录的款号不匹配",
        )
    require(len({row["rid"] for row in rows}) == len(rows), "清单中有重复道具")
    passed = []
    errors = {}
    for row in rows:
        try:
            passed.append(check_one(m, row, clips))
        except Exception as e:
            errors[row["rid"]] = str(e)
    links = Counter(r["energy"] for r in passed if r["energy"])
    if isinstance(doc, dict) and "links" in doc and links != doc["links"]:
        errors["links"] = "系列配套计数与记录不符"
    if csv_file and not errors:
        with output(csv_file) as f, f.open("w", encoding="utf-8-sig", newline="") as stream:
            w = csv.writer(stream)
            w.writerow(["名称", "道具编号", "运行时编号", "配套道具", "主模型", "附属模型", "图标"])
            for r in passed:
                name = r["name"]
                if name.lstrip().startswith(("=", "+", "-", "@")):
                    name = "'" + name
                w.writerow(
                    [
                        name,
                        r["rid"],
                        r["runtime"],
                        r["energy"],
                        *(r["files"].get(k) for k in ["body", "frame", "icon"]),
                    ]
                )
    return dict(
        ok=not errors,
        items=passed,
        links=links,
        errors=errors,
        client_test="pending",
        summary=dict(items=len(rows), verified=len(passed), errors=len(errors)),
    )


def snapshot(path):
    hashes = {}
    for f in path.rglob("*"):
        require(
            not f.is_symlink()
            and not getattr(f, "is_junction", lambda: False)()
            and f.resolve().is_relative_to(path),
            f"地图中存在链接 {f}",
        )
        if not f.is_file():
            continue
        require(f.suffix.lower() not in (".tmp", ".bak"), f"发现临时文件 {f}")
        hashes[f.relative_to(path).as_posix()] = sha(f)
    return hashes


def propose(m, plan, stamp):
    require(str(plan["map"]) == m.id and plan["changes"], "地图号不符或没有替换项")
    m.indexes()
    result = {}
    for change in plan["changes"]:
        rid, old, new = (change[k] for k in ("rid", "old", "new"))
        require(old != new and rid not in result, "同一编号重复更改或新旧资源相同")
        require(all(re.fullmatch(r"s_\d+", key) for key in [old, new]), "需要实际导入的模型 ID")
        for asset in (old, new):
            info = meta(m.get(asset, 16))
            require(
                info.get("isDynamic") == 0
                and info.get("dependInfo")
                and not any(it.get("resType") == 16 for it in info["dependInfo"]),
                f"仅支持已导入的静态外观 {asset}",
            )
        d, b, rt = m.item(rid)
        model = component(b, "Model")
        refs = [model, *anchors(model)]
        hit = single(
            [ref for ref in refs if value(ref, "model") == "UGCGameObject_" + old], rid + " 旧模型"
        )
        dep = d["dependIds"]
        require(
            not any(x.startswith(new + "|") for x in dep) and dep.count(m.dep(old)) == 1,
            "新模型已存在或旧依赖不完整",
        )
        sdk._set_prop(hit, "model", "UGCGameObject_" + new)
        require(not re.search(re.escape(old) + r"(?!\d)", str(b)), "仍有其他旧引用")
        dep[dep.index(m.dep(old))] = m.dep(new)
        d["cTime"] = b["modifytime"] = stamp
        result[rid] = (d, b, rt)
    return result


def replace_models(m, plan, args, cli):
    stamp = int(time.time())
    report = dict(
        ok=True,
        summary=dict(items=len(plan["changes"]), mode="preview"),
        changes=plan["changes"],
        client_test="pending",
    )
    propose(m, plan, stamp)
    if not args.apply:
        return report
    require(args.backup_dir, "--apply 需要 --backup-dir")
    launcher = cli.find_launcher_dir()
    require(launcher, "未找到启动器日志目录")
    log = str(launcher / "GameApp.log")

    def gate():
        sdk.verify_map_closed(log)

    gate()
    base = m.path
    parent = outside_map(args.backup_dir, base).resolve()
    parent.mkdir(parents=True, exist_ok=True)
    original = snapshot(base)
    folder = Path(tempfile.mkdtemp(prefix="models_" + m.id + "_", dir=parent))
    print(f"地图外备份目录 {folder}", file=sys.stderr)
    before = folder / "before" / base.name
    work = folder / "stage" / base.name
    shutil.copytree(base, before)
    require(snapshot(before) == original == snapshot(base), "备份期间地图有变化")
    prior = Map(before)
    require(prior.id == m.id, "备份地图号不符")
    proposed = propose(prior, plan, stamp)
    shutil.copytree(before, work)
    write(folder / "plan.json", plan)
    expected = {RL}
    for rid, (d, b, rt) in proposed.items():
        key = ITEMS / (rid + ".uprefab")
        expected.add(key.as_posix())
        reg = prior.get(rid)
        require(reg["FolderIdx"] in (39, 119), "不支持此类道具")
        encoded = core.encode_minibin_v2(b, strict_c_int10=False)
        require(core.MiniBinV2Decoder(encoded).read_val() == b, "预制体回读失败")
        runtime, size = sdk.register_item_to_map(
            str(work),
            rid=rid,
            name=b["name"],
            uprefab_bin=encoded,
            uprefab_desc=json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode(),
            icon_png_bytes=(before / key).with_suffix(".png_").read_bytes(),
            folder_idx=reg["FolderIdx"],
            ts=stamp,
            log_path=log,
        )
        require(runtime == rt and size < 65536, "编号改变或文件超限")
        reg.update(fSize=size, createTime=stamp)
    prior.desc["cTime"] = stamp
    staged = Map(work)
    staged.indexes()
    require(
        staged.lang == prior.lang
        and core.decode_allocatedids(str(before / ALLOC))
        == core.decode_allocatedids(str(work / ALLOC)),
        "索引值改变",
    )
    for p in (ALLOC, "string/38_0.t", "string/38_1.t"):
        core.atomic_write_bytes(str(work / p), (before / p).read_bytes())
    after = snapshot(work)
    require(after.keys() == original.keys(), "文件数量或名称改变")
    delta = {k: v for k, v in after.items() if v != original[k]}
    require(set(delta) == expected, "存在预期范围外的改动或遗漏")

    def verify(path):
        require(snapshot(path) == after, "与副本摘要不一致")
        current = Map(path)
        current.indexes()
        require(prior.data == current.data and prior.desc == current.desc, "资源表出现额外变更")
        for rid, obj in proposed.items():
            require(current.item(rid) == obj, f"道具回读失败 {rid}")

    verify(work)
    write(folder / "hashes.json", dict(before=original, changed=delta))
    publish(base, before, work, original, delta, gate, verify)
    report["summary"].update(mode="applied", changed_files=len(delta), backup=str(before))
    report["items"] = [
        dict(rid=rid, runtime=obj[2], size=prior.get(rid)["fSize"]) for rid, obj in proposed.items()
    ]
    return report


def publish(base, before, work, original, delta, gate, verify):
    require(snapshot(base) == snapshot(before) == original, "原地图超过备份版本")
    applied = []

    def put(key, data):
        gate()
        target = base / key
        require(target.resolve() == target and not Path(str(target) + ".tmp").exists(), target)
        try:
            core.atomic_write_bytes(str(target), data)
        except BaseException:
            Path(str(target) + ".tmp").unlink(missing_ok=True)
            raise

    try:
        for key in sorted(delta, key=lambda k: (k == RL, k in original, k)):
            require(
                (sha(base / key) if (base / key).exists() else None) == original.get(key)
                and sha(work / key) == delta[key],
                "提交期间文件改变",
            )
            put(key, (work / key).read_bytes())
            applied.append(key)
        verify(base)
    except BaseException as err:
        pending = []
        for key in reversed(applied):
            try:
                require(sha(base / key) == delta[key] and (base / key).resolve() == base / key, key)
                if key in original:
                    require(sha(before / key) == original[key], key)
                    put(key, (before / key).read_bytes())
                else:
                    gate()
                    (base / key).unlink()
            except Exception:
                pending.append(key)
        if pending:
            raise RuntimeError(f"回滚未完成 {pending}，备份 {before}") from err
        raise


def install_batch(map_dir, records, backup_dir, *, apply=False, log_path=None):
    """New native SDK records in dependency order. Records must have been built for this exact map."""
    import mw_cli

    if log_path is None:
        launcher = mw_cli.find_launcher_dir()
        require(launcher, "未找到启动器")
        log_path = launcher / "GameApp.log"

    def gate():
        sdk.verify_map_closed(str(log_path))

    gate()
    base = Path(map_dir).resolve(strict=True)
    records = list(records)
    require(records and (base / RL).is_file(), "空道具列表或缺少资源表")
    parent = outside_map(backup_dir, base).resolve()
    parent.mkdir(parents=True, exist_ok=True)
    original = snapshot(base)
    folder = Path(tempfile.mkdtemp(prefix="items_", dir=parent))
    before = folder / "before" / base.name
    work = folder / "stage" / base.name
    shutil.copytree(base, before)
    require(snapshot(before) == original == snapshot(base), "备份期间地图有变化")
    prior = Map(before)
    shutil.copytree(before, work)
    expected = {RL, ALLOC.as_posix(), "string/38_0.t", "string/38_1.t"}
    saved = {}
    ts = int(time.time())
    previous = core.decode_allocatedids(str(before / ALLOC))[0]
    used = {e["resid"] for e in previous.get("itemIds", [])}
    for record in records:
        row = {
            k: record[k]
            for k in ("rid", "name", "uprefab_bin", "uprefab_desc", "icon_png_bytes", "folder_idx")
        }
        rid = row["rid"]
        require(
            re.fullmatch(r"r2_" + prior.id + r"_\d+", rid)
            and rid not in used
            and rid not in prior.by_id
            and rid not in saved,
            rid,
        )
        for ext in (".uprefab", ".png_"):
            key = ITEMS / (rid + ext)
            require(not (work / key).exists(), f"道具文件已存在 {key}")
            expected.add(key.as_posix())
        b = core.MiniBinV2Decoder(row["uprefab_bin"]).read_val()
        d = json.loads(row["uprefab_desc"])
        require(
            d["id"] == b["uuid"] == rid
            and str(d["owner"]) == str(prior.desc["owner"]) == str(b["uin"]),
            "道具编号或所有者不匹配",
        )
        require(row["folder_idx"] in (39, 119), rid)
        rt, size = sdk.register_item_to_map(str(work), **row, ts=ts, log_path=str(log_path))
        require(size < 65536, rid)
        saved[rid] = (d, b, rt)
    after = snapshot(work)
    delta = {k: h for k, h in after.items() if h != original.get(k)}
    require(set(delta) == expected and set(original) <= set(after), "副本包含额外改动或缺失注册文件")

    def verify(path):
        require(snapshot(path) == after, "与副本摘要不一致")
        m = Map(path)
        m.indexes()
        require(
            m.infos[: len(prior.infos)] == prior.infos
            and len(m.infos) == len(prior.infos) + len(saved),
            "已有资源改变",
        )
        for v in previous.get("itemIds", []):
            require(m.ids[v["resid"]] == [v["id"]], "已有编号改变")
        for i, lang in enumerate(m.lang):
            p = before / f"string/38_{i}.t"
            if p.is_file():
                for k, v in json.loads(core.elkr_decode(p.read_text(encoding="utf8"))).items():
                    require(k == "fileStrNum" or lang.get(k) == v, "已有文字索引改变")
        rows = []
        for rid, obj in saved.items():
            require(m.item(rid) == obj, rid)
            rows.append(check_one(m, dict(rid=rid), None))
        return rows

    rows = verify(work)
    write(folder / "hashes.json", dict(before=original, changed=delta))
    if apply:
        publish(base, before, work, original, delta, gate, verify)
    report = dict(
        map=prior.id,
        mode="applied" if apply else "stage",
        items=rows,
        backup=str(before),
        stage=str(work),
        changed_files=len(delta),
        client_test="pending",
    )
    write(folder / "record.json", report)
    return report
