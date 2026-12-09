# -*- coding: utf-8 -*-
"""
迷你世界 3.0 全类型自定义道具离线开发 SDK (miniworld_item_sdk)
====================================================================
基于实机地图 w12345678901234 官方引擎生成的 4 类原生 v8.0 模板逆向构建，
与 gun_sdk.py 共享同一套 5 文件原子闭环注册机制：
  1. 自定义装备 (copyid=10114, triggerType=9)  -> ItemEdit + Model + EquipEdit + DurabilityEdit
  2. 自定义投射物 (copyid=10103, triggerType=12) -> ItemEdit + Model + ProjectileEdit
  3. 自定义工具/近战 (copyid=10101, triggerType=10/8) -> ItemEdit + Model + ToolEdit + DurabilityEdit
  4. 自定义杂物/材料 (copyid=10100, triggerType=7) -> ItemEdit + Model (+ 可选 anchorMeshGroup / Lua 脚本组件)

全部支持：
  - 引用原版模型 (item_*, newModel_*) 或自研上传 3D FBX 模型 (UGCGameObject_s_*)
  - 自定义 PNG 图标 (8_s_* 或官方图标 0_* / itemid)
  - 自动从 resourceList.data 提取并写入 desc.json -> dependIds
  - 写盘前强制检查 GameApp.log 关图锁，原子写盘 + 全量回读校验
"""
import copy
import json
import os
import sys
import time

SDK_DIR = os.path.dirname(os.path.abspath(__file__))
TPL_DIR = os.path.join(SDK_DIR, "templates")

if SDK_DIR not in sys.path:
    sys.path.insert(0, SDK_DIR)
import creature_sdk as core
import gun_sdk as gsdk

# =============================================================================
# 实机跨地图逆向实证枚举常量表
# =============================================================================
# EquipEdit.slotType（装备穿戴槽位，跨地图实证）
# 经典原版 5 大槽位 (0~4) 可在任意空白/生存地图角色装备栏直接穿戴生效；
# 6~7 为 v8.0 新建默认/扩展装备槽（测试装备默认 6，荒宸玄金战盔=6、胸铠=7）。
EQUIP_SLOT = {
    "helmet": 0,            # 原版头盔槽 (一级~六级头盔 v8.0, anchor=106)
    "chest": 1,             # 原版胸甲/护甲槽 (皮甲 / 一级~六级护甲 v8.0, anchor=105)
    "leggings": 2,          # 原版护腿/胸挂槽 (皮护腿 / 一级~五级胸挂)
    "boots": 3,             # 原版靴子槽 (皮靴子, anchor=102/103)
    "cape": 4,              # 原版披风/背部槽 (一级~六级背包 / 火箭筒 / 披风, anchor=1105)
    "backpack": 4,          # 同 cape (背部槽)
    "v8_default": 6,        # v8.0 新建默认装备槽 / 扩展槽1 (测试装备 / 荒宸玄金战盔)
    "v8_chest": 7,          # v8.0 扩展槽2 (荒宸玄金胸铠)
    "helmet_tactical": 0,   # 别名 -> helmet
    "chest_vest": 1,        # 别名 -> chest
    "chest_rig": 2,         # 别名 -> leggings
    "boots_classic": 3,     # 别名 -> boots
}

# EquipEdit.parts[].anchorPoint（穿戴 3D 模型角色骨骼挂点）
EQUIP_ANCHOR = {
    "body_default": 100,    # 全身默认 (测试装备 newModel_11000066)
    "foot_left": 102,       # 左脚靴子
    "foot_right": 103,      # 右脚靴子
    "chest": 105,           # 躯干/胸甲 (荒宸玄金胸铠 / 护甲)
    "head": 106,            # 头部/头盔 (荒宸玄金战盔 / 防爆头盔)
    "back": 1105,           # 背部/披风/背包
}

# ToolEdit.type（工具/近战武器大类）
TOOL_TYPE = {
    "axe": 1,               # 斧（伐木/战斧）
    "pickaxe": 2,           # 镐（挖矿）
    "shovel": 3,            # 铲 / 锄
    "sword": 6,             # 剑 / 刀 / 锤 / 近战武器（测试工具默认值）
    "staff": 24,            # 法杖
    "fishing_rod": 31,      # 鱼竿
}

# ProjectileEdit 常用枚举
PROJ_ATTACK_TYPE = {
    "direct": 0,            # 单体直击（箭矢/法球）
    "splash": 1,            # 范围溅射（破片手雷/爆弹）
    "explosion": 2,         # 强力爆炸（普通手雷/玉米炮弹）
}

PROJ_DAMAGE_TYPE = {
    "physical": 1,          # 物理伤害
    "fire": 4,              # 火焰/爆炸伤害
    "toxin": 5,             # 毒素伤害
    "wither": 6,            # 凋零/剧毒伤害
    "lightning": 7,         # 雷电伤害
    "ice": 8,               # 寒冰伤害
    "chaos": 9,             # 混沌/激光伤害
}

PROJ_TRIGGER_COND = {
    "timer": 1,             # 定时触发
    "pierce": 2,            # 穿透触发
    "hit_any": 3,           # 碰撞生物/方块立即触发（默认）
    "range_or_delay": 4,    # 延时/范围触发（破片手雷用 4 + triggerDelay=1.5）
    "special": 5,           # 特殊标记触发
}

DEFAULT_ITEM_FOLDER_IDX = 39  # w12345678901234 实测 4 类原生道具均为 FolderIdx=39


def _load_item_template(tpl_name: str):
    p = os.path.join(TPL_DIR, tpl_name)
    zc = dict(core.read_zc_container(p))
    up_key = [k for k in zc if k.endswith(".uprefab")][0]
    data = core.MiniBinV2Decoder(zc[up_key]).read_val()
    desc = json.loads(zc["desc.json"].decode("utf-8"))
    return desc, data


def _get_comp(root: dict, comp_name: str) -> dict:
    for c in root.get("components", []):
        if c.get("name") == comp_name:
            return c["properties"]
    raise KeyError(f"Component {comp_name!r} not found")


def _set_prop(props: dict, key: str, val):
    if key in props and isinstance(props[key], dict) and "__type__" in props[key]:
        props[key]["value"] = val
    else:
        props[key] = val


def _norm_model_ref(model_id: str) -> str:
    if not model_id:
        return model_id
    s = str(model_id)
    if s.startswith(("item_", "newModel_", "UGCGameObject_", "mob_")):
        return s
    if s.startswith("s_"):
        return f"UGCGameObject_{s}"
    return s


def _apply_common_item_props(
    *,
    data: dict,
    rid: str,
    name: str,
    owner_uin: int,
    copyid: int,
    trigger_type: int,
    desc_text: str,
    stack_max: int,
    quality_level: int,
    icon_id,
    model_id: str,
    anchors: list,
    fps_pos: tuple,
    fps_rot: tuple,
    fps_scale: tuple,
    tps_pos: tuple,
    tps_rot: tuple,
    tps_scale: tuple,
    wield_scale: float,
    drop_item_size: float,
    show_fps_hand: bool,
    usable: bool,
    use_type: int,
    item_effects: list,
    root_instance_id: int,
    script_cid: str,
    ts: int,
):
    data["name"] = name
    data["uuid"] = rid
    data["uin"] = int(owner_uin)
    data["createtime"] = ts
    data["modifytime"] = ts
    data["classType"] = 7
    data["copyid"] = int(copyid)

    root = data["root"]
    root["name"] = name
    root["instanceparam"] = {"meshtype": 11, "objtype": 7}
    if root_instance_id is None:
        tail = "".join(c for c in rid.split("_")[-1] if c.isdigit())
        root_instance_id = 4336000000 + (int(tail) if tail else 1)
    root["instanceid"] = int(root_instance_id)

    ie = _get_comp(root, "ItemEdit")
    ie["desc"] = desc_text
    _set_prop(ie, "copyid", int(copyid))
    _set_prop(ie, "triggerType", int(trigger_type))
    ie["stackMax"] = int(stack_max)
    _set_prop(ie, "qualityLevel", int(quality_level))
    ie["dropItemSize"] = drop_item_size
    ie["wieldScale"] = wield_scale
    ie["showFPSHand"] = bool(show_fps_hand)
    ie["usable"] = bool(usable)
    _set_prop(ie, "useType", int(use_type))
    _set_prop(ie, "handleversion", 2)
    _set_prop(ie, "handleTpsVersion", 2)

    if item_effects is not None:
        ie["effects"]["value"] = list(item_effects) if item_effects else {}

    if icon_id is not None:
        s_ico = str(icon_id)
        if s_ico.startswith("s_"):
            _set_prop(ie, "icon", f"8_{s_ico}")
            ie["customicon"] = True
        elif s_ico.startswith(("8_", "0_")):
            _set_prop(ie, "icon", s_ico)
            ie["customicon"] = True
        else:
            _set_prop(ie, "icon", {"icon": "", "itemid": int(icon_id)})
            ie["customicon"] = False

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

    md = _get_comp(root, "Model")
    if model_id:
        _set_prop(md, "model", _norm_model_ref(model_id))
    md["useCustomModel"] = True
    md["visibility"] = True
    if anchors is not None:
        md["anchorMeshGroup"]["value"] = list(anchors) if anchors else {}

    if script_cid:
        root["components"].append({
            "__type__": "Component",
            "active": True,
            "name": script_cid,
            "properties": {},
        })


def _finalize_item_bytes(
    *,
    data: dict,
    rid: str,
    owner_uin: int,
    cver: int,
    ts: int,
    map_dir_for_deps: str,
    extra_asset_ids: list,
    extra_depend_ids: list,
    script_cid: str,
    script_name: str,
):
    depends = []
    seen = set()

    def _add(dep_str):
        if dep_str and dep_str not in seen:
            seen.add(dep_str)
            depends.append(dep_str)

    if map_dir_for_deps:
        root = data["root"]
        ie = _get_comp(root, "ItemEdit")
        md = _get_comp(root, "Model")
        ico = ie.get("icon", {}).get("value", "")
        if isinstance(ico, str) and ico.replace("8_", "").startswith("s_"):
            _add(gsdk.extract_asset_depend_str(map_dir_for_deps, ico))
        mval = md.get("model", {}).get("value", "")
        if isinstance(mval, str) and "s_" in mval:
            _add(gsdk.extract_asset_depend_str(map_dir_for_deps, mval))
        amg = md.get("anchorMeshGroup", {}).get("value", [])
        if isinstance(amg, dict):
            amg = list(amg.values())
        for a in amg:
            am = a.get("value", {}).get("model", {}).get("value", "")
            if isinstance(am, str) and "s_" in am:
                _add(gsdk.extract_asset_depend_str(map_dir_for_deps, am))
        for aid in (extra_asset_ids or []):
            if isinstance(aid, str) and ("s_" in aid or aid.startswith("r2_")):
                _add(gsdk.extract_asset_depend_str(map_dir_for_deps, aid))

    for ed in (extra_depend_ids or []):
        _add(ed)
    if script_cid:
        _add(f"{script_cid}|name={script_name or script_cid}|t=2")

    desc = {
        "cTime": ts,
        "cver": int(cver),
        "dependIds": depends,
        "dependTags": [],
        "id": rid,
        "noExport": False,
        "owner": int(owner_uin),
        "prefabType": 2,
        "type": 7,
        "useBuy": False,
        "useOpenResourceMod": False,
        "version": data.get("version", "8.0"),
    }
    bin_bytes = core.encode_minibin_v2(data, strict_c_int10=False)
    desc_bytes = json.dumps(desc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return bin_bytes, desc_bytes, data


# 复用 gun_sdk 的 Model.anchorMeshGroup 3D 挂件构造器（适用于杂物/工具/道具附加 3D 组件）
make_anchor_part = gsdk.make_anchor_part


# =============================================================================
# 辅助构造器：装备穿戴 3D 部件 / 装备 Buff 效果
# =============================================================================
def make_equip_part(
    model_id: str,
    anchor_point=105,
    pos: tuple = (0, 0, 0),
    rot: tuple = (0, 0, 0),
    scale: tuple = (1, 1, 1),
    mesh_type: int = 0,
    res_class: int = 0,
    relevant_id: int = -999,
) -> dict:
    """
    构造 EquipEdit.parts[] 穿戴部件项（严禁写 canbesimple:true，确保自定义位姿 100% 生效！）。
    anchor_point 可传整数或 EQUIP_ANCHOR 键名（如 'head'=106, 'chest'=105, 'back'=1105, 'body_default'=100）。
    """
    ap = EQUIP_ANCHOR[anchor_point] if isinstance(anchor_point, str) else int(anchor_point)
    px, py, pz = pos
    rx, ry, rz = rot
    sx, sy, sz = scale
    return {
        "__type__": "CustomData",
        "value": {
            "anchorPoint": {"__type__": "Enum", "value": ap},
            "meshType": {"__type__": "Number", "value": int(mesh_type)},
            "model": {"__type__": "Model", "value": _norm_model_ref(model_id)},
            "position": {"__type__": "Vector3", "value": {"x": px, "y": py, "z": pz}},
            "relevantID": {"__type__": "Number", "value": int(relevant_id)},
            "resClass": {"__type__": "Number", "value": int(res_class)},
            "rotation": {"__type__": "Vector3", "value": {"x": rx, "y": ry, "z": rz}},
            "scale": {"__type__": "Vector3", "value": {"x": sx, "y": sy, "z": sz}},
        },
    }


def make_equip_buff(buff_id: int = 1026, effect_opt5: int = 100510, sliding_val: float = 5, enable: bool = True) -> dict:
    """构造 EquipEdit.effects[] 穿戴常驻增益项（默认对齐测试装备官方格式）。"""
    return {
        "__type__": "CustomData",
        "value": {
            "effectOpt5": {"__type__": "Enum", "value": int(effect_opt5)},
            "effectSliding3_1": {"__type__": "Number", "value": sliding_val},
            "id": {"__type__": "Buff", "value": int(buff_id)},
            "isEnable": {"__type__": "Boolean", "value": bool(enable)},
        },
    }


# =============================================================================
# 1. 自定义装备生成器 (copyid=10114, triggerType=9)
# =============================================================================
def build_equip_uprefab(
    *,
    rid: str,
    name: str,
    owner_uin: int,
    map_dir_for_deps: str = None,
    desc_text: str = "离线自研自定义装备",
    icon_id=10114,
    model_id: str = "item_12202",
    slot_type="chest",
    equip_parts: list = None,
    equip_effects: list = None,
    armor_physical: float = 15,
    armor_range: float = 10,
    armor_explosion: float = 10,
    armor_burn: float = 0,
    armor_toxin: float = 0,
    armor_magic: float = 0,
    armor_chaos: float = 0,
    armor_punch: float = 0,
    repel_res: float = 0,
    duration: int = 200,
    repair_id: int = 11307,
    repair_amount: int = 30,
    quality_level: int = 3,
    anchors: list = None,
    fps_pos: tuple = (0, 0, 0),
    fps_rot: tuple = (0, 0, 0),
    fps_scale: tuple = (0.6, 0.6, 0.6),
    tps_pos: tuple = (0, 0, 0),
    tps_rot: tuple = (0, 0, 0),
    tps_scale: tuple = (1, 1, 1),
    cver: int = 81152,
    root_instance_id: int = None,
    extra_depend_ids: list = None,
    script_cid: str = None,
    script_name: str = None,
    ts: int = None,
):
    ts = int(ts or time.time())
    _, base_data = _load_item_template("测试装备.uprefab")
    data = copy.deepcopy(base_data)

    _apply_common_item_props(
        data=data, rid=rid, name=name, owner_uin=owner_uin,
        copyid=10114, trigger_type=9, desc_text=desc_text,
        stack_max=1, quality_level=quality_level, icon_id=icon_id,
        model_id=model_id, anchors=anchors,
        fps_pos=fps_pos, fps_rot=fps_rot, fps_scale=fps_scale,
        tps_pos=tps_pos, tps_rot=tps_rot, tps_scale=tps_scale,
        wield_scale=0.6, drop_item_size=1, show_fps_hand=False,
        usable=False, use_type=0, item_effects=None,
        root_instance_id=root_instance_id, script_cid=script_cid, ts=ts,
    )

    root = data["root"]
    eq = _get_comp(root, "EquipEdit")
    st = EQUIP_SLOT[slot_type] if isinstance(slot_type, str) else int(slot_type)
    _set_prop(eq, "slotType", st)
    _set_prop(eq, "equipArmorPhysical", armor_physical)
    _set_prop(eq, "equipArmorRange", armor_range)
    _set_prop(eq, "equipArmorExplosion", armor_explosion)
    _set_prop(eq, "equipArmorBurn", armor_burn)
    _set_prop(eq, "equipArmorToxin", armor_toxin)
    _set_prop(eq, "equipArmorMagic", armor_magic)
    _set_prop(eq, "equipArmorChaos", armor_chaos)
    _set_prop(eq, "equipArmorPunch", armor_punch)
    _set_prop(eq, "equipRepelRes", repel_res)

    extra_assets = []
    if equip_parts is not None:
        eq["parts"]["value"] = list(equip_parts) if equip_parts else {}
        for pt in equip_parts:
            pm = pt.get("value", {}).get("model", {}).get("value", "")
            if isinstance(pm, str) and "s_" in pm:
                extra_assets.append(pm)
    if equip_effects is not None:
        eq["effects"]["value"] = list(equip_effects) if equip_effects else {}

    dur = _get_comp(root, "DurabilityEdit")
    dur["duration"] = int(duration)
    dur["repairAmount1"] = int(repair_amount)
    _set_prop(dur, "repairID1", int(repair_id))

    return _finalize_item_bytes(
        data=data, rid=rid, owner_uin=owner_uin, cver=cver, ts=ts,
        map_dir_for_deps=map_dir_for_deps, extra_asset_ids=extra_assets,
        extra_depend_ids=extra_depend_ids, script_cid=script_cid, script_name=script_name,
    )


# =============================================================================
# 2. 自定义投射物 / 投掷物 / 弹药生成器 (copyid=10103, triggerType=12)
# =============================================================================
def build_projectile_uprefab(
    *,
    rid: str,
    name: str,
    owner_uin: int,
    map_dir_for_deps: str = None,
    desc_text: str = "离线自研自定义投射物",
    icon_id=10103,
    model_id: str = "item_12051",
    stack_max: int = 64,
    quality_level: int = 2,
    attack_value: float = 35,
    attack_type="direct",
    damage_type="physical",
    init_speed: float = 320,
    gravity: float = 2.5,
    use_gravity: bool = True,
    can_throw: bool = True,
    b_break: bool = False,
    pickable: bool = False,
    physx_switch: bool = False,
    drag: float = 0.3,
    angular_drag: float = 0.5,
    mass: float = 1500,
    speed_decay: float = 0,
    accumulator_time: float = 0.5,
    accumulator_type: int = 0,
    trigger_condition="hit_any",
    trigger_delay: float = 0,
    model_scale: float = 1.0,
    material_id: int = 11,
    tail_effect: int = 0,
    trigger_effect: int = 0,
    trigger_sound=0,
    use_effects: list = None,
    anchors: list = None,
    fps_pos: tuple = (0, 0, 0),
    fps_rot: tuple = (0, 0, 0),
    fps_scale: tuple = (0.6, 0.6, 0.6),
    tps_pos: tuple = (0, 0, 0),
    tps_rot: tuple = (0, 0, 0),
    tps_scale: tuple = (1, 1, 1),
    cver: int = 81152,
    root_instance_id: int = None,
    extra_depend_ids: list = None,
    script_cid: str = None,
    script_name: str = None,
    ts: int = None,
):
    ts = int(ts or time.time())
    _, base_data = _load_item_template("测试投射物.uprefab")
    data = copy.deepcopy(base_data)

    _apply_common_item_props(
        data=data, rid=rid, name=name, owner_uin=owner_uin,
        copyid=10103, trigger_type=12, desc_text=desc_text,
        stack_max=stack_max, quality_level=quality_level, icon_id=icon_id,
        model_id=model_id, anchors=anchors,
        fps_pos=fps_pos, fps_rot=fps_rot, fps_scale=fps_scale,
        tps_pos=tps_pos, tps_rot=tps_rot, tps_scale=tps_scale,
        wield_scale=0.6, drop_item_size=1, show_fps_hand=False,
        usable=False, use_type=0, item_effects=None,
        root_instance_id=root_instance_id, script_cid=script_cid, ts=ts,
    )

    pe = _get_comp(data["root"], "ProjectileEdit")
    at = PROJ_ATTACK_TYPE[attack_type] if isinstance(attack_type, str) else int(attack_type)
    dt = PROJ_DAMAGE_TYPE[damage_type] if isinstance(damage_type, str) else int(damage_type)
    tc = PROJ_TRIGGER_COND[trigger_condition] if isinstance(trigger_condition, str) else int(trigger_condition)

    pe["attackValue"] = attack_value
    _set_prop(pe, "attackType", at)
    _set_prop(pe, "damageType", dt)
    pe["initSpeed"] = init_speed
    pe["gravity"] = gravity
    pe["useGravity"] = bool(use_gravity)
    pe["canThrow"] = bool(can_throw)
    pe["bBreak"] = bool(b_break)
    pe["pickable"] = bool(pickable)
    pe["physxSwitch"] = bool(physx_switch)
    pe["drag"] = drag
    pe["angularDrag"] = angular_drag
    pe["mass"] = mass
    pe["speedDecay"] = speed_decay
    pe["accumulatorTime"] = accumulator_time
    _set_prop(pe, "accumulatorType", int(accumulator_type))
    _set_prop(pe, "triggerCondition", tc)
    pe["triggerDelay"] = trigger_delay
    pe["modelScale"] = model_scale
    _set_prop(pe, "materialID", int(material_id))
    _set_prop(pe, "tailEffect", int(tail_effect))
    _set_prop(pe, "triggerEffect", int(trigger_effect))
    _set_prop(pe, "triggerSound", trigger_sound)
    if use_effects is not None:
        pe["useEffect"]["value"] = list(use_effects) if use_effects else {}

    return _finalize_item_bytes(
        data=data, rid=rid, owner_uin=owner_uin, cver=cver, ts=ts,
        map_dir_for_deps=map_dir_for_deps, extra_asset_ids=[],
        extra_depend_ids=extra_depend_ids, script_cid=script_cid, script_name=script_name,
    )


# =============================================================================
# 3. 自定义工具 / 近战武器生成器 (copyid=10101, triggerType=10/8)
# =============================================================================
def build_tool_uprefab(
    *,
    rid: str,
    name: str,
    owner_uin: int,
    map_dir_for_deps: str = None,
    desc_text: str = "离线自研自定义工具/近战武器",
    icon_id="0_10002",
    model_id: str = "item_11012",
    tool_type="sword",
    trigger_type: int = 10,
    attack: float = 30,
    attack_fire: float = 0,
    attack_ice: float = 0,
    attack_magic: float = 0,
    attack_poison: float = 0,
    attack_wither: float = 0,
    efficiency: float = 120,
    level: int = 4,
    atk_duration: float = 1,
    collect_duration: float = 1,
    atk_combo_seq: str = "",
    combo_timer: float = 1,
    accumulator_time: float = 0,
    duration: int = 300,
    repair_id: int = 11627,
    repair_amount: int = 50,
    quality_level: int = 3,
    anchors: list = None,
    fps_pos: tuple = (0, 0, 0),
    fps_rot: tuple = (0, 0, 0),
    fps_scale: tuple = (0.6, 0.6, 0.6),
    tps_pos: tuple = (0, 0, 0),
    tps_rot: tuple = (0, 0, 0),
    tps_scale: tuple = (1, 1, 1),
    cver: int = 81152,
    root_instance_id: int = None,
    extra_depend_ids: list = None,
    script_cid: str = None,
    script_name: str = None,
    ts: int = None,
):
    ts = int(ts or time.time())
    _, base_data = _load_item_template("测试工具.uprefab")
    data = copy.deepcopy(base_data)

    _apply_common_item_props(
        data=data, rid=rid, name=name, owner_uin=owner_uin,
        copyid=10101, trigger_type=trigger_type, desc_text=desc_text,
        stack_max=1, quality_level=quality_level, icon_id=icon_id,
        model_id=model_id, anchors=anchors,
        fps_pos=fps_pos, fps_rot=fps_rot, fps_scale=fps_scale,
        tps_pos=tps_pos, tps_rot=tps_rot, tps_scale=tps_scale,
        wield_scale=0.6, drop_item_size=1, show_fps_hand=False,
        usable=False, use_type=0, item_effects=None,
        root_instance_id=root_instance_id, script_cid=script_cid, ts=ts,
    )

    root = data["root"]
    te = _get_comp(root, "ToolEdit")
    tt = TOOL_TYPE[tool_type] if isinstance(tool_type, str) else int(tool_type)
    _set_prop(te, "type", tt)
    te["attack"] = attack
    te["attackFire"] = attack_fire
    te["attackIce"] = attack_ice
    te["attackMagic"] = attack_magic
    te["attackPoison"] = attack_poison
    te["attackWither"] = attack_wither
    te["efficiency"] = efficiency
    te["level"] = int(level)
    te["atkDuration"] = atk_duration
    te["collectDuration"] = collect_duration
    te["atkComboSeq"] = atk_combo_seq
    te["comboTimer"] = combo_timer
    _set_prop(te, "accumulatorTime", accumulator_time)
    _set_prop(te, "duration", int(duration))
    _set_prop(te, "repairAmount1", int(repair_amount))
    _set_prop(te, "repairID1", int(repair_id))

    dur = _get_comp(root, "DurabilityEdit")
    dur["duration"] = int(duration)
    dur["repairAmount1"] = int(repair_amount)
    _set_prop(dur, "repairID1", int(repair_id))

    return _finalize_item_bytes(
        data=data, rid=rid, owner_uin=owner_uin, cver=cver, ts=ts,
        map_dir_for_deps=map_dir_for_deps, extra_asset_ids=[],
        extra_depend_ids=extra_depend_ids, script_cid=script_cid, script_name=script_name,
    )


# =============================================================================
# 4. 自定义杂物 / 材料 / 任务道具生成器 (copyid=10100, triggerType=7)
# =============================================================================
def build_misc_uprefab(
    *,
    rid: str,
    name: str,
    owner_uin: int,
    map_dir_for_deps: str = None,
    desc_text: str = "离线自研自定义材料/杂物",
    icon_id="0_33004",
    model_id: str = "item_10125",
    stack_max: int = 64,
    quality_level: int = 2,
    usable: bool = False,
    use_type: int = 0,
    item_effects: list = None,
    anchors: list = None,
    fps_pos: tuple = (0, 0, 0),
    fps_rot: tuple = (0, 0, 0),
    fps_scale: tuple = (0.6, 0.6, 0.6),
    tps_pos: tuple = (0, 0, 0),
    tps_rot: tuple = (0, 0, 0),
    tps_scale: tuple = (1, 1, 1),
    cver: int = 81152,
    root_instance_id: int = None,
    extra_depend_ids: list = None,
    script_cid: str = None,
    script_name: str = None,
    ts: int = None,
):
    ts = int(ts or time.time())
    _, base_data = _load_item_template("测试杂物.uprefab")
    data = copy.deepcopy(base_data)

    _apply_common_item_props(
        data=data, rid=rid, name=name, owner_uin=owner_uin,
        copyid=10100, trigger_type=7, desc_text=desc_text,
        stack_max=stack_max, quality_level=quality_level, icon_id=icon_id,
        model_id=model_id, anchors=anchors if anchors is not None else [],
        fps_pos=fps_pos, fps_rot=fps_rot, fps_scale=fps_scale,
        tps_pos=tps_pos, tps_rot=tps_rot, tps_scale=tps_scale,
        wield_scale=0.6, drop_item_size=1, show_fps_hand=False,
        usable=usable, use_type=use_type, item_effects=item_effects,
        root_instance_id=root_instance_id, script_cid=script_cid, ts=ts,
    )

    return _finalize_item_bytes(
        data=data, rid=rid, owner_uin=owner_uin, cver=cver, ts=ts,
        map_dir_for_deps=map_dir_for_deps, extra_asset_ids=[],
        extra_depend_ids=extra_depend_ids, script_cid=script_cid, script_name=script_name,
    )


# =============================================================================
# 统一注册 + 回读校验封装（默认 FolderIdx=39，强制检查 GameApp.log 关图锁！）
# =============================================================================
def register_custom_item(
    map_dir: str,
    *,
    rid: str,
    name: str,
    uprefab_bin: bytes,
    uprefab_desc: bytes,
    icon_png_bytes: bytes,
    folder_idx: int = DEFAULT_ITEM_FOLDER_IDX,
    ts: int = None,
    check_game_log: bool = True,
):
    return gsdk.register_item_to_map(
        map_dir,
        rid=rid,
        name=name,
        uprefab_bin=uprefab_bin,
        uprefab_desc=uprefab_desc,
        icon_png_bytes=icon_png_bytes,
        folder_idx=folder_idx,
        ts=ts,
        check_game_log=check_game_log,
    )


def verify_item_in_map(map_dir: str, rid: str, expected_name: str, expected_copyid: int, expected_comps: tuple):
    """全量回读校验：.uprefab 二进制、desc.json、.png_、allocatedids.json、string/38_0&1.t、resourceList.data、0 残留。"""
    up_p = os.path.join(map_dir, "ugc", "scene", "prefabs", "item", f"{rid}.uprefab")
    png_p = os.path.join(map_dir, "ugc", "scene", "prefabs", "item", f"{rid}.png_")
    assert os.path.exists(up_p) and os.path.exists(png_p), f"Missing prefab/png for {rid}"
    zc = dict(core.read_zc_container(up_p))
    dec = core.MiniBinV2Decoder(zc[f"{rid}.uprefab"]).read_val()
    desc = json.loads(zc["desc.json"].decode("utf-8"))
    assert dec["name"] == expected_name, f"name mismatch: {dec['name']}"
    assert dec["copyid"] == expected_copyid, f"copyid mismatch: {dec['copyid']}"
    comps = [c["name"] for c in dec["root"]["components"]]
    for ec in expected_comps:
        assert ec in comps, f"Missing component {ec} in {comps}"
    # resourceList.data exact fSize check
    rl_obj = core.MiniBinV2Decoder(dict(core.read_zc_container(os.path.join(map_dir, "resourceList.data")))["resourceList.data"]).read_val()
    rl_hit = [x for x in rl_obj["resouceInfos"] if x.get("id") == rid]
    assert rl_hit and rl_hit[0]["fSize"] == os.path.getsize(up_p), f"resourceList fSize mismatch for {rid}"
    # allocatedids check
    aid_obj, _ = core.decode_allocatedids(os.path.join(map_dir, "ugc", "scene", "allocatedids.json"))
    aid_hit = [x for x in aid_obj["itemIds"] if x.get("resid") == rid]
    assert aid_hit, f"allocatedids missing {rid}"
    # string/38_1.t check
    s38_1 = json.loads(core.elkr_decode(open(os.path.join(map_dir, "string", "38_1.t"), "r", encoding="utf-8").read()))
    assert s38_1.get(f"{rid}?n") == expected_name, f"string/38_1.t mismatch for {rid}"
    # zero temp leftovers check
    bad = [os.path.join(dp, fn) for dp, _, fns in os.walk(map_dir) for fn in fns if fn.endswith((".tmp", ".bak"))]
    assert not bad, f"Temp leftovers found: {bad}"
    return aid_hit[0]["id"], len(desc["dependIds"]), comps
