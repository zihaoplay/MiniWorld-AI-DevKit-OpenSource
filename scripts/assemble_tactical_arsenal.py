# -*- coding: utf-8 -*-
r"""
《零号特遣 · 现代战术满改军火库》原子总装脚本 (assemble_tactical_arsenal.py)
====================================================================
在用户于迷你世界编辑器「资源中心」批量导入 46 个 FBX + 15 张 PNG 并退回主菜单后执行：
  1. 强校验 GameApp.log 关图锁 + 地图目录外完整备份
  2. 扫描 resourceList.data 自动抓取全部 46 个 3D 模型 (Type=16) 与 15 张 2D 图标 (Type=5) 真实 s_* ID
  3. 第一步：基于实机原生 base_ammo.uprefab 协议，构建并注册 7 种真实口径自定义子弹道具
     （copyid=10103, triggerType=12, canThrow=False, 3D 弹盒/子弹模型 + 2D 图标 + FolderIdx=39）
  4. 第二步：基于实机原生 base_gun_v7.uprefab 协议，构建并注册 8 把满配模块化自定义枪械
     （主枪身 + 全套独立 3D 配件 rot=(-90,0,180) 无 canbesimple + 100% 镂空零误差开镜
       adsOffset=(-1.04,+2.14,-2.90) + 零站立晃动 + 去致盲枪口焰 + 绑定对应真实 r2_* 子弹道具 + FolderIdx=119）
  5. 第三步：全量回读校验全部 15 个 .uprefab / .png_ / allocatedids.json / string/38 / resourceList.data fSize / 0 残留！

用法：
  # 仅扫描检查导入是否齐全（只读不写盘）：
  python assemble_tactical_arsenal.py --check-imports --map-dir "C:\...\w12345678901234"

  # 正式原子组装（默认消耗真实对应口径子弹；可加 --infinite-ammo 开启无限备弹）：
  python assemble_tactical_arsenal.py --apply --map-dir "C:\...\w12345678901234"
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import struct
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
KIT_ROOT = PROJECT_ROOT.parents[1]
SDK_DIR = KIT_ROOT / "sdk"
sys.path.insert(0, str(SDK_DIR))

import creature_sdk as core
import gun_sdk as gsdk
import item_sdk as isdk

MANIFEST = json.loads((PROJECT_ROOT / "ASSET_MANIFEST.json").read_text(encoding="utf-8"))
ART_EXPORT = PROJECT_ROOT / "05_icons_2d" / "export"

OWNER_UIN = int(MANIFEST["owner_uin"])
CVER = 81152

# 官方空白图零模组依赖内置枪械声音/准星 ID（实测源自 w12345678901234）
BUILTIN_SCOPE_PIC = 1001
BUILTIN_SOUND_FIRE = 20236
BUILTIN_SOUND_FIRE_EMPTY = 10947
BUILTIN_SOUND_RELOAD = 20234
BUILTIN_SOUND_RELOAD_EMPTY = 20235
BUILTIN_SOUND_NONE = -1002

# 8 把枪各型精准枪感参数（射程/衰减/穿透/开火模式/换弹秒数）
GUN_BALLISTICS = {
    "AR_HK416":         dict(decay_start=32, decay_finish=68, decay_min=0.78, pen=1.25, fire_type=0, reload_t=1.65),
    "AR_AKM_Zenit":     dict(decay_start=30, decay_finish=64, decay_min=0.80, pen=1.40, fire_type=0, reload_t=1.85),
    "SMG_Vector45":     dict(decay_start=18, decay_finish=40, decay_min=0.62, pen=1.00, fire_type=0, reload_t=1.45),
    "SMG_MP5SD":        dict(decay_start=22, decay_finish=48, decay_min=0.68, pen=1.05, fire_type=0, reload_t=1.60),
    "SR_AWM":           dict(decay_start=90, decay_finish=170,decay_min=0.90, pen=2.20, fire_type=2, reload_t=2.40),
    "DMR_MK14EBR":      dict(decay_start=55, decay_finish=115,decay_min=0.84, pen=1.65, fire_type=1, reload_t=2.00),
    "SG_M870_Breacher": dict(decay_start=10, decay_finish=26, decay_min=0.45, pen=1.00, fire_type=2, reload_t=1.90),
    "HG_Deagle50":      dict(decay_start=24, decay_finish=52, decay_min=0.72, pen=1.50, fire_type=1, reload_t=1.50),
}

# 每把枪专属自定义开镜准星贴图 (512x512 RGBA, Sight.hlsli scopeXPic) 与实测视口角尺度 adsXScale
MIN_LENS_SCOPE_CREATE_TIME = 1796747000
SCOPE_OPTICS_SPEC = {
    "AR_HK416":         dict(reticle_png="ScopeReticle_HK416_EO558.png",    ads_x_scale=7.2),
    "AR_AKM_Zenit":     dict(reticle_png="ScopeReticle_AKM_PK06.png",       ads_x_scale=7.4),
    "SMG_Vector45":     dict(reticle_png="ScopeReticle_Vector_RMR.png",     ads_x_scale=12.2),
    "SMG_MP5SD":        dict(reticle_png="ScopeReticle_MP5SD_T2.png",       ads_x_scale=8.8),
    "SR_AWM":           dict(reticle_png="ScopeReticle_AWM_8x.png",         ads_x_scale=5.0),
    "DMR_MK14EBR":      dict(reticle_png="ScopeReticle_MK14_ACOG4x.png",    ads_x_scale=6.5),
    "SG_M870_Breacher": dict(reticle_png="ScopeReticle_M870_SRS.png",       ads_x_scale=5.4),
    "HG_Deagle50":      dict(reticle_png="ScopeReticle_Deagle_GoldRMR.png", ads_x_scale=11.0),
}


def load_rl_infos(map_dir: Path) -> list[dict]:
    rl_items = dict(core.read_zc_container(str(map_dir / "resourceList.data")))
    rl_obj = core.MiniBinV2Decoder(rl_items["resourceList.data"]).read_val()
    return rl_obj.get("resouceInfos", [])


def _lz4_decompress_block(src: bytes, uncomp_size: int) -> bytes:
    out = bytearray()
    i = 0
    n = len(src)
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


def resolve_compiled_anim_slots(map_dir: Path, model_info: dict, owner_uin: int) -> dict[str, str]:
    """
    从迷你世界编辑器编译生成的 sandbox/asset/upload MiniRes_01 动画缓存中，
    逆向解出该 3D 模型真实编译后的 1000/1001/1002/1003 槽位顺序！
    铁律：迷你世界 FBX 导入器按非确定性顺序将多条动画编译为 1000..1003，
    严禁硬编码 1001=reload / 1002=shoot，必须按真实编译顺序一一绑定！
    """
    upload_dir = map_dir.parents[1] / "sandbox" / "asset" / "upload"
    ct = int(model_info.get("createTime", 0))
    key = str(owner_uin).encode("ascii")
    klen = len(key)

    cands = []
    if upload_dir.is_dir():
        for p in upload_dir.iterdir():
            if not p.is_file():
                continue
            st = p.stat()
            if ct - 12 <= st.st_mtime <= ct + 5 and st.st_size < 32768:
                cands.append((st.st_ctime_ns, st.st_mtime_ns, p))
    cands.sort(key=lambda t: (t[0], t[1]))

    anim_names: list[str] = []
    for _, _, p in cands:
        raw = p.read_bytes()
        if raw[:12] != b"MiniRes\x00\x00\x00\x01\x00" or len(raw) < 24:
            continue
        dx = bytes(b ^ key[idx % klen] for idx, b in enumerate(raw[16:]))
        uncomp = struct.unpack_from("<I", dx, 0)[0]
        if not (32 <= uncomp <= 200_000):
            continue
        plain = _lz4_decompress_block(dx[4:], uncomp)
        # 编译后骨骼动画段头固定包含 0x8a97cb94 (94 cb 97 8a) 魔数与动作名
        if len(plain) >= 24 and plain[10:14] == b"\x94\xcb\x97\x8a":
            nlen = struct.unpack_from("<I", plain, 16)[0]
            if 1 <= nlen <= 128 and 20 + nlen <= len(plain):
                aname = plain[20 : 20 + nlen].decode("utf-8", errors="ignore")
                anim_names.append(aname)

    if len(anim_names) < 2:
        raise RuntimeError(
            f"无法从 {upload_dir} 解出 {model_info.get('Name')} (ct={ct}) 的编译动画槽位，仅找到: {anim_names}"
        )

    slots: dict[str, str] = {}
    for idx, aname in enumerate(anim_names):
        slot_id = str(1000 + idx)
        low = aname.lower()
        for tag in ("idle", "reload", "shoot", "fire", "sprint"):
            if low.endswith("_" + tag) or low.endswith("|" + tag) or low == tag:
                norm = "shoot" if tag == "fire" else tag
                slots[norm] = slot_id
                break
    if "shoot" not in slots or "reload" not in slots:
        raise RuntimeError(f"{model_info.get('Name')} 编译动画缺少 shoot/reload: {anim_names} -> {slots}")
    slots["_raw_order"] = ",".join(f"{1000+i}:{n}" for i, n in enumerate(anim_names))
    return slots


def scan_imported_assets(map_dir: Path):
    infos = load_rl_infos(map_dir)

    def pick(res_type: int, stem: str):
        sl = stem.lower()
        pat = re.compile(rf"^{re.escape(sl)}(?:_\d+)?(?:\.fbx|\.png)?$")
        exact = [x for x in infos if x.get("Type") == res_type and pat.match(str(x.get("Name", "")).lower())]
        cands = exact or [x for x in infos if x.get("Type") == res_type and sl in str(x.get("Name", "")).lower()]
        if not cands:
            return None
        cands.sort(key=lambda x: int(x.get("createTime", 0)), reverse=True)
        return cands[0]

    req_models: list[str] = []
    for g in MANIFEST["guns"]:
        for fld in ("fbx_body", "fbx_scope", "fbx_muzzle", "fbx_mag", "fbx_stock"):
            if g.get(fld):
                req_models.append(Path(g[fld]).stem)
    for am in MANIFEST["ammos"]:
        req_models.append(Path(am["fbx"]).stem)

    req_icons: list[str] = [Path(g["icon"]).stem for g in MANIFEST["guns"]] + [Path(am["icon"]).stem for am in MANIFEST["ammos"]]

    found_m, miss_m = {}, []
    for m in req_models:
        h = pick(16, m)
        if h:
            found_m[m] = h
        else:
            miss_m.append(m + ".fbx")

    found_i, miss_i = {}, []
    for im in req_icons:
        h = pick(5, im)
        if h:
            found_i[im] = h
        else:
            miss_i.append(im + ".png")

    print(f"[IMPORT SCAN] 3D Models: {len(found_m)}/{len(req_models)} | 2D Icons: {len(found_i)}/{len(req_icons)}")
    if miss_m:
        print("  [MISSING FBX]:", ", ".join(miss_m))
    if miss_i:
        print("  [MISSING PNG]:", ", ".join(miss_i))
    return found_m, found_i, miss_m, miss_i


def backup_externally(map_dir: Path) -> Path:
    stamp = time.strftime("%Y%m%d_%H%M%S")
    dst = PROJECT_ROOT / f"_backup_{map_dir.name}_pre_arsenal_{stamp}"
    print(f"[BACKUP] Backing up map externally -> {dst}")
    shutil.copytree(map_dir, dst)
    return dst


def build_native_ammo_uprefab(
    *,
    rid: str,
    name: str,
    desc_text: str,
    owner_uin: int,
    model_sid: str,
    icon_sid: str,
    map_dir: Path,
    stack_max: int,
    attack_value: int,
    quality_level: int,
    root_instance_id: int,
    ts: int,
):
    """严格基于实机官方枪械弹药范本 base_ammo.uprefab 构造自定义口径子弹预制体（copyid=10103, canThrow=False）。"""
    _, base_data = gsdk._load_template("base_ammo.uprefab")
    data = copy.deepcopy(base_data)

    data["name"] = name
    data["uuid"] = rid
    data["uin"] = int(owner_uin)
    data["createtime"] = ts
    data["modifytime"] = ts
    data["classType"] = 7
    data["copyid"] = 10103

    root = data["root"]
    root["name"] = name
    root["instanceid"] = int(root_instance_id)
    root["instanceparam"] = {"meshtype": 11, "objtype": 7}

    ie = gsdk._get_comp(root, "ItemEdit")
    ie["desc"] = desc_text
    ie["stackMax"] = int(stack_max)
    ie["customicon"] = True
    gsdk._set_prop(ie, "copyid", 10103)
    gsdk._set_prop(ie, "triggerType", 12)
    gsdk._set_prop(ie, "qualityLevel", int(quality_level))
    gsdk._set_prop(ie, "icon", f"8_{icon_sid}")
    gsdk._set_prop(ie, "fpsscale", {"x": 0.9, "y": 0.9, "z": 0.9})
    gsdk._set_prop(ie, "tpsscale", {"x": 1.0, "y": 1.0, "z": 1.0})

    md = gsdk._get_comp(root, "Model")
    model_ref = f"UGCGameObject_{model_sid}"
    gsdk._set_prop(md, "model", model_ref)
    md["useCustomModel"] = True
    md["visibility"] = True

    pe = gsdk._get_comp(root, "ProjectileEdit")
    pe["attackValue"] = int(attack_value)
    pe["canThrow"] = False
    pe["useGravity"] = False
    pe["pickable"] = False
    pe["bBreak"] = False
    pe["modelScale"] = 1.0

    depends = [
        gsdk.extract_asset_depend_str(str(map_dir), icon_sid),
        gsdk.extract_asset_depend_str(str(map_dir), model_ref),
    ]
    desc = {
        "cTime": ts,
        "cver": CVER,
        "dependIds": depends,
        "dependTags": [],
        "id": rid,
        "noExport": False,
        "owner": int(owner_uin),
        "prefabType": 2,
        "type": 7,
        "useBuy": False,
        "useOpenResourceMod": False,
        "version": data.get("version", "5.0"),
    }
    return core.encode_minibin_v2(data, strict_c_int10=False), json.dumps(desc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def register_ammos(map_dir: Path, models: dict, images: dict, ts_base: int) -> dict[str, dict]:
    print("\n--- [1/2] Registering 7 Custom Caliber Ammo Prefabs (3D Model + 2D Icon) ---")
    map_num = map_dir.name.lstrip("w")
    ammo_reg = {}
    for idx, am in enumerate(MANIFEST["ammos"]):
        key, name = am["key"], am["name"]
        rid = f"r2_{map_num}_{901 + idx}"
        m_sid = models[Path(am["fbx"]).stem]["id"]
        i_sid = images[Path(am["icon"]).stem]["id"]
        a_bin, a_desc = build_native_ammo_uprefab(
            rid=rid,
            name=name,
            desc_text=am["desc"],
            owner_uin=OWNER_UIN,
            model_sid=m_sid,
            icon_sid=i_sid,
            map_dir=map_dir,
            stack_max=int(am["stack_max"]),
            attack_value=int(am["attack_value"]),
            quality_level=int(am["quality"]),
            root_instance_id=4336009100 + idx + 1,
            ts=ts_base + idx,
        )
        item_id, fsz = gsdk.register_item_to_map(
            str(map_dir),
            rid=rid,
            name=name,
            uprefab_bin=a_bin,
            uprefab_desc=a_desc,
            icon_png_bytes=(ART_EXPORT / am["icon"]).read_bytes(),
            folder_idx=39,
            ts=ts_base + idx,
            check_game_log=False,
        )
        isdk.verify_item_in_map(str(map_dir), rid, name, 10103, ("ItemEdit", "Model", "ProjectileEdit"))
        ammo_reg[key] = {"rid": rid, "runtime_id": item_id, "name": name, "model_sid": m_sid, "icon_sid": i_sid}
        print(f"  [AMMO] {key:14s} | {name:16s} -> id={item_id} ({fsz}B, model={m_sid}, icon={i_sid})")
    return ammo_reg


def register_guns(map_dir: Path, models: dict, images: dict, ammo_reg: dict, infinite_ammo: bool, ts_base: int) -> dict[str, dict]:
    print("\n--- [2/2] Registering 8 Full-Mod Modular 3D Guns (Linked to Real Caliber Ammo) ---")
    map_num = map_dir.name.lstrip("w")
    spec = MANIFEST["gun_standard_spec"]
    gun_reg = {}
    for idx, g in enumerate(MANIFEST["guns"]):
        key, name = g["key"], g["name"]
        rid = f"r2_{map_num}_{801 + idx}"
        bal = GUN_BALLISTICS[key]
        opt = SCOPE_OPTICS_SPEC[key]
        ammo_info = ammo_reg[g["ammo_key"]]
        body_info = models[Path(g["fbx_body"]).stem]
        body_sid = body_info["id"]
        icon_sid = images[Path(g["icon"]).stem]["id"]
        reticle_sid = images[Path(opt["reticle_png"]).stem]["id"]
        anim_slots = resolve_compiled_anim_slots(map_dir, body_info, OWNER_UIN)
        shoot_slot = anim_slots["shoot"]
        reload_slot = anim_slots["reload"]

        anchors = []
        att_map = [
            ("fbx_scope",  "d_sight2", "part_scope"),
            ("fbx_muzzle", "d_muzzle", "part_muzzle"),
            ("fbx_mag",    "d_mag1",   "part_mag"),
            ("fbx_stock",  "d_stock",  "part_stock"),
        ]
        for fld, bone, pname in att_map:
            if g.get(fld):
                a_sid = models[Path(g[fld]).stem]["id"]
                anchors.append(gsdk.make_v7_blender_anchor(a_sid, bone, pname))

        is_pistol = g["archetype"] == "pistol"
        # 手枪使用沙漠之鹰专属 10221x 持枪与精确校准缩放/ADS参数；长枪沿用验证过的步枪基准
        gun_ads_offset = (-1.04, -3.20, 1.00) if is_pistol else tuple(spec["ads_offset"])
        gun_fps_pos = (-0.02, -0.01, 0.01) if is_pistol else tuple(spec["fps_pos"])
        gun_fps_rot = tuple(spec["fps_rot"])
        gun_fps_scale = (0.58, 0.58, 0.58) if is_pistol else tuple(spec["fps_scale"])
        gun_zoom = 1.25 if is_pistol else g["zoom"]

        g_bin, g_desc, g_data = gsdk.build_gun_uprefab(
            rid=rid,
            name=name,
            owner_uin=OWNER_UIN,
            main_model_id=body_sid,
            map_dir_for_deps=str(map_dir),
            archetype=g["archetype"],
            desc_text=f"《零号特遣》现代战术满改 · 口径:{ammo_info['name']} · 伤害{g['damage']} / 射速{g['rpm']} / 弹匣{g['mag']} · {len(anchors)}件独立3D配件",
            icon_id=icon_sid,
            bullet_rid=ammo_info["rid"],
            anchors=anchors,
            base_damage=g["damage"],
            head_damage=g["head"],
            rpm=g["rpm"],
            max_ammo=g["mag"],
            bullet_shrapnel=g["shrapnel"],
            range_m=g["range_m"],
            decay_start=bal["decay_start"],
            decay_finish=bal["decay_finish"],
            decay_min=bal["decay_min"],
            penetration=bal["pen"],
            fire_type=bal["fire_type"],
            reload_type=0,
            reload_time=bal["reload_t"],
            reload_time_empty=bal["reload_t"] + 0.25,
            ads_x_function=True,
            ads_x_scale=opt["ads_x_scale"],
            scope_magnification=gun_zoom,
            scope_pic_id=reticle_sid,
            ads_offset=gun_ads_offset,
            fps_pos=gun_fps_pos,
            fps_rot=gun_fps_rot,
            fps_scale=gun_fps_scale,
            tps_pos=(0.0, 0.10, 0.04),
            tps_rot=gsdk.BLENDER_TPS_ROT,
            tps_scale=(1.15, 1.15, 1.15),
            sound_fire=BUILTIN_SOUND_FIRE,
            sound_reload=BUILTIN_SOUND_RELOAD,
            sound_reload_empty=BUILTIN_SOUND_RELOAD_EMPTY,
            sound_equip=BUILTIN_SOUND_NONE,
            cver=CVER,
            root_instance_id=4335009200 + idx + 1,
            ts=ts_base + idx,
        )

        comps = {c["name"]: c["properties"] for c in g_data["root"]["components"]}
        ie, ge = comps["ItemEdit"], comps["GunEdit"]
        ie["handleversion"] = {"__type__": "Number", "value": 2}
        ie["handleTpsVersion"] = {"__type__": "Number", "value": 2}
        ie["tpsIdleAnim"] = {"__type__": "ModelAction", "value": 0}
        ie["tpsWalkAnim"] = {"__type__": "ModelAction", "value": 0}
        # 手枪使用官方单手持枪动作 100136；步枪/冲锋枪/狙击/霰弹使用双手持枪 100137
        ie["fpsAnim"] = {"__type__": "ModelAction", "value": "100136" if is_pistol else "100137"}
        ie["showFPSHand"] = True
        ie["qualityLevel"] = {"__type__": "Enum", "value": int(g["quality"])}

        # 绑定对应真实口径自定义子弹 r2_* + 满匣出厂 + 官方 Sight.hlsli 定制开镜准星！
        ge["bulletId"] = {"__type__": "Item", "value": ammo_info["rid"]}
        ge["infiniteBullet"] = bool(infinite_ammo)
        ge["defaultAmmo"] = int(g["mag"])
        ge["gunVersion"] = {"__type__": "Number", "value": 1}
        ge["scopeHandInside"] = False
        ge["adsXFunction"] = True
        ge["adsXScale"] = float(opt["ads_x_scale"])
        ge["scopeXPic"] = {"__type__": "Picture", "value": f"8_{reticle_sid}"}
        ge["soundFire"] = {"__type__": "Sound", "value": BUILTIN_SOUND_FIRE}
        ge["soundFireEmpty"] = {"__type__": "Sound", "value": BUILTIN_SOUND_FIRE_EMPTY}
        ge["soundReloadPhase1"] = {"__type__": "Sound", "value": BUILTIN_SOUND_NONE}
        ge["soundReloadPhase1Empty"] = {"__type__": "Sound", "value": BUILTIN_SOUND_FIRE_EMPTY}
        ge["soundReloadPhase2"] = {"__type__": "Sound", "value": BUILTIN_SOUND_RELOAD}
        ge["soundReloadPhase2Empty"] = {"__type__": "Sound", "value": BUILTIN_SOUND_RELOAD_EMPTY}
        ge["soundReloadPhase3"] = {"__type__": "Sound", "value": BUILTIN_SOUND_NONE}
        ge["soundReloadPhase3Empty"] = {"__type__": "Sound", "value": BUILTIN_SOUND_NONE}
        ge["soundChambering"] = {"__type__": "Sound", "value": BUILTIN_SOUND_NONE}
        ge["soundEquip"] = {"__type__": "Sound", "value": BUILTIN_SOUND_NONE}
        ge["soundSwitch"] = {"__type__": "Sound", "value": BUILTIN_SOUND_NONE}

        # 零站立晃动 + 去致盲枪口焰 + 精确绑定每把枪实机编译后的 shoot / reload 动作槽位！
        ge["gunIdle"] = {"__type__": "ModelAction", "value": ""}
        ge["fpsArmShakeAmplitude"] = 0
        ge["fpsArmShakeSpeed"] = 0
        ge["adsArmShakeAmplitude"] = 0
        ge["adsArmShakeSpeed"] = 0
        ge["particlesGunFire"] = {"__type__": "Effect", "value": int(spec["particles_gun_fire"])}
        ge["particlesBullet"] = {"__type__": "Effect", "value": int(spec["particles_bullet"])}
        ge["particlesBulletOut"] = {"__type__": "Effect", "value": int(spec["particles_bullet_out"])}
        ge["particlesBulletBlockHit"] = {"__type__": "Effect", "value": int(spec["particles_block_hit"])}
        ge["particlesBulletMobHit"] = {"__type__": "Effect", "value": int(spec["particles_mob_hit"])}
        ge["gunChambering"] = {"__type__": "ModelAction", "value": ""}
        ge["gunEquipAnim"] = {"__type__": "ModelAction", "value": ""}
        ge["gunEquipAnimEmpty"] = {"__type__": "ModelAction", "value": ""}
        ge["gunInspect"] = {"__type__": "ModelAction", "value": ""}
        ge["gunInspectEmpty"] = {"__type__": "ModelAction", "value": ""}
        ge["gunReloadPhase1"] = {"__type__": "ModelAction", "value": ""}
        ge["gunReloadPhase1Empty"] = {"__type__": "ModelAction", "value": ""}
        ge["gunReloadPhase2"] = {"__type__": "ModelAction", "value": reload_slot}
        ge["gunReloadPhase2Empty"] = {"__type__": "ModelAction", "value": reload_slot}
        ge["gunReloadPhase3"] = {"__type__": "ModelAction", "value": ""}
        ge["gunReloadPhase3Empty"] = {"__type__": "ModelAction", "value": ""}
        ge["gunFire"] = {"__type__": "ModelAction", "value": shoot_slot}
        ge["gunFireLastBullet"] = {"__type__": "ModelAction", "value": shoot_slot}

        if is_pistol:
            # 官方沙漠之鹰 .50AE 专属手部动作组：右侧单手平端腰射 (102211) + 低臂平直机瞄 (102216) + 100136 第三人称单手
            ge["equipAnim"] = {"__type__": "ModelAction", "value": "102210"}
            ge["fpsHipHandIdle"] = {"__type__": "ModelAction", "value": "102211"}
            ge["fpsHipHandFire"] = {"__type__": "ModelAction", "value": "102212"}
            ge["fpsAdsHandIdle"] = {"__type__": "ModelAction", "value": "102216"}
            ge["fpsAdsHandFire"] = {"__type__": "ModelAction", "value": "102217"}
            ge["fpsHipHandReloadPhase2"] = {"__type__": "ModelAction", "value": "102213"}
            ge["fpsHipHandReloadPhase2Empty"] = {"__type__": "ModelAction", "value": "102214"}
            ge["fpsHipHandInspect"] = {"__type__": "ModelAction", "value": "102215"}
            ge["fpsHipHandInspectEmpty"] = {"__type__": "ModelAction", "value": "102215"}
            ge["fpsHipHandRun"] = {"__type__": "ModelAction", "value": "102271"}
            ge["tpsHipHandIdle"] = {"__type__": "ModelAction", "value": "100136"}
            ge["tpsHipHandFire"] = {"__type__": "ModelAction", "value": "100127"}
            ge["tpsHipHandReloadPhase1"] = {"__type__": "ModelAction", "value": "100138"}
        else:
            # 长枪（突击步枪/冲锋枪/狙击/精准射手/霰弹）统一平滑双手第一人称手部动作
            ge["equipAnim"] = {"__type__": "ModelAction", "value": "102180"}
            ge["fpsHipHandIdle"] = {"__type__": "ModelAction", "value": "102181"}
            ge["fpsHipHandFire"] = {"__type__": "ModelAction", "value": "102182"}
            ge["fpsAdsHandIdle"] = {"__type__": "ModelAction", "value": "102188"}
            ge["fpsAdsHandFire"] = {"__type__": "ModelAction", "value": "102189"}
            ge["fpsHipHandReloadPhase2"] = {"__type__": "ModelAction", "value": "102183"}
            ge["fpsHipHandReloadPhase2Empty"] = {"__type__": "ModelAction", "value": "102184"}
            ge["fpsHipHandInspect"] = {"__type__": "ModelAction", "value": "102185"}
            ge["fpsHipHandInspectEmpty"] = {"__type__": "ModelAction", "value": "102185"}
            ge["fpsHipHandRun"] = {"__type__": "ModelAction", "value": "102273"}

        g_bin = core.encode_minibin_v2(g_data, strict_c_int10=False)
        item_id, fsz = gsdk.register_item_to_map(
            str(map_dir),
            rid=rid,
            name=name,
            uprefab_bin=g_bin,
            uprefab_desc=g_desc,
            icon_png_bytes=(ART_EXPORT / g["icon"]).read_bytes(),
            folder_idx=119,
            ts=ts_base + idx,
            check_game_log=False,
        )
        gun_reg[key] = {
            "rid": rid,
            "runtime_id": item_id,
            "name": name,
            "archetype": g["archetype"],
            "ammo_rid": ammo_info["rid"],
            "attachments": len(anchors),
            "shoot_slot": shoot_slot,
            "reload_slot": reload_slot,
            "compiled_slots": anim_slots["_raw_order"],
            "fps_hand_idle": "102211" if is_pistol else "102181",
            "fps_hand_ads": "102216" if is_pistol else "102188",
            "fps_anim": "100136" if is_pistol else "100137",
            "ads_offset": list(gun_ads_offset),
            "fps_scale": gun_fps_scale[0],
            "reticle_sid": reticle_sid,
            "ads_x_scale": float(opt["ads_x_scale"]),
        }
        print(
            f"  [GUN ] {key:18s} | {name:20s} -> id={item_id} ({fsz}B, {len(anchors)} atts, "
            f"shoot={shoot_slot}, reload={reload_slot}, hand={'DEAGLE-1H(102211/102216/100136)' if is_pistol else 'RIFLE-2H(102181/102188/100137)'})"
        )
    return gun_reg


def verify_all(map_dir: Path, ammo_reg: dict, gun_reg: dict) -> None:
    print("\n=== FULL POST-ASSEMBLY READBACK VERIFICATION ===")
    bad = [str(p) for p in map_dir.rglob("*") if p.is_file() and p.suffix.lower() in (".tmp", ".bak")]
    assert not bad, f"Temp leftovers inside map: {bad}"
    rl_by_id = {x["id"]: x for x in load_rl_infos(map_dir)}
    alloc_obj, _ = core.decode_allocatedids(str(map_dir / "ugc" / "scene" / "allocatedids.json"))
    by_rid = {x["resid"]: x["id"] for x in alloc_obj.get("itemIds", [])}

    for key, info in ammo_reg.items():
        rid = info["rid"]
        up = map_dir / "ugc" / "scene" / "prefabs" / "item" / f"{rid}.uprefab"
        assert up.is_file() and rl_by_id[rid]["fSize"] == up.stat().st_size
        assert by_rid[rid] == info["runtime_id"]

    for key, info in gun_reg.items():
        rid = info["rid"]
        up = map_dir / "ugc" / "scene" / "prefabs" / "item" / f"{rid}.uprefab"
        assert up.is_file() and rl_by_id[rid]["fSize"] == up.stat().st_size
        assert by_rid[rid] == info["runtime_id"]
        zc = dict(core.read_zc_container(str(up)))
        dec = core.MiniBinV2Decoder(zc[f"{rid}.uprefab"]).read_val()
        desc = json.loads(zc["desc.json"].decode("utf-8"))
        comps = {c["name"]: c["properties"] for c in dec["root"]["components"]}
        assert comps["GunEdit"]["bulletId"]["value"] == info["ammo_rid"]
        assert comps["GunEdit"]["gunFire"]["value"] == info["shoot_slot"]
        assert comps["GunEdit"]["gunFireLastBullet"]["value"] == info["shoot_slot"]
        assert comps["GunEdit"]["gunReloadPhase2"]["value"] == info["reload_slot"]
        assert comps["GunEdit"]["gunReloadPhase2Empty"]["value"] == info["reload_slot"]
        assert comps["GunEdit"]["gunIdle"]["value"] == ""
        assert comps["GunEdit"]["gunInspect"]["value"] == ""
        assert comps["GunEdit"]["fpsHipHandIdle"]["value"] == info["fps_hand_idle"]
        assert comps["GunEdit"]["fpsAdsHandIdle"]["value"] == info["fps_hand_ads"]
        assert comps["ItemEdit"]["fpsAnim"]["value"] == info["fps_anim"]
        assert comps["GunEdit"]["adsXFunction"] is True
        assert comps["GunEdit"]["scopeHandInside"] is False
        assert comps["GunEdit"]["gunVersion"]["value"] == 1
        sv = comps["GunEdit"]["adsXScale"]
        sval = float(sv["value"] if isinstance(sv, dict) else sv)
        assert abs(sval - info["ads_x_scale"]) < 1e-4, f"{rid}: adsXScale={sval} != {info['ads_x_scale']}"
        assert comps["GunEdit"]["scopeXPic"]["value"] == f"8_{info['reticle_sid']}"
        assert any(d.startswith(info["reticle_sid"] + "|") and d.endswith("|t=20") for d in desc["dependIds"]), f"{rid}: missing scopeXPic t=20 dep"
        ads_v = comps["GunEdit"]["adsOffset"]["value"]
        assert (round(ads_v["x"], 2), round(ads_v["y"], 2), round(ads_v["z"], 2)) == tuple(info["ads_offset"])
        if info["archetype"] == "pistol":
            assert comps["GunEdit"]["tpsHipHandIdle"]["value"] == "100136"
            assert comps["GunEdit"]["fpsHipHandRun"]["value"] == "102271"
            assert round(comps["ItemEdit"]["fpsscale"]["value"]["x"], 2) == info["fps_scale"]
        assert any(d.startswith(info["ammo_rid"] + "|") and d.endswith("|t=52") for d in desc["dependIds"])
        amg = comps["Model"]["anchorMeshGroup"]["value"]
        assert len(amg) == info["attachments"]
        for pt in (amg.values() if isinstance(amg, dict) else amg):
            assert "canbesimple" not in pt["value"]
            rv = pt["value"]["rotation"]["value"]
            assert (rv["x"], rv["y"], rv["z"]) == (-90, 0, 180)
    print(f"  [OK] 7/7 Custom Caliber Ammo Prefabs verified")
    print(f"  [OK] 8/8 Full-Mod Modular Gun Prefabs verified (attachments + t=52 ammo links + zero sway + exact fSize)")
    print("  [OK] Zero .tmp/.bak leftovers inside map directory!")


def verify_scope_optics_imports(map_dir: Path, models: dict, images: dict):
    """确认 8 张定制开镜准星 PNG (scopeXPic) 与 8 个含 'lens' 子节点的升级版倍镜 FBX 均已新导入。"""
    infos = load_rl_infos(map_dir)

    def _pick_latest(res_type: int, stem: str):
        sl = stem.lower()
        pat = re.compile(rf"^{re.escape(sl)}(?:_\d+)?(?:\.fbx|\.png)?$")
        exact = [x for x in infos if x.get("Type") == res_type and pat.match(str(x.get("Name", "")).lower())]
        cands = exact or [x for x in infos if x.get("Type") == res_type and sl in str(x.get("Name", "")).lower()]
        if not cands:
            return None
        cands.sort(key=lambda x: int(x.get("createTime", 0)), reverse=True)
        return cands[0]

    miss_reticles: list[str] = []
    stale_scopes: list[str] = []
    for g in MANIFEST["guns"]:
        key = g["key"]
        opt = SCOPE_OPTICS_SPEC[key]
        r_stem = Path(opt["reticle_png"]).stem
        r_info = _pick_latest(5, r_stem)
        if r_info is None:
            miss_reticles.append(opt["reticle_png"])
        else:
            images[r_stem] = r_info

        s_stem = Path(g["fbx_scope"]).stem
        s_info = _pick_latest(16, s_stem)
        if s_info is None or int(s_info.get("createTime", 0)) < MIN_LENS_SCOPE_CREATE_TIME:
            ct = int(s_info.get("createTime", 0)) if s_info else 0
            stale_scopes.append(f"{g['fbx_scope']} (createTime={ct} < {MIN_LENS_SCOPE_CREATE_TIME})")
        else:
            models[s_stem] = s_info
    return miss_reticles, stale_scopes


def main() -> None:
    parser = argparse.ArgumentParser(description="《零号特遣 · 现代战术满改军火库》原子总装脚本")
    parser.add_argument("--map-dir", type=Path, default=Path(MANIFEST["target_map_default"]))
    parser.add_argument("--check-imports", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--infinite-ammo", action="store_true", help="是否开启无限备弹（默认关闭，使用真实口径子弹）")
    args = parser.parse_args()

    map_dir = args.map_dir.resolve()
    models, images, miss_m, miss_i = scan_imported_assets(map_dir)
    miss_ret, stale_sc = verify_scope_optics_imports(map_dir, models, images)

    if args.check_imports:
        if miss_m or miss_i or miss_ret or stale_sc:
            if miss_ret:
                print(f"[MISSING RETICLES] {len(miss_ret)} PNG: {miss_ret}")
            if stale_sc:
                print(f"[STALE/MISSING LENS SCOPES] {len(stale_sc)} FBX: {stale_sc}")
            sys.exit(2)
        print("[READY] All 46 FBXs (incl. 8 'lens' scopes) + 15 icons + 8 scope reticle PNGs detected!")
        return

    if not args.apply:
        parser.error("请指定 --check-imports 或 --apply")
    if miss_m or miss_i or miss_ret or stale_sc:
        raise RuntimeError(f"缺少或未更新导入资源: FBX={miss_m}, PNG={miss_i}, Reticles={miss_ret}, OldScopes={stale_sc}")

    gsdk.verify_map_closed()
    print("[LOCK CHECK] GameApp.log confirmed map CLOSED!")
    backup_externally(map_dir)

    ts = int(time.time())
    ammo_reg = register_ammos(map_dir, models, images, ts)
    gun_reg = register_guns(map_dir, models, images, ammo_reg, args.infinite_ammo, ts + 20)
    verify_all(map_dir, ammo_reg, gun_reg)

    report = PROJECT_ROOT / "ASSEMBLY_REPORT.json"
    report.write_text(json.dumps({
        "map_dir": str(map_dir),
        "timestamp": ts,
        "infinite_ammo": bool(args.infinite_ammo),
        "ammos": ammo_reg,
        "guns": gun_reg,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[REPORT] Saved -> {report}")


if __name__ == "__main__":
    main()
