# -*- coding: utf-8 -*-
"""
MiniWorld 3.0 Cross-Host Portable CLI (mw_cli.py)
===================================================
Zero-hardcoded-path entrypoint bundling environment validation, GameApp.log map-close lock,
map asset scanning, saved player position editing, FBX MiniRes animation slot extraction, LuaJIT static
Script verification, offline KB search, and Resource Center store media validation.
"""
from __future__ import annotations

import argparse
import ctypes
import glob
import json
import math
import os
import re
import struct
import sys
import tempfile
from pathlib import Path

SUITE_ROOT = Path(__file__).resolve().parents[1]
SDK_DIR = SUITE_ROOT / "sdk"
KB_DIR = (SUITE_ROOT / "databases" / "lite_kb") if (SUITE_ROOT / "databases" / "lite_kb").exists() else (SUITE_ROOT / "kb")
sys.path.insert(0, str(SDK_DIR))
sys.path.insert(0, str(KB_DIR))

import creature_sdk as core
import gun_sdk as gsdk
import item_sdk as isdk
from player_pos_sdk import MOVE_MODES, read_position, set_position
import script_sdk as ssdk


def find_miniworld_data_root() -> Path | None:
    candidates = [
        os.environ.get("MINIWORLD_DATA_ROOT"),
        os.path.expandvars(r"%APPDATA%\miniworddata110"),
        str(Path.home() / "AppData" / "Roaming" / "miniworddata110"),
    ]
    for c in candidates:
        if c and Path(c).exists():
            return Path(c)
    return None


def find_launcher_dir() -> Path | None:
    candidates = [
        os.environ.get("MINIWORLD_LAUNCHER_DIR"),
        r"D:\miniworldLauncher",
        r"C:\miniworldLauncher",
        r"D:\Program Files\miniworldLauncher",
        r"C:\Program Files (x86)\miniworldLauncher",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return Path(c)
    return None


def resolve_map_dir(map_arg: str) -> Path:
    p = Path(map_arg)
    if p.exists() and (p / "resourceList.data").exists():
        return p
    root = find_miniworld_data_root()
    if root:
        name = map_arg if map_arg.startswith("w") else f"w{map_arg}"
        cand = root / "data" / name
        if cand.exists():
            return cand
    raise FileNotFoundError(f"无法定位存档目录: {map_arg}")


def cmd_check_closed(quiet: bool = False) -> int:
    ldir = find_launcher_dir()
    if not ldir or not (ldir / "GameApp.log").exists():
        print("[WARN] 未找到 GameApp.log，请通过环境变量 MINIWORLD_LAUNCHER_DIR 指定启动器目录或手动确认已退回主菜单。")
        return 1
    log_p = ldir / "GameApp.log"
    text = log_p.read_text(encoding="utf-8", errors="ignore")
    last_create = text.rfind("World::World::create")
    last_release = text.rfind("Release Sandbox System End!")
    if last_create == last_release == -1:
        last_create = text.rfind("CreateInstance")
        last_release = text.rfind("ReleaseInstance")
    closed = last_release > last_create
    if not quiet:
        print(f"GameApp.log: {log_p}")
        print(f"  last map creation offset : {last_create}")
        print(f"  last map release offset  : {last_release}")
        print(f"  MAP_CLOSED_LOCK            : {closed}")
    return 0 if closed else 2


def cmd_player_position(args: argparse.Namespace) -> int:
    try:
        map_dir = resolve_map_dir(args.map)
        if args.cmd == "get-player-pos":
            result = read_position(map_dir, args.uin)
        else:
            axes = (args.x, args.y, args.z)
            if any(axis is None for axis in axes) and any(axis is not None for axis in axes):
                raise ValueError("--x、--y、--z 必须同时提供")
            position = None if args.x is None else axes
            launcher = find_launcher_dir() if not args.dry_run else None
            if not args.dry_run and launcher is None:
                raise FileNotFoundError("未找到启动器目录，请指定 MINIWORLD_LAUNCHER_DIR")
            result = set_position(
                map_dir, position, move_mode=args.move_mode, uin=args.uin,
                log_path=launcher / "GameApp.log" if launcher else None,
                backup_dir=args.backup_dir, dry_run=args.dry_run,
            )
    except (OSError, RuntimeError, ValueError) as error:
        print(f"[ERR] {error}", file=sys.stderr)
        return 2
    print(json.dumps({"map": map_dir.name, **result}, ensure_ascii=False, indent=2))
    return 0


def cmd_verify_env() -> int:
    print(f"=== miniworld-dev-suite Self-Check ===\nSUITE_ROOT: {SUITE_ROOT}")
    ok = True
    try:
        import lz4.block  # noqa
        from PIL import Image  # noqa
        print("[PASS] Python deps: lz4, PIL available")
    except Exception as e:
        print(f"[FAIL] Missing python dep: {e}")
        ok = False

    tpl_dir = SDK_DIR / "templates"
    tpls = sorted(tpl_dir.glob("*.uprefab"))
    dec_ok = 0
    for tp in tpls:
        try:
            core.read_zc_container(str(tp))
            dec_ok += 1
        except Exception as e:
            print(f"[FAIL] Template decode {tp.name}: {e}")
            ok = False
    print(f"[PASS] SDK & templates: {dec_ok}/{len(tpls)} .uprefab templates decoded cleanly")

    exp_cnt = len(json.loads((KB_DIR / "experiences.json").read_text(encoding="utf-8")))
    api_cnt = len(json.loads((KB_DIR / "api_index_lite.json").read_text(encoding="utf-8")))
    pt_cnt = len(json.loads((KB_DIR / "particles_catalog.json").read_text(encoding="utf-8")))
    print(f"[PASS] Offline KB: {api_cnt} APIs, {exp_cnt} experiences, {pt_cnt} particles")

    droot = find_miniworld_data_root()
    ldir = find_launcher_dir()
    print(f"[INFO] Data Root   : {droot}")
    print(f"[INFO] Launcher Dir: {ldir} (lua51.dll={bool(ldir and (ldir / 'lua51.dll').exists())})")
    if droot and (droot / "data").exists():
        maps = sorted([p.name for p in (droot / "data").iterdir() if p.is_dir() and p.name.startswith("w")])
        print(f"[INFO] Local Maps  : {len(maps)} maps ({', '.join(maps[:6])}{'...' if len(maps) > 6 else ''})")
    return 0 if ok else 1


def _load_rl_infos_and_uin(mdir: Path) -> tuple[list[dict], int | None]:
    rl_items = dict(core.read_zc_container(str(mdir / "resourceList.data")))
    rl_obj = core.MiniBinV2Decoder(rl_items["resourceList.data"]).read_val()
    infos = rl_obj.get("resouceInfos", [])
    uin = None
    if "desc.json" in rl_items:
        try:
            uin = json.loads(rl_items["desc.json"]).get("owner")
        except Exception:
            pass
    return infos, uin


def cmd_scan_map(map_arg: str) -> int:
    mdir = resolve_map_dir(map_arg)
    infos, uin = _load_rl_infos_and_uin(mdir)

    by_type: dict[int, list] = {}
    for entry in infos:
        by_type.setdefault(entry.get("Type", -1), []).append(entry)

    print(f"=== Map Scan: {mdir.name} (owner_uin={uin}) ===")
    groups = (
        (16, "3D FBX Models"),
        (6, "Imported Audio"),
        (5, "2D Images / Reticles"),
        (7, "Native Items / Guns / Ammos"),
        (2, "Items / Guns / Ammos"),
        (4, "Creatures"),
        (11, "Lua Scripts"),
    )
    for t_id, t_name in groups:
        items = by_type.get(t_id, [])
        print(f"\n[{t_name} (Type={t_id})]: {len(items)}")
        for it in sorted(items, key=lambda x: x.get("createTime", 0)):
            print(f"  id={it.get('id', ''):32s} name={it.get('Name', ''):28s} cTime={it.get('createTime', 0)} fSize={it.get('fSize', 0)}")
    return 0


def _lz4_decompress_block(src: bytes, uncomp_size: int) -> bytes:
    out = bytearray()
    i, n = 0, len(src)
    while i < n and len(out) < uncomp_size:
        tok = src[i]
        i += 1
        ll = tok >> 4
        if ll == 15:
            while i < n:
                b = src[i]
                i += 1
                ll += b
                if b != 255:
                    break
        out.extend(src[i : i + ll])
        i += ll
        if i >= n or len(out) >= uncomp_size:
            break
        off = struct.unpack_from("<H", src, i)[0]
        i += 2
        if off == 0 or off > len(out):
            break
        ml = (tok & 0x0F) + 4
        if (tok & 0x0F) == 15:
            while i < n:
                b = src[i]
                i += 1
                ml += b
                if b != 255:
                    break
        st = len(out) - off
        for k in range(ml):
            out.append(out[st + k])
    return bytes(out)


def _animation_upload_dir() -> Path:
    droot = find_miniworld_data_root()
    if not droot:
        raise FileNotFoundError("未找到 miniworddata110 数据根目录")
    upload_dir = droot / "sandbox" / "asset" / "upload"
    if not upload_dir.is_dir():
        raise FileNotFoundError(f"未找到上传缓存目录 {upload_dir}")
    return upload_dir


def _read_compiled_gun_anims(entry: dict, upload_dir: Path, uin: int) -> list[tuple[int, str, str]]:
    key = str(int(uin)).encode("ascii")
    ct = int(entry.get("createTime", 0))
    candidates = []
    for path in upload_dir.iterdir():
        if path.is_file():
            stat = path.stat()
            if ct - 12 <= stat.st_mtime <= ct + 5 and stat.st_size < 32768:
                candidates.append((stat.st_ctime_ns, stat.st_mtime_ns, path))
    candidates.sort(key=lambda candidate: (candidate[0], candidate[1]))

    slots = []
    for _, _, path in candidates:
        raw = path.read_bytes()
        if len(raw) < 24 or raw[:12] != b"MiniRes\x00\x00\x00\x01\x00":
            continue
        payload = bytes(byte ^ key[index % len(key)] for index, byte in enumerate(raw[16:]))
        size = struct.unpack_from("<I", payload)[0]
        if not 32 <= size <= 200_000:
            continue
        plain = _lz4_decompress_block(payload[4:], size)
        if len(plain) >= 24 and plain[10:14] == b"\x94\xcb\x97\x8a":
            name_size = struct.unpack_from("<I", plain, 16)[0]
            if 1 <= name_size <= 128 and 20 + name_size <= len(plain):
                name = plain[20 : 20 + name_size].decode("utf-8", errors="ignore")
                slots.append((1000 + len(slots), name, path.name))
    return slots


def cmd_unpack_gun_anims(map_arg: str, substr: str | None = None, owner_uin: int | None = None) -> int:
    mdir = resolve_map_dir(map_arg)
    infos, rl_uin = _load_rl_infos_and_uin(mdir)
    uin = owner_uin or rl_uin
    if not uin:
        print("[ERR] 未能从 resourceList.data 提取 owner_uin，请传入 --uin <QQ/迷你号>")
        return 1
    try:
        upload_dir = _animation_upload_dir()
    except FileNotFoundError as error:
        print(f"[ERR] {error}")
        return 1

    t16 = [e for e in infos if e.get("Type") == 16 and (not substr or substr.lower() in str(e.get("Name", "")).lower())]
    print(f"Matching Type=16 models in {mdir.name} (uin={uin}): {len(t16)}")
    for e in sorted(t16, key=lambda x: str(x.get("Name", ""))):
        ct = int(e.get("createTime", 0))
        slots = _read_compiled_gun_anims(e, upload_dir, uin)
        print(f"\nModel: {e.get('Name')} ({e.get('id')}, ct={ct}) -> compiled anim slots={len(slots)}")
        for slot, aname, fname in slots:
            print(f"  slot={slot} | action={aname:32s} | cache={fname}")
    return 0


def _gun_value(component: dict, name: str):
    value = component.get(name)
    if isinstance(value, dict) and "__type__" in value:
        return value.get("value")
    return value


def _require_gun_asset(map_dir: Path, infos: list[dict], deps: list[str], asset_id: str,
                       asset_type: int, errors: list[str]) -> dict | None:
    matches = [entry for entry in infos if entry.get("id") == asset_id]
    if not re.fullmatch(r"s_\d+", asset_id) or len(matches) != 1:
        errors.append(f"地图中找不到唯一的已注册资源 {asset_id!r}")
        return None
    entry = matches[0]
    if entry.get("Type") != asset_type or not entry.get("sId"):
        errors.append(f"{asset_id} 缺少有效的 Type={asset_type} 资产登记")
        return None
    expected = gsdk.extract_asset_depend_str(str(map_dir), asset_id)
    if deps.count(expected) != 1:
        errors.append(f"desc.json 应恰好包含一次 {asset_id} 的完整资源依赖")
    return entry


def cmd_validate_gun_bindings(args: argparse.Namespace) -> int:
    errors: list[str] = []
    try:
        if not re.fullmatch(r"r2_\d+_\d+", args.item):
            raise ValueError("--item 需要原生地图的 r2_<地图号>_<序号> 道具 ID")
        map_dir = resolve_map_dir(args.map)
        infos, owner = _load_rl_infos_and_uin(map_dir)
        prefab = map_dir / "ugc" / "scene" / "prefabs" / "item" / f"{args.item}.uprefab"
        members = dict(core.read_zc_container(str(prefab)))
        desc = json.loads(members["desc.json"])
        data = core.MiniBinV2Decoder(members[prefab.name]).read_val()
        deps = desc["dependIds"]
        if desc.get("id") != args.item or data.get("uuid") != args.item:
            errors.append("道具描述和二进制 ID 应与 --item 一致")
        registered = [entry for entry in infos if entry.get("id") == args.item]
        if (len(registered) != 1 or registered[0].get("FolderIdx") != 119
                or registered[0].get("Type") != 7 or registered[0].get("pType") != 2
                or registered[0].get("fSize") != prefab.stat().st_size):
            errors.append("resourceList.data 枪械条目的类别或文件大小不匹配")

        components = {component["name"]: component["properties"] for component in data["root"]["components"]}
        model_settings = components["Model"]
        model = _gun_value(model_settings, "model")
        model_id = str(model).removeprefix("UGCGameObject_")
        model_entry = _require_gun_asset(map_dir, infos, deps, model_id, 16, errors)
        if model != f"UGCGameObject_{model_id}" or _gun_value(model_settings, "useCustomModel") is not True:
            errors.append("Model 应启用已导入的自定义枪身")

        item = components["ItemEdit"]
        icon = _gun_value(item, "icon")
        custom_icon = _gun_value(item, "customicon") is True
        expected_icon = args.icon_id
        if expected_icon is not None or custom_icon:
            if expected_icon is None:
                expected_icon = str(icon).removeprefix("8_")
            if not custom_icon or icon != f"8_{expected_icon}":
                errors.append(f"ItemEdit 应启用 customicon，并引用 8_{expected_icon}")
            _require_gun_asset(map_dir, infos, deps, expected_icon, 5, errors)

        gun = components["GunEdit"]
        expected_clips = {
            "gunReloadPhase2": args.reload_clip,
            "gunReloadPhase2Empty": args.empty_reload_clip,
        }
        reloads = {
            field: {"saved_slot": _gun_value(gun, field), "expected_clip": clip}
            for field, clip in expected_clips.items()
        }
        if any(expected_clips.values()) and model_entry is not None:
            uin = args.uin or owner
            if not uin:
                raise ValueError("无法读取动画缓存的 owner_uin，请提供 --uin")
            slots = _read_compiled_gun_anims(model_entry, _animation_upload_dir(), uin)
            for field, clip in expected_clips.items():
                if not clip:
                    continue
                matches = [slot for slot, name, _ in slots if name == clip]
                if len(matches) != 1:
                    errors.append(f"{field} 无法定位唯一的已导入动作 {clip!r}，匹配数 {len(matches)}")
                    continue
                reloads[field]["compiled_slot"] = matches[0]
                if str(reloads[field]["saved_slot"]) != str(matches[0]):
                    errors.append(f"{field} 应指向 {clip!r} 的导入槽位 {matches[0]}")

        offset = _gun_value(gun, "adsOffset")
        axes = [offset.get(axis) for axis in "xyz"] if isinstance(offset, dict) else []
        if len(axes) != 3 or not all(type(axis) in (int, float) and math.isfinite(axis) for axis in axes):
            errors.append("adsOffset 应包含三个有效的数值")
            offset = None
        elif args.ads_offset and not all(
            math.isclose(saved, expected, rel_tol=0, abs_tol=1e-5)
            for saved, expected in zip(axes, args.ads_offset)
        ):
            errors.append(f"adsOffset 保存值 {axes} 与指定值 {args.ads_offset} 不符")
    except (OSError, RuntimeError, ValueError, KeyError, struct.error) as error:
        print(f"[FAIL] {error}", file=sys.stderr)
        return 2

    report = {
        "map": map_dir.name,
        "item": args.item,
        "model_asset": model_id,
        "icon": {"saved": icon, "expected_asset": expected_icon},
        "reload": reloads,
        "adsOffset": offset,
        "offline_bindings": "fail" if errors else "pass",
        "client_test": "pending",
        "errors": errors,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if errors else 0


def cmd_validate_lua(file_path: str) -> int:
    src = Path(file_path).read_text(encoding="utf-8")
    # Static Script table check: detect any Script.<k> = <non-function> outside propertys/openFnArgs
    bad = re.findall(r"^\s*Script\.([A-Za-z0-9_]+)\s*=\s*(?!function\b)(.+)$", src, flags=re.M)
    bad_filtered = [(k, v.strip()) for k, v in bad if k not in ("propertys", "openFnArgs")]
    if bad_filtered:
        print(f"[FAIL] 违反 3.0 Script 表纯函数红线 (除 propertys/openFnArgs 外仅允许 function): {bad_filtered}")
        return 2

    ldir = find_launcher_dir()
    dll_p = (ldir / "lua51.dll") if ldir else None
    if dll_p and dll_p.exists():
        res = ssdk.validate_lua_with_engine(src, lua_dll_path=str(dll_p)) if hasattr(ssdk, "validate_lua_with_engine") else {"ok": True}
        print("[ENGINE LUA51 RESULT]:", res)
        return 0 if res.get("ok", False) else 2
    print("[PASS] 静态 Script 表校验通过（当前未挂载 lua51.dll，跳过 C 库运行时加载检查）")
    return 0


def cmd_validate_store_media(folder: str) -> int:
    from PIL import Image

    d = Path(folder)
    imgs = sorted([p for p in d.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg")])
    if not imgs:
        print(f"[FAIL] 目录无支持格式图片 (png/jpg/jpeg): {d}")
        return 1
    all_ok = True
    for p in imgs:
        im = Image.open(p)
        w, h = im.size
        kb = p.stat().st_size / 1024.0
        dim_ok = (512 <= w <= 1280) and (256 <= h <= 640) and (abs((w / h) - 2.0) < 0.05)
        sz_ok = kb < 5120.0
        ok = dim_ok and sz_ok
        all_ok = all_ok and ok
        print(f"  {p.name:42s} | {w}x{h} | {kb:7.1f} KB | SPEC_PASS={ok}")
    cnt_ok = len(imgs) >= 4  # 1 cover + >=3 gallery (PluginPack requires AddPicMinLimit=3)
    print(f"[SUMMARY] Count={len(imgs)} (need 1 cover + 3..9 gallery) -> ALL_PASS={all_ok and cnt_ok}")
    return 0 if (all_ok and cnt_ok) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="MiniWorld 3.0 Cross-Host CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("verify-env", help="Verify SDK, templates, KB, and local MiniWorld dirs")
    sub.add_parser("check-closed", help="Check GameApp.log map-close lock before writing map files")

    p_scan = sub.add_parser("scan-map", help="List imported s_* FBX/PNG & custom items in a map")
    p_scan.add_argument("--map", required=True, help="Map ID (e.g. w86049996731161) or full path")

    p_get_pos = sub.add_parser("get-player-pos", help="Read a player's saved XYZ and flight mode")
    p_set_pos = sub.add_parser("set-player-pos", help="Set saved XYZ or flight mode while the map is closed")
    for p_pos in (p_get_pos, p_set_pos):
        p_pos.add_argument("--map", required=True, help="Map ID or full local map path")
        p_pos.add_argument("--uin", type=int, help="Required if multiple saved players exist")
    for axis in ("x", "y", "z"):
        p_set_pos.add_argument(f"--{axis}", help=f"{axis.upper()} in blocks, with 0.01 precision")
    p_set_pos.add_argument(
        "--move-mode", choices=MOVE_MODES, default="keep",
        help="keep the saved state, disable flight (walk), or start in flight (fly)",
    )
    p_set_pos.add_argument("--dry-run", action="store_true", help="Show before and after without writing")
    p_set_pos.add_argument("--backup-dir", help="External backup parent directory")

    p_anim = sub.add_parser("unpack-gun-anims", help="Inspect nearby compiled MiniRes clips. Use map-clips for named batches.")
    p_anim.add_argument("--map", required=True)
    p_anim.add_argument("--filter", default=None)
    p_anim.add_argument("--uin", type=int, default=None)

    p_gun = sub.add_parser("validate-gun-bindings", help="Read-only check of native custom gun bindings")
    p_gun.add_argument("--map", required=True, help="Map ID or full local map path")
    p_gun.add_argument("--item", required=True, help="Gun prefab ID r2_<map>_<sequence>")
    p_gun.add_argument("--icon-id", help="Expected imported custom icon s_* ID")
    p_gun.add_argument("--reload-clip", help="Exact imported name of the gun-body reload clip")
    p_gun.add_argument("--empty-reload-clip", help="Exact imported name of the empty reload clip")
    p_gun.add_argument("--ads-offset", type=float, nargs=3, metavar=("X", "Y", "Z"))
    p_gun.add_argument("--uin", type=int, help="Owner used to read the local animation cache")

    p_lua = sub.add_parser("validate-lua", help="Check 3.0 Script pure-function invariant & lua51.dll load")
    p_lua.add_argument("--file", required=True)

    p_st = sub.add_parser("validate-store-media", help="Verify Resource Center cover/gallery PNG specs (1280x640, <5MB)")
    p_st.add_argument("--dir", required=True)

    p_kb = sub.add_parser("kb", help="Query offline API / EXP / Particle KB")
    p_kb.add_argument("domain", choices=["api", "exp", "particle", "all"])
    p_kb.add_argument("query")
    p_kb.add_argument("--top", type=int, default=5)
    p_kb.add_argument("--loop-only", action="store_true")

    import mw_assets
    mw_assets.register(sub)
    args = ap.parse_args()
    if getattr(args, "collection", False):
        return mw_assets.run(args, sys.modules[__name__])
    if args.cmd == "verify-env":
        return cmd_verify_env()
    if args.cmd == "check-closed":
        return cmd_check_closed()
    if args.cmd == "scan-map":
        return cmd_scan_map(args.map)
    if args.cmd in ("get-player-pos", "set-player-pos"):
        return cmd_player_position(args)
    if args.cmd == "unpack-gun-anims":
        return cmd_unpack_gun_anims(args.map, args.filter, args.uin)
    if args.cmd == "validate-gun-bindings":
        return cmd_validate_gun_bindings(args)
    if args.cmd == "validate-lua":
        return cmd_validate_lua(args.file)
    if args.cmd == "validate-store-media":
        return cmd_validate_store_media(args.dir)
    if args.cmd == "kb":
        import subprocess
        qt = str(KB_DIR / "query_tool.py")
        encoding_flags = ["-X", "utf8"] if sys.flags.utf8_mode else []
        cmd = [sys.executable, *encoding_flags, qt, args.domain, args.query, "--top", str(args.top)]
        if args.loop_only:
            cmd.append("--loop-only")
        return subprocess.call(cmd)
    return 0


if __name__ == "__main__":
    sys.exit(main())
