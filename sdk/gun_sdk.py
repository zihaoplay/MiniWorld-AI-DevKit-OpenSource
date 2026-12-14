# -*- coding: utf-8 -*-
"""
迷你世界 3.0 离线自定义枪械与 3D 枪械组件 SDK (MiniWorld 3.0 Offline Gun & 3D Attachment SDK)
核心能力:
  1. 复用 100% 字节级精确 MiniBinV2 / ZipCrypto / elkR / 多块置换 allocatedids.json 编解码器
  2. 原生支持双模式 3D 枪械组件挂载 (Model.anchorMeshGroup):
       - 模式 A (骨骼挂点): boneName = "d_mag1" / "d_sight1" / "d_sight2" / "d_muzzle" / "d_stock"
       - 模式 B (枪械锚点): boneName = "" + gunAnchorPoint = 1014（任意静态/骨骼上传 FBX 均可直接挂装！）
  3. 自动从地图 resourceList.data 提取并装配 desc.json 全部依赖项:
       - 主枪身 + 全部 3D 配件模型 (t=53，自动兼容 dependInfo 新版与 dependIds 模组版)
       - 枪械图标与开镜准星贴图 (t=20)
       - 自定义子弹/投射物道具 (t=52)
  4. 内置 7 大枪型动画/特效预设 (smg / ar / pistol / sniper / shotgun / rpg / bullpup)
  5. 完整 5 文件原生自定义道具/枪械原子闭环注册 + 写前地图关闭安全闸门:
       - ugc/scene/prefabs/item/<RID>.uprefab
       - ugc/scene/prefabs/item/<RID>.png_
       - ugc/scene/allocatedids.json (itemAllocId, 10000001+N，自动保持原置换块数如 12/14 块)
       - string/38_0.t & string/38_1.t (<RID>?n + fileStrNum)
       - resourceList.data (Type=7, pType=2, FolderIdx=119, strict_c_int10=True, 精确 fSize)
"""
import copy
import json
import os
import shutil
import sys
import time

_SDK_DIR = os.path.dirname(os.path.abspath(__file__))
if _SDK_DIR not in sys.path:
    sys.path.insert(0, _SDK_DIR)
import creature_sdk as core

SDK_DIR = os.path.dirname(os.path.abspath(__file__))
TPL_DIR = os.path.join(SDK_DIR, "templates")
DEFAULT_LOG_PATH = os.path.join(os.environ.get("MINIWORLD_LAUNCHER_DIR", r"D:\miniworldLauncher"), "GameApp.log")

# 7 大实机采集的枪型官方动画与粒子特效预设
GUN_ARCHETYPE_PRESETS = {
    "m4a1": {
        "fireType": 0, "reloadType": 0, "trajectoryType": 0,
        "equipAnim": "102140", "gunIdle": "102141", "gunFire": "102142", "gunFireLastBullet": "102148",
        "gunChambering": "", "gunReloadPhase1": "", "gunReloadPhase2": "102143", "gunReloadPhase2Empty": "102144", "gunReloadPhase3": "",
        "fpsHipHandIdle": "102141", "fpsHipHandFire": "102142", "fpsAdsHandIdle": "102146", "fpsAdsHandFire": "102147",
        "fpsHipHandReloadPhase2": "102143", "fpsHipHandReloadPhase2Empty": "102144", "fpsHipHandRun": "102273",
        "fpsHipHandInspect": "102145", "fpsHipHandInspectEmpty": "102145", "gunInspect": "102145", "gunInspectEmpty": "102145",
        "tpsHipHandIdle": "100137", "tpsHipHandFire": "100129", "tpsHipHandReloadPhase1": "100139",
        "particlesGunFire": 5065, "particlesBullet": 5072, "particlesBulletOut": 5069,
    },
    "ar": {
        "fireType": 0, "reloadType": 0, "trajectoryType": 0,
        "equipAnim": "102220", "gunIdle": "102221", "gunFire": "102222", "gunFireLastBullet": "102228",
        "gunChambering": "", "gunReloadPhase1": "", "gunReloadPhase2": "102223", "gunReloadPhase2Empty": "102224", "gunReloadPhase3": "",
        "fpsHipHandIdle": "102221", "fpsHipHandFire": "102222", "fpsAdsHandIdle": "102226", "fpsAdsHandFire": "102227",
        "fpsHipHandReloadPhase2": "102223", "fpsHipHandReloadPhase2Empty": "102224", "fpsHipHandRun": "102273",
        "fpsHipHandInspect": "102225", "fpsHipHandInspectEmpty": "102225", "gunInspect": "102225", "gunInspectEmpty": "102225",
        "tpsHipHandIdle": "100137", "tpsHipHandFire": "100129", "tpsHipHandReloadPhase1": "100139",
        "particlesGunFire": 5065, "particlesBullet": 5072, "particlesBulletOut": 5069,
    },
    "smg": {
        "fireType": 0, "reloadType": 0, "trajectoryType": 0,
        "equipAnim": "102180", "gunIdle": "102181", "gunFire": "102182", "gunFireLastBullet": "102181",
        "gunChambering": "", "gunReloadPhase1": "", "gunReloadPhase2": "102183", "gunReloadPhase2Empty": "102184", "gunReloadPhase3": "",
        "fpsHipHandIdle": "102181", "fpsHipHandFire": "102182", "fpsAdsHandIdle": "102186", "fpsAdsHandFire": "102187",
        "fpsHipHandReloadPhase2": "102183", "fpsHipHandReloadPhase2Empty": "102184", "fpsHipHandRun": "102272",
        "fpsHipHandInspect": "102185", "fpsHipHandInspectEmpty": "102185", "gunInspect": "102185", "gunInspectEmpty": "102185",
        "tpsHipHandIdle": "100137", "tpsHipHandFire": "100129", "tpsHipHandReloadPhase1": "100139",
        "particlesGunFire": 5065, "particlesBullet": 5072, "particlesBulletOut": 5068,
    },
    "pistol": {
        "fireType": 1, "reloadType": 0, "trajectoryType": 0,
        "equipAnim": "102210", "gunIdle": "102211", "gunFire": "102212", "gunFireLastBullet": "102218",
        "gunChambering": "", "gunReloadPhase1": "", "gunReloadPhase2": "102213", "gunReloadPhase2Empty": "102214", "gunReloadPhase3": "",
        "fpsHipHandIdle": "102211", "fpsHipHandFire": "102212", "fpsAdsHandIdle": "102216", "fpsAdsHandFire": "102217",
        "fpsHipHandReloadPhase2": "102213", "fpsHipHandReloadPhase2Empty": "102214", "fpsHipHandRun": "102271",
        "fpsHipHandInspect": "102215", "fpsHipHandInspectEmpty": "102215", "gunInspect": "102215", "gunInspectEmpty": "102215",
        "tpsHipHandIdle": "100136", "tpsHipHandFire": "100127", "tpsHipHandReloadPhase1": "100138",
        "particlesGunFire": 5066, "particlesBullet": 5072, "particlesBulletOut": 5068,
    },
    "pistol_g17": {
        "fireType": 1, "reloadType": 0, "trajectoryType": 0,
        "equipAnim": "102170", "gunIdle": "102171", "gunFire": "102172", "gunFireLastBullet": "102178",
        "gunChambering": "", "gunReloadPhase1": "", "gunReloadPhase2": "102173", "gunReloadPhase2Empty": "102174", "gunReloadPhase3": "",
        "fpsHipHandIdle": "102171", "fpsHipHandFire": "102172", "fpsAdsHandIdle": "102176", "fpsAdsHandFire": "102177",
        "fpsHipHandReloadPhase2": "102173", "fpsHipHandReloadPhase2Empty": "102174", "fpsHipHandRun": "102271",
        "fpsHipHandInspect": "102175", "fpsHipHandInspectEmpty": "102175", "gunInspect": "102175", "gunInspectEmpty": "102175",
        "tpsHipHandIdle": "100136", "tpsHipHandFire": "100127", "tpsHipHandReloadPhase1": "100138",
        "particlesGunFire": 5066, "particlesBullet": 5072, "particlesBulletOut": 5068,
    },
    "sniper": {
        "fireType": 2, "reloadType": 0, "trajectoryType": 0,
        "equipAnim": "102260", "gunIdle": "102261", "gunFire": "102262", "gunFireLastBullet": "102261",
        "gunChambering": "102263", "gunReloadPhase1": "", "gunReloadPhase2": "102264", "gunReloadPhase2Empty": "102265", "gunReloadPhase3": "",
        "fpsHipHandIdle": "102261", "fpsHipHandFire": "102262", "fpsAdsHandIdle": "102267", "fpsAdsHandFire": "102268",
        "fpsHipHandReloadPhase2": "102264", "fpsHipHandReloadPhase2Empty": "102265", "fpsHipHandRun": "102274",
        "tpsHipHandIdle": "600183", "tpsHipHandFire": "600184", "tpsHipHandReloadPhase1": "600185",
        "particlesGunFire": 5064, "particlesBullet": 5072, "particlesBulletOut": 5071,
    },
    "shotgun": {
        "fireType": 2, "reloadType": 2, "trajectoryType": 0,
        "equipAnim": "102150", "gunIdle": "102151", "gunFire": "102152", "gunFireLastBullet": "102151",
        "gunChambering": "102153", "gunReloadPhase1": "102154", "gunReloadPhase2": "102155", "gunReloadPhase2Empty": "102155", "gunReloadPhase3": "102155",
        "fpsHipHandIdle": "102151", "fpsHipHandFire": "102152", "fpsAdsHandIdle": "102159", "fpsAdsHandFire": "102160",
        "fpsHipHandReloadPhase2": "102155", "fpsHipHandReloadPhase2Empty": "102155", "fpsHipHandRun": "102274",
        "tpsHipHandIdle": "600183", "tpsHipHandFire": "600184", "tpsHipHandReloadPhase1": "600185",
        "particlesGunFire": 5067, "particlesBullet": 5072, "particlesBulletOut": 5070,
    },
    "rpg": {
        "fireType": 1, "reloadType": 0, "trajectoryType": 1,
        "equipAnim": "102200", "gunIdle": "102201", "gunFire": "102202", "gunFireLastBullet": "102207",
        "gunChambering": "", "gunReloadPhase1": "", "gunReloadPhase2": "102203", "gunReloadPhase2Empty": "102203", "gunReloadPhase3": "",
        "fpsHipHandIdle": "102201", "fpsHipHandFire": "102202", "fpsAdsHandIdle": "102205", "fpsAdsHandFire": "102206",
        "fpsHipHandReloadPhase2": "102203", "fpsHipHandReloadPhase2Empty": "102203", "fpsHipHandRun": "102276",
        "tpsHipHandIdle": "600180", "tpsHipHandFire": "600181", "tpsHipHandReloadPhase1": "600182",
        "particlesGunFire": 0, "particlesBullet": 5072, "particlesBulletOut": 0,
    },
    "bullpup": {
        "fireType": 0, "reloadType": 0, "trajectoryType": 0,
        "equipAnim": "102320", "gunIdle": "102321", "gunFire": "102322", "gunFireLastBullet": "102321",
        "gunChambering": "102153", "gunReloadPhase1": "102154", "gunReloadPhase2": "100101", "gunReloadPhase2Empty": "100101", "gunReloadPhase3": "102151",
        "fpsHipHandIdle": "102321", "fpsHipHandFire": "102322", "fpsAdsHandIdle": "102326", "fpsAdsHandFire": "102327",
        "fpsHipHandReloadPhase2": "102323", "fpsHipHandReloadPhase2Empty": "102323", "fpsHipHandRun": "102273",
        "fpsHipHandInspect": "102365", "fpsHipHandInspectEmpty": "102365", "gunInspect": "102365", "gunInspectEmpty": "102365",
        "tpsHipHandIdle": "100137", "tpsHipHandFire": "100129", "tpsHipHandReloadPhase1": "100139",
        "particlesGunFire": 5065, "particlesBullet": 5072, "particlesBulletOut": 5068,
    },
}


def ensure_templates():
    """首次调用时将实机验证的现代 3.0 枪械与弹药模板保存到 SDK 本地 templates/ 目录。"""
    os.makedirs(TPL_DIR, exist_ok=True)
    pairs = [
        (
            os.path.join(TPL_DIR, "base_gun_v7.uprefab"),
            r"%APPDATA%\miniworddata110\data\w12345678901234\ugc\scene\prefabs\item\r2_12345678901234129_434380.uprefab",
        ),
        (
            os.path.join(TPL_DIR, "base_ammo.uprefab"),
            r"%APPDATA%\miniworddata110\data\w12345678901234\ugc\mods\00000000-0000-0000-0000-0000000004ca\prefabs\item\r2_12345678901234_23068.uprefab",
        ),
    ]
    for dst, src in pairs:
        if not os.path.exists(dst) and os.path.exists(src):
            shutil.copy2(src, dst)


def _load_template(tpl_name: str):
    ensure_templates()
    p = os.path.join(TPL_DIR, tpl_name)
    if not os.path.exists(p):
        raise FileNotFoundError(f"Missing template: {p}")
    items = dict(core.read_zc_container(p))
    desc = json.loads(items["desc.json"].decode("utf-8"))
    bin_key = next(k for k in items if k.endswith(".uprefab"))
    data = core.MiniBinV2Decoder(items[bin_key]).read_val()
    return desc, data


def _get_comp(root_node: dict, name: str) -> dict:
    for c in root_node["components"]:
        if c["name"] == name:
            return c["properties"]
    raise KeyError(f"Component not found: {name}")


def _set_prop(props: dict, key: str, val):
    """兼容标量直存与 {'__type__': ..., 'value': ...} 包装字段的统一赋值器。"""
    cur = props.get(key)
    if isinstance(cur, dict) and "__type__" in cur:
        cur["value"] = val
    else:
        props[key] = val


def make_anchor_part(
    model_sid_or_ref: str,
    *,
    bone_name: str = "",
    gun_anchor_point=1014,
    part_name: str = "part1",
    part_type: int = 0,
    pos: tuple = (0, 0, 0),
    rot: tuple = (0, 0, 0),
    scale: tuple = (1, 1, 1),
    color_rgba: tuple = None,
) -> dict:
    """
    构造 Model.anchorMeshGroup 的单个 3D 枪械组件挂件条目。
    - model_sid_or_ref: 可传 "s_590836700261433351" 或 "UGCGameObject_s_590836700261433351"
    - 模式 A（挂到枪身骨骼）: bone_name="d_sight1" / "d_sight2" / "d_muzzle" / "d_mag1" / "d_stock"
    - 模式 B（挂到枪械锚点）: bone_name="" 且 gun_anchor_point=1014（适用于任意静态/自定义 3D 组件）
    """
    if model_sid_or_ref and not model_sid_or_ref.startswith("UGCGameObject_"):
        model_ref = f"UGCGameObject_{model_sid_or_ref}"
    else:
        model_ref = model_sid_or_ref

    mat_val = {}
    if color_rgba is not None:
        cr, cg, cb, ca = color_rgba
        mat_val = [{
            "__type__": "CustomData",
            "value": {
                "alpha": {"__type__": "Number", "value": round(ca / 255.0, 3)},
                "color": {"__type__": "Color", "value": {"a": ca, "b": cb, "g": cg, "r": cr}},
                "matTemplate": {"__type__": "Material", "value": ""},
                "material": {"__type__": "Material", "value": "mat_79000203"},
                "pureColor": {"__type__": "Boolean", "value": False},
            },
        }]

    px, py, pz = pos
    rx, ry, rz = rot
    sx, sy, sz = scale
    return {
        "__type__": "CustomData",
        "value": {
            "avatarAnchorPoint": {"__type__": "Enum", "value": 1},
            "boneName": {"__type__": "SkeletonPoint", "value": bone_name},
            "gunAnchorPoint": {"__type__": "Enum", "value": gun_anchor_point if gun_anchor_point is not None else ""},
            "materialGroup": {"__type__": "Array", "itemtype": 28, "value": mat_val},
            "model": {"__type__": "Model", "value": model_ref},
            "partName": {"__type__": "String", "value": part_name},
            "partType": {"__type__": "Enum", "value": part_type},
            "position": {"__type__": "Vector3", "value": {"x": px, "y": py, "z": pz}},
            "rotation": {"__type__": "Vector3", "value": {"x": rx, "y": ry, "z": rz}},
            "scale": {"__type__": "Vector3", "value": {"x": sx, "y": sy, "z": sz}},
        },
    }


# 实机全链路验证通过的 Blender 5.2 FBX (axis_forward='-Z', axis_up='Y', 枪口 -Y_bl, 上方 +Z_bl) 标准位姿常量：
# handleversion=2 第一人称手部左手坐标系：-X=向前推, +X=向后拉, +Y=向左移, -Y=向右移, +Z=向上抬, -Z=向下压
BLENDER_ANCHOR_ROT = (-90, 0, 180)          # 消除 Rig(-90X) + 子组件(-90X) 双重偏置（YXZ 下等价 (-90, 180, 0)）
BLENDER_FPS_ROT = (0, 90, 90)               # 第一人称枪口笔直朝前且直立
BLENDER_TPS_ROT = (0, 180, 0)               # 第三人称枪口笔直朝前
BLENDER_FPS_POS_ERGONOMIC = (-0.03, -0.01, 0.01)  # 长枪实战双手贴握 + 全息镜居中
BLENDER_FPS_POS_PISTOL = (-0.02, -0.01, 0.01)     # 手枪（配 102211/102216 与 0.58 缩放）握持偏移
BLENDER_FPS_SCALE_PISTOL = (0.58, 0.58, 0.58)     # 手枪独立缩放（相对长枪 0.44 适度放大比例协调）
BLENDER_ADS_OFFSET_RIFLE = (-1.04, 2.14, -2.90)   # 长枪 (102188, 0.44x) 双全开镜精确居中解
BLENDER_ADS_OFFSET_PISTOL = (-1.04, -3.20, 1.00)  # 手枪 (102216, 0.58x, zoom=1.25) 实机精确居中+防手臂遮挡解
BLENDER_FPS_POS_SHOWCASE = (-0.22, 0.07, 0.03)    # 全枪正前方完整检视位


def make_v7_blender_anchor(
    model_sid: str,
    bone_name: str,
    part_name: str,
    pos: tuple = (0, 0, 0),
    rot: tuple = BLENDER_ANCHOR_ROT,
    scale: tuple = (1, 1, 1),
    part_type: int = 0,
    gun_anchor_point: int = 1014,
) -> dict:
    """
    构造经实机验证 100% 严丝合缝的 v7.0 自定义 3D 枪械组件挂点项（用于 Model.anchorMeshGroup）：
      - 必须使用 v7.0 .uprefab（严禁写 canbesimple: true），avatarAnchorPoint=""，gunAnchorPoint=1014
      - Blender 导出的静态附件 FBX 挂到 Blender 骨骼时，默认 rot=(-90, 0, 180) 精确消除双 -90X 偏置！
    """
    model_ref = model_sid if str(model_sid).startswith("UGCGameObject_") else f"UGCGameObject_{model_sid}"
    px, py, pz = pos
    rx, ry, rz = rot
    sx, sy, sz = scale
    return {
        "__type__": "CustomData",
        "name": "_SceneDataArrayItem_",
        "value": {
            "avatarAnchorPoint": {"__type__": "Enum", "name": "_CustomDataItemName_", "value": ""},
            "boneName": {"__type__": "SkeletonPoint", "name": "_CustomDataItemName_", "value": bone_name},
            "gunAnchorPoint": {"__type__": "Enum", "name": "_CustomDataItemName_", "value": gun_anchor_point},
            "materialGroup": {"__type__": "Array", "itemtype": 28, "name": "_CustomDataItemName_", "value": {}},
            "model": {"__type__": "Model", "name": "_CustomDataItemName_", "value": model_ref},
            "partName": {"__type__": "String", "name": "_CustomDataItemName_", "value": part_name},
            "partType": {"__type__": "Enum", "name": "_CustomDataItemName_", "value": part_type},
            "position": {"__type__": "Vector3", "name": "_CustomDataItemName_", "value": {"x": px, "y": py, "z": pz}},
            "rotation": {"__type__": "Vector3", "name": "_CustomDataItemName_", "value": {"x": rx, "y": ry, "z": rz}},
            "scale": {"__type__": "Vector3", "name": "_CustomDataItemName_", "value": {"x": sx, "y": sy, "z": sz}},
        },
    }


def extract_asset_depend_str(map_dir: str, asset_id: str, *, resource_infos=None) -> str:
    """
    从地图 resourceList.data 自动生成 desc.json -> dependIds 所需的完整依赖串：
      - Type=16 (3D 模型: 枪身/配件/自定义 FBX) -> |t=53（自动兼容 dependInfo 与 dependIds 两种 meta 格式）
      - Type=5  (图片: 图标/准星)              -> |t=20
      - Type=7, pType=2 (弹药/道具 r2_*)       -> |t=52
    """
    clean_id = asset_id.removeprefix("UGCGameObject_").removeprefix("8_")
    rl_path = os.path.join(map_dir, "resourceList.data")
    # A read-only batch may reuse entries decoded from this exact revision of the map.
    if resource_infos is None:
        rl_items = dict(core.read_zc_container(rl_path))
        rl_obj = core.MiniBinV2Decoder(rl_items["resourceList.data"]).read_val()
        resource_infos = rl_obj.get("resouceInfos", [])
    for info in resource_infos:
        if info.get("id") != clean_id:
            continue
        t = info.get("Type")
        name = info.get("Name", clean_id)
        ver = info.get("version", 10)
        sid = info.get("sId", "")
        if t == 16:
            meta = json.loads(info["meta"]) if isinstance(info.get("meta"), str) else (info.get("meta") or {})
            if "dependInfo" in meta:
                dep_json = json.dumps({"dependInfo": meta["dependInfo"]}, ensure_ascii=False, separators=(",", ":"))
            elif "dependIds" in meta:
                dep_json = json.dumps({"dependIds": meta["dependIds"]}, ensure_ascii=False, separators=(",", ":"))
            else:
                dep_json = json.dumps({"dependInfo": []}, ensure_ascii=False, separators=(",", ":"))
            parts = [clean_id, f"v={ver}", f"name={name}", f"s3={sid}", f"dependIds={dep_json}"]
            if info.get("specMod"):
                parts.append(f"originModId={info['specMod']}")
            parts.append("t=53")
            return "|".join(parts)
        if t == 5:
            parts = [clean_id, f"v={ver}", f"name={name}", f"s3={sid}"]
            if info.get("specMod"):
                parts.append(f"originModId={info['specMod']}")
            parts.append("t=20")
            return "|".join(parts)
        if t == 7 and info.get("pType") == 2:
            parts = [clean_id, f"name={name}"]
            if info.get("specMod"):
                parts.append(f"originModId={info['specMod']}")
            parts.append("t=52")
            return "|".join(parts)
    raise KeyError(f"Asset {clean_id} not found in {rl_path}")


def build_gun_uprefab(
    *,
    rid: str,
    name: str,
    owner_uin: int,
    main_model_id: str,
    map_dir_for_deps: str = None,
    archetype: str = "ar",
    desc_text: str = "离线自研自定义枪械",
    icon_id: str = None,
    bullet_rid: str = None,
    projectile_rid: str = None,
    anchors: list = None,
    base_damage: float = 35,
    head_damage: float = 2.0,
    body_damage: float = 1.0,
    rpm: int = 650,
    max_ammo: int = 30,
    bullet_consume: int = 1,
    bullet_shrapnel: int = 1,
    range_m: float = 80,
    decay_start: float = 20,
    decay_finish: float = 40,
    decay_min: float = 0.7,
    penetration: float = 1.0,
    repel_distance: float = 0.0,
    fire_type: int = None,
    reload_type: int = None,
    trajectory_type: int = None,
    reload_time: float = 1.8,
    reload_time_empty: float = 2.5,
    ads_x_function: bool = False,
    scope_magnification: float = 1.5,
    scope_pic_id: str = None,
    ads_offset: tuple = (0, 0, 0),
    ads_x_scale: float = 15,
    fps_pos: tuple = (0, 0, 0),
    fps_rot: tuple = (0, 0, 0),
    fps_scale: tuple = (1, 1, 1),
    tps_pos: tuple = (-5, 12, -5),
    tps_rot: tuple = (0, 0, 0),
    tps_scale: tuple = (4, 4, 4),
    sound_fire=None,
    sound_reload=None,
    sound_reload_empty=None,
    sound_equip=None,
    cver: int = 81152,
    root_instance_id: int = None,
    extra_depend_ids: list = None,
    script_cid: str = None,
    script_name: str = None,
    ts: int = None,
):
    """
    构造 100% 符合迷你世界 3.0 原生协议的自定义枪械 .uprefab 二进制与 desc.json。
    """
    ts = int(ts or time.time())
    if archetype not in GUN_ARCHETYPE_PRESETS:
        raise ValueError(f"Unknown archetype {archetype!r}, choose from {list(GUN_ARCHETYPE_PRESETS)}")
    preset = GUN_ARCHETYPE_PRESETS[archetype]

    base_desc, base_data = _load_template("base_gun_v7.uprefab")
    desc = copy.deepcopy(base_desc)
    data = copy.deepcopy(base_data)

    # 1. AssetPrefab 顶层与根节点（root.instanceid 必须是整数！）
    data["name"] = name
    data["uuid"] = rid
    data["uin"] = int(owner_uin)
    data["createtime"] = ts
    data["modifytime"] = ts
    data["classType"] = 7
    data["copyid"] = 10105
    root = data["root"]
    root["name"] = name
    root["instanceparam"] = {"meshtype": 11, "objtype": 7}
    if root_instance_id is None:
        tail = "".join(c for c in rid.split("_")[-1] if c.isdigit())
        root_instance_id = 4335000000 + (int(tail) if tail else 1)
    root["instanceid"] = int(root_instance_id)

    # 2. ItemEdit 组件
    ie = _get_comp(root, "ItemEdit")
    ie["desc"] = desc_text
    _set_prop(ie, "copyid", 10105)
    ie["stackMax"] = 1
    if icon_id:
        icon_val = icon_id if str(icon_id).startswith("8_") else f"8_{icon_id}"
        _set_prop(ie, "icon", icon_val)
        ie["customicon"] = True
    fx, fy, fz = fps_pos
    frx, fry, frz = fps_rot
    fsx, fsy, fsz = fps_scale
    tx, ty, tz = tps_pos
    trx, try_, trz = tps_rot
    tsx, tsy, tsz = tps_scale
    _set_prop(ie, "fpsposition", {"x": fx, "y": fy, "z": fz})
    _set_prop(ie, "fpsrotation", {"x": frx, "y": fry, "z": frz})
    _set_prop(ie, "fpsscale", {"x": fsx, "y": fsy, "z": fsz})
    _set_prop(ie, "tpsposition", {"x": tx, "y": ty, "z": tz})
    _set_prop(ie, "tpsrotation", {"x": trx, "y": try_, "z": trz})
    _set_prop(ie, "tpsscale", {"x": tsx, "y": tsy, "z": tsz})

    # 3. Model 组件（主枪身 + 全部 3D 挂件组件）
    md = _get_comp(root, "Model")
    main_ref = main_model_id if main_model_id.startswith("UGCGameObject_") else f"UGCGameObject_{main_model_id}"
    _set_prop(md, "model", main_ref)
    md["useCustomModel"] = True
    md["visibility"] = True
    md["anchorMeshGroup"]["value"] = list(anchors) if anchors else {}

    # 4. GunEdit 组件（先灌入枪型动画/特效预设，再覆盖自定义数值）
    ge = _get_comp(root, "GunEdit")
    for pk, pv in preset.items():
        if pk in ge:
            _set_prop(ge, pk, pv)
    _set_prop(ge, "gunType", 1)
    _set_prop(ge, "fireType", preset["fireType"] if fire_type is None else fire_type)
    rt = preset["reloadType"] if reload_type is None else reload_type
    _set_prop(ge, "reloadType", rt)
    _set_prop(ge, "reloadTypeEmpty", rt)
    _set_prop(ge, "trajectoryType", preset["trajectoryType"] if trajectory_type is None else trajectory_type)

    ge["baseDamage"] = base_damage
    ge["headDamage"] = head_damage
    ge["bodyDamage"] = body_damage
    ge["rpm"] = rpm
    ge["maxAmmo"] = max_ammo
    ge["bulletConsume"] = bullet_consume
    ge["bulletShrapnel"] = bullet_shrapnel
    ge["range"] = range_m
    ge["decayStart"] = decay_start
    ge["decayFinish"] = decay_finish
    ge["decayMin"] = decay_min
    ge["penetration"] = penetration
    ge["repelDistance"] = repel_distance
    ge["reloadPhase2Time"] = reload_time
    ge["reloadPhase2TimeEmpty"] = reload_time_empty

    if bullet_rid:
        _set_prop(ge, "bulletId", bullet_rid)
    if projectile_rid is not None:
        _set_prop(ge, "projectileId", projectile_rid)
    elif (preset["trajectoryType"] if trajectory_type is None else trajectory_type) == 0:
        _set_prop(ge, "projectileId", 0)

    ge["adsXFunction"] = bool(ads_x_function)
    ge["adsXScale"] = ads_x_scale
    ge["scopeMagnification"] = scope_magnification
    ax, ay, az = ads_offset
    _set_prop(ge, "adsOffset", {"x": ax, "y": ay, "z": az})
    if scope_pic_id:
        sp_val = scope_pic_id if (isinstance(scope_pic_id, int) or str(scope_pic_id).startswith("8_")) else f"8_{scope_pic_id}"
        _set_prop(ge, "scopeXPic", sp_val)

    if sound_fire is not None:
        _set_prop(ge, "soundFire", sound_fire)
    if sound_reload is not None:
        _set_prop(ge, "soundReloadPhase2", sound_reload)
    if sound_reload_empty is not None:
        _set_prop(ge, "soundReloadPhase2Empty", sound_reload_empty)
    if sound_equip is not None:
        _set_prop(ge, "soundEquip", sound_equip)

    # 5. 可选挂载组件脚本
    if script_cid:
        root["components"].append({
            "__type__": "Component",
            "active": True,
            "name": script_cid,
            "properties": {},
        })

    # 6. 自动收集并装配 desc.json -> dependIds
    depends = []
    seen = set()

    def _add_dep(dep_str):
        if dep_str and dep_str not in seen:
            seen.add(dep_str)
            depends.append(dep_str)

    if map_dir_for_deps:
        # 图标
        if icon_id and str(icon_id).replace("8_", "").startswith("s_"):
            _add_dep(extract_asset_depend_str(map_dir_for_deps, str(icon_id)))
        # 主枪身 3D 模型
        _add_dep(extract_asset_depend_str(map_dir_for_deps, main_ref))
        # 全部 3D 配件组件模型
        for a in (anchors or []):
            am = a.get("value", {}).get("model", {}).get("value", "")
            if am and "s_" in am:
                _add_dep(extract_asset_depend_str(map_dir_for_deps, am))
        # 子弹与投射物
        if bullet_rid and str(bullet_rid).startswith("r2_"):
            _add_dep(extract_asset_depend_str(map_dir_for_deps, bullet_rid))
        if projectile_rid and str(projectile_rid).startswith("r2_"):
            _add_dep(extract_asset_depend_str(map_dir_for_deps, projectile_rid))
        # 开镜准星贴图
        if scope_pic_id and str(scope_pic_id).replace("8_", "").startswith("s_"):
            _add_dep(extract_asset_depend_str(map_dir_for_deps, str(scope_pic_id)))

    for ed in (extra_depend_ids or []):
        _add_dep(ed)
    if script_cid:
        _add_dep(f"{script_cid}|name={script_name or script_cid}|t=2")

    desc = {
        "cTime": ts,
        "cver": cver,
        "dependIds": depends,
        "dependTags": [],
        "id": rid,
        "noExport": False,
        "owner": int(owner_uin),
        "prefabType": 2,
        "type": 7,
        "useBuy": False,
        "useOpenResourceMod": False,
        "version": data.get("version", "7.0"),
    }

    # 使用 strict_c_int10=False 与原生 v7.0 .uprefab 保持一致
    bin_bytes = core.encode_minibin_v2(data, strict_c_int10=False)
    desc_bytes = json.dumps(desc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return bin_bytes, desc_bytes, data


def build_2part_gun_uprefab(
    *,
    rid: str,
    name: str,
    owner_uin: int,
    main_model_id: str,
    scope_model_id: str = None,
    map_dir_for_deps: str = None,
    archetype: str = "ar",
    scope_bone: str = "d_sight2",
    scope_pos: tuple = (0, 0, 0),
    scope_rot: tuple = BLENDER_ANCHOR_ROT,
    scope_scale: tuple = (1, 1, 1),
    extra_anchors: list = None,
    fps_pos: tuple = None,
    fps_rot: tuple = BLENDER_FPS_ROT,
    fps_scale: tuple = None,
    tps_pos: tuple = (0.00, 0.10, 0.04),
    tps_rot: tuple = BLENDER_TPS_ROT,
    tps_scale: tuple = (1.15, 1.15, 1.15),
    ads_offset: tuple = None,
    **kwargs,
):
    """
    默认「2 件套一体化 3D 枪械」封装器（最简商业化量产工作流）：
      - Part 1 主枪身 FBX (main_model_id)：机匣/枪管/护木/枪托/枪口合并绑定 `gun_body`、
        枪机绑 `bolt`、内置弹匣网格顶点 100% 严格仅绑 `d_mag1`（换弹直接在体内驱动 `d_mag1`），
        整体控面 <= 15,000（推荐 10,000~13,500）、<= 4 材质槽，无需外部弹匣/枪口/枪托 FBX。
      - Part 2 独立镀膜瞄准镜 FBX (scope_model_id)：保留独立（含 `lens` +Y 单面子节点），
        挂载 `d_sight2` 以配合 `gunVersion=1` / `adsXFunction=True` / `scopeXPic` 实现双态真开镜。
      - 自动匹配手枪（10221x 单手）或长枪（10218x 双手）实机校准位姿，也可显式传参覆盖。
    """
    anchors = []
    if scope_model_id:
        anchors.append(
            make_v7_blender_anchor(
                scope_model_id,
                scope_bone,
                "part_scope",
                pos=scope_pos,
                rot=scope_rot,
                scale=scope_scale,
            )
        )
    if extra_anchors:
        anchors.extend(extra_anchors)

    is_pistol = archetype == "pistol"
    if fps_pos is None:
        fps_pos = BLENDER_FPS_POS_PISTOL if is_pistol else BLENDER_FPS_POS_ERGONOMIC
    if fps_scale is None:
        fps_scale = BLENDER_FPS_SCALE_PISTOL if is_pistol else (0.44, 0.44, 0.44)
    if ads_offset is None:
        ads_offset = BLENDER_ADS_OFFSET_PISTOL if is_pistol else BLENDER_ADS_OFFSET_RIFLE

    return build_gun_uprefab(
        rid=rid,
        name=name,
        owner_uin=owner_uin,
        main_model_id=main_model_id,
        map_dir_for_deps=map_dir_for_deps,
        archetype=archetype,
        anchors=anchors,
        fps_pos=fps_pos,
        fps_rot=fps_rot,
        fps_scale=fps_scale,
        tps_pos=tps_pos,
        tps_rot=tps_rot,
        tps_scale=tps_scale,
        ads_offset=ads_offset,
        **kwargs,
    )


def verify_map_closed(log_path: str = DEFAULT_LOG_PATH):
    """写盘安全铁律：强制校验 GameApp.log 确认地图已退出。"""
    if not os.path.exists(log_path):
        raise RuntimeError(f"GameApp.log not found: {log_path}")
    lines = open(log_path, "r", encoding="utf-8", errors="ignore").read().splitlines()
    last_crt = max([i for i, l in enumerate(lines) if "World::World::create" in l] or [-1])
    last_rel = max([i for i, l in enumerate(lines) if "Release Sandbox System End!" in l] or [-1])
    if not (last_rel > last_crt):
        raise RuntimeError(f"REFUSED TO WRITE: Map is currently OPEN in Mini World! (last_crt={last_crt}, last_rel={last_rel})")


def register_item_to_map(
    map_dir: str,
    *,
    rid: str,
    name: str,
    uprefab_bin: bytes,
    uprefab_desc: bytes,
    icon_png_bytes: bytes,
    folder_idx: int = 119,
    ts: int = None,
    check_game_log: bool = True,
    log_path: str = DEFAULT_LOG_PATH,
):
    """
    执行原生自定义道具/枪械的完整 5 文件原子闭环注册：
      1. ugc/scene/prefabs/item/<RID>.uprefab
      2. ugc/scene/prefabs/item/<RID>.png_
      3. ugc/scene/allocatedids.json (itemAllocId, 10000000+N)
      4. string/38_0.t & string/38_1.t (<RID>?n)
      5. resourceList.data (Type=7, pType=2, FolderIdx=119, 精确 fSize)
    返回 (item_runtime_id, uprefab_fsize)。
    """
    if check_game_log:
        verify_map_closed(log_path)

    ts = int(ts or time.time())

    # 1. 写入 ugc/scene/prefabs/item/<RID>.uprefab & <RID>.png_
    item_dir = os.path.join(map_dir, "ugc", "scene", "prefabs", "item")
    up_path = os.path.join(item_dir, f"{rid}.uprefab")
    png_path = os.path.join(item_dir, f"{rid}.png_")
    core.write_zc_container(up_path, [
        (f"{rid}.uprefab", uprefab_bin),
        ("desc.json", uprefab_desc),
    ])
    core.atomic_write_bytes(png_path, icon_png_bytes)
    up_fsize = os.path.getsize(up_path)

    # 2. 更新 ugc/scene/allocatedids.json（分配或复用 10000000 + N）
    alloc_path = os.path.join(map_dir, "ugc", "scene", "allocatedids.json")
    alloc_obj, perm = core.decode_allocatedids(alloc_path)
    i_list = alloc_obj.setdefault("itemIds", [])
    existing_id = None
    for it in i_list:
        if it.get("resid") == rid:
            existing_id = it["id"]
            break
    if existing_id is None:
        next_seq = int(alloc_obj.get("itemAllocId", 0)) + 1
        existing_id = 10000000 + next_seq
        alloc_obj["itemAllocId"] = next_seq
        i_list.append({"id": existing_id, "resid": rid})
    core.atomic_write_bytes(alloc_path, core.encode_allocatedids(alloc_obj, perm))

    # 3. 更新 string/38_0.t & string/38_1.t（自定义道具与生物共用 38 号表！）
    s38_0_p = os.path.join(map_dir, "string", "38_0.t")
    s38_1_p = os.path.join(map_dir, "string", "38_1.t")
    s38_0 = json.loads(core.elkr_decode(open(s38_0_p, "r", encoding="utf-8").read())) if os.path.exists(s38_0_p) else {"fileIndex": "1", "fileStrNum": "0"}
    s38_1 = json.loads(core.elkr_decode(open(s38_1_p, "r", encoding="utf-8").read())) if os.path.exists(s38_1_p) else {}
    key_n = f"{rid}?n"
    s38_0[key_n] = "1"
    s38_1[key_n] = name
    s38_0["fileStrNum"] = str(sum(1 for k in s38_0 if k not in ("fileIndex", "fileStrNum")))
    core.atomic_write_bytes(s38_0_p, core.elkr_encode(json.dumps(s38_0, ensure_ascii=False, indent="\t", sort_keys=True).replace("\n", "\r\n")).encode("utf-8"))
    core.atomic_write_bytes(s38_1_p, core.elkr_encode(json.dumps(s38_1, ensure_ascii=False, indent="\t", sort_keys=True).replace("\n", "\r\n")).encode("utf-8"))

    # 4. 更新 resourceList.data（strict_c_int10=True，同步精确 fSize）
    rl_path = os.path.join(map_dir, "resourceList.data")
    rl_items = dict(core.read_zc_container(rl_path))
    rl_obj = core.MiniBinV2Decoder(rl_items["resourceList.data"]).read_val()
    rl_desc = json.loads(rl_items["desc.json"].decode("utf-8"))
    updated = False
    for info in rl_obj["resouceInfos"]:
        if info.get("id") == rid:
            info["Name"] = name
            info["fSize"] = up_fsize
            info["createTime"] = ts
            updated = True
            break
    if not updated:
        rl_obj["resouceInfos"].append({
            "FolderIdx": int(folder_idx),
            "Name": name,
            "Type": 7,
            "createTime": ts,
            "fSize": up_fsize,
            "id": rid,
            "pType": 2,
        })
    rl_desc["cTime"] = ts
    core.write_zc_container(rl_path, [
        ("desc.json", json.dumps(rl_desc, ensure_ascii=False, indent="\t").encode("utf-8")),
        ("resourceList.data", core.encode_minibin_v2(rl_obj, strict_c_int10=True)),
    ])

    return existing_id, up_fsize


if __name__ == "__main__":
    # 隔离沙箱端到端自测（绝不触碰当前打开的实机地图！）
    src_map = r"%APPDATA%\miniworddata110\data\w12345678901234"
    sandbox = os.path.join(SDK_DIR, "_sandbox_test_map")
    if os.path.exists(sandbox):
        shutil.rmtree(sandbox)
    for rel in [
        "resourceList.data",
        os.path.join("ugc", "scene", "allocatedids.json"),
        os.path.join("string", "38_0.t"),
        os.path.join("string", "38_1.t"),
    ]:
        dst = os.path.join(sandbox, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(os.path.join(src_map, rel), dst)

    # 构造一把同时混装「模组枪身 + 模组3D配件 + 自研上传FBX 3D挂件」的离线自定义枪！
    test_rid = "r2_1000000000000000001_9901"
    anchors = [
        make_anchor_part("s_332095316200775688", bone_name="d_mag1", gun_anchor_point="", part_name="mag_ext"),
        make_anchor_part("s_333638300581703685", bone_name="d_sight2", gun_anchor_point=1014, part_name="red_dot", pos=(0, 0, 0.01)),
        make_anchor_part("s_332095627535573000", bone_name="d_muzzle", gun_anchor_point="", part_name="muzzle"),
        make_anchor_part("s_332095953902755843", bone_name="d_stock", gun_anchor_point="", part_name="stock"),
        # 挂一个自研上传的 FBX 3D 模型作为枪侧挂饰组件！
        make_anchor_part("s_590836700261433351", bone_name="", gun_anchor_point=1014, part_name="charm_3d", pos=(0.08, 0.02, 0.0), scale=(0.06, 0.06, 0.06)),
    ]
    g_bin, g_desc, g_data = build_gun_uprefab(
        rid=test_rid,
        name="星枢脉冲冲锋枪",
        owner_uin=100000000,
        main_model_id="s_332361076135419909",  # MP5 主枪身
        map_dir_for_deps=sandbox,
        archetype="smg",
        desc_text="离线 SDK 构造：MP5 枪身 + 全套战术组件 + 自定义上传 3D 挂件",
        icon_id="s_332073511278436354",
        bullet_rid="r2_7450124065446302763_23030",
        anchors=anchors,
        base_damage=38,
        head_damage=2.2,
        rpm=820,
        max_ammo=50,
        ads_x_function=True,
        scope_magnification=1.8,
        scope_pic_id="s_332374526133362688",
        ads_offset=(0, -0.8, 0),
        sound_fire="s_332084359568908294",
        sound_reload="s_332084309753159686",
        sound_reload_empty="s_332084410047356935",
        sound_equip="s_332075729004093446",
    )
    sample_png = open(os.path.join(src_map, "ugc", "scene", "prefabs", "monster", "r1_1000000000000000001_9328.png_"), "rb").read()
    item_id, fsz = register_item_to_map(
        sandbox,
        rid=test_rid,
        name="星枢脉冲冲锋枪",
        uprefab_bin=g_bin,
        uprefab_desc=g_desc,
        icon_png_bytes=sample_png,
        check_game_log=False,
    )

    # 全量回读断言
    up_items = dict(core.read_zc_container(os.path.join(sandbox, "ugc", "scene", "prefabs", "item", f"{test_rid}.uprefab")))
    dec = core.MiniBinV2Decoder(up_items[f"{test_rid}.uprefab"]).read_val()
    desc_dec = json.loads(up_items["desc.json"].decode("utf-8"))
    alloc_dec, _ = core.decode_allocatedids(os.path.join(sandbox, "ugc", "scene", "allocatedids.json"))
    s38_1 = json.loads(core.elkr_decode(open(os.path.join(sandbox, "string", "38_1.t"), "r", encoding="utf-8").read()))
    rl_dec = core.MiniBinV2Decoder(dict(core.read_zc_container(os.path.join(sandbox, "resourceList.data")))["resourceList.data"]).read_val()
    rl_hit = [x for x in rl_dec["resouceInfos"] if x["id"] == test_rid][0]

    assert dec["name"] == "星枢脉冲冲锋枪" and isinstance(dec["root"]["instanceid"], int)
    assert len(desc_dec["dependIds"]) == 9  # icon + main + 5 anchors + bullet + scopePic
    assert item_id == 10000027 and alloc_dec["itemAllocId"] == 27
    assert s38_1[f"{test_rid}?n"] == "星枢脉冲冲锋枪"
    assert rl_hit["fSize"] == fsz and rl_hit["Type"] == 7 and rl_hit["pType"] == 2 and rl_hit["FolderIdx"] == 119

    print(f"[SANDBOX SELF-TEST PASSED 100%]")
    print(f"  RID={test_rid} | runtime itemId={item_id} | uprefab={fsz}B")
    print(f"  desc.json dependIds ({len(desc_dec['dependIds'])}):")
    for d in desc_dec["dependIds"]:
        print("    -", d[:110])
    shutil.rmtree(sandbox)
