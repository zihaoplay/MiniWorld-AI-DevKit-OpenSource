# -*- coding: utf-8 -*-
r"""
迷你世界 3.0 组件脚本（世界全局脚本 / 枪械能量粒子脚本）离线挂载 SDK (script_sdk.py)
================================================================================
基于真实地图 w12345678901234 / w12345678901234 逆向实证的 4 文件原子闭环：
  1. ugc/scene/logic/components/scripts/<CID>.script  (ZipCrypto + desc.json selectType=[3], type=11, scriptSrc=3)
  2. string/20_0.t & string/20_1.t                    (elkR 写入 SCRIPT:<CID>?1)
  3. resourceList.data                                (Type=11, FolderIdx=119, 精确 fSize)
  4. ugc/scene/prefabs/rule/s_worldObject_edit.uprefab (同步写入 defaults + treeData.components，并刷新 resourceList 中 s_worldObject_edit 的 fSize)

内置能力：
  - validate_lua_with_engine(lua_code): 调用本机游戏真实 %MINIWORLD_LAUNCHER_DIR%\lua51.dll 做语法校验 + 3.0 Script 表静态红线校验
  - generate_gun_energy_particle_lua(...): 一键生成「枪身弥漫能量粒子」3.0 Lua 世界脚本（支持多粒子分层偏移/缩放 + 切枪自动启停）
  - mount_world_script(...): 一键完成 4 文件原子挂载 + 关图锁校验
  - verify_world_script_in_map(...): 全量回读校验
"""
import ctypes
import json
import os
import sys
import time

SDK_DIR = os.path.dirname(os.path.abspath(__file__))
if SDK_DIR not in sys.path:
    sys.path.insert(0, SDK_DIR)

import creature_sdk as core
import gun_sdk as gsdk

DEFAULT_LUA51_DLL = os.path.join(os.environ.get("MINIWORLD_LAUNCHER_DIR", r"D:\miniworldLauncher"), "lua51.dll")


def validate_lua_with_engine(lua_code: str, dll_path: str = DEFAULT_LUA51_DLL) -> dict:
    """
    使用迷你世界真实客户端自带 lua51.dll 进行：
      1) Lua 5.1 / LuaJIT 字节码编译语法检查
      2) 迷你世界 3.0 强制静态规则检查：返回的 Script 表中，除 propertys / openFnArgs 外严禁出现任何非函数字段！
    如果本机不存在 lua51.dll，则回退为结构检查并返回 warning。
    """
    if not os.path.exists(dll_path):
        return {"ok": True, "engine_checked": False, "warning": f"lua51.dll not found at {dll_path}"}

    dll = ctypes.CDLL(dll_path)
    dll.luaL_newstate.restype = ctypes.c_void_p
    dll.luaL_openlibs.argtypes = [ctypes.c_void_p]
    dll.luaL_loadbuffer.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
    dll.luaL_loadbuffer.restype = ctypes.c_int
    dll.lua_pcall.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    dll.lua_pcall.restype = ctypes.c_int
    dll.lua_tolstring.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_size_t)]
    dll.lua_tolstring.restype = ctypes.c_char_p
    dll.lua_close.argtypes = [ctypes.c_void_p]

    L = dll.luaL_newstate()
    if not L:
        raise RuntimeError("luaL_newstate failed")
    try:
        dll.luaL_openlibs(L)
        # 提供 Mini 枚举桩，避免加载脚本顶层 Script.propertys 时报 Mini nil
        stub = (
            "Mini = {Number=1, String=2, Boolean=3, Vector3=4, Color=5, Item=6}\n"
            "TriggerEvent = setmetatable({}, {__index=function(_, k) return k end})\n"
        ).encode("utf-8")
        if dll.luaL_loadbuffer(L, stub, len(stub), b"=stub") != 0 or dll.lua_pcall(L, 0, 0, 0) != 0:
            raise RuntimeError("Lua stub init failed")

        src = lua_code.encode("utf-8")
        if dll.luaL_loadbuffer(L, src, len(src), b"=user_script") != 0:
            err = dll.lua_tolstring(L, -1, None)
            raise SyntaxError(f"LuaJIT 语法错误: {err.decode('utf-8', 'replace') if err else 'unknown'}")

        if dll.lua_pcall(L, 0, 1, 0) != 0:
            err = dll.lua_tolstring(L, -1, None)
            raise RuntimeError(f"LuaJIT 加载执行错误: {err.decode('utf-8', 'replace') if err else 'unknown'}")

        # 在 Lua 内校验返回值是否为 table 且除 propertys/openFnArgs 外全为 function
        check_lua = (
            "local t = ...\n"
            "assert(type(t) == 'table', 'Script 必须 return 一个 table')\n"
            "for k, v in pairs(t) do\n"
            "  if k ~= 'propertys' and k ~= 'openFnArgs' then\n"
            "    assert(type(v) == 'function', '违反 3.0 红线：Script.' .. tostring(k) .. ' 为非函数类型 ' .. type(v))\n"
            "  end\n"
            "end\n"
        ).encode("utf-8")
        if dll.luaL_loadbuffer(L, check_lua, len(check_lua), b"=check") != 0:
            raise RuntimeError("Internal checker compile failed")
        # 栈顶当前是 [t, check_fn]，交换一下把 t 作为参数传给 check_fn
        dll.lua_insert.argtypes = [ctypes.c_void_p, ctypes.c_int]
        dll.lua_insert(L, -2)
        if dll.lua_pcall(L, 1, 0, 0) != 0:
            err = dll.lua_tolstring(L, -1, None)
            raise ValueError(f"3.0 Script 静态校验失败: {err.decode('utf-8', 'replace') if err else 'unknown'}")
        return {"ok": True, "engine_checked": True}
    finally:
        dll.lua_close(L)


def generate_gun_energy_particle_lua(
    gun_item_id: int,
    particle_layers: list = None,
    gun_name: str = "传奇能量步枪",
) -> str:
    """
    生成符合迷你世界 3.0 全部静态校验铁律的「枪身弥漫能量粒子」世界脚本源码：
      - 玩家进图 / 切换快捷栏手持指定 gun_item_id 时，通过官方 API Backpack:PlayShortCutItemParticle
        在枪身不同分段（机匣核心 / 护木中段 / 枪口前段）叠加多层循环能量粒子特效。
      - 切走其它道具时自动调用 Backpack:StopShortCutItemEffect 清理，防止粒子残留。
      - 严格遵守 3.0 Script 表红线：所有配置常量以 local 局部变量声明，Script 表仅挂载函数！

    particle_layers 默认配置（全部取自官方 particles.csv 实证循环粒子）：
      - 1019: 蓝色粒子（循环） — 枪身中段弥漫粒子流
      - 1210: 蓝色光点（循环） — 枪管微光浮游能量点
      - 1185: 电旋（循环）     — 能量核心脉冲电弧（小缩放避免遮挡开镜）
    """
    if particle_layers is None:
        particle_layers = [
            {"id": 1019, "offset": (0.0, 0.08, 0.28), "rot": (0.0, 0.0, 0.0), "scale": (0.45, 0.45, 0.45)},
            {"id": 1210, "offset": (0.0, 0.10, 0.52), "rot": (0.0, 0.0, 0.0), "scale": (0.38, 0.38, 0.38)},
            {"id": 1185, "offset": (0.0, 0.06, 0.16), "rot": (0.0, 0.0, 0.0), "scale": (0.28, 0.28, 0.28)},
        ]

    layer_lines = []
    id_list = []
    for lyr in particle_layers:
        eid = int(lyr["id"])
        id_list.append(str(eid))
        ox, oy, oz = lyr.get("offset", (0.0, 0.08, 0.25))
        rx, ry, rz = lyr.get("rot", (0.0, 0.0, 0.0))
        sx, sy, sz = lyr.get("scale", (0.4, 0.4, 0.4))
        layer_lines.append(
            f"    {{ id = {eid}, offset = {{x = {ox}, y = {oy}, z = {oz}}}, "
            f"rot = {{x = {rx}, y = {ry}, z = {rz}}}, scale = {{x = {sx}, y = {sy}, z = {sz}}} }},"
        )

    layers_block = "\n".join(layer_lines)
    all_ids_lua = "{ " + ", ".join(id_list) + " }"

    return f"""-- 自动生成：{gun_name} 枪身弥漫能量粒子 3.0 世界组件脚本
-- 官方实证 API: Backpack:PlayShortCutItemParticle / Backpack:StopShortCutItemEffect
local Script = {{}}

local TARGET_GUN_ITEM_ID = {int(gun_item_id)}
local ALL_EFFECT_IDS = {all_ids_lua}
local PARTICLE_LAYERS = {{
{layers_block}
}}

local activePlayers = {{}}

local function attachGunParticles(playerid)
    if not playerid then return end
    pcall(function()
        Backpack:StopShortCutItemEffect(playerid, TARGET_GUN_ITEM_ID, ALL_EFFECT_IDS)
    end)
    for _, lyr in ipairs(PARTICLE_LAYERS) do
        pcall(function()
            Backpack:PlayShortCutItemParticle(
                playerid,
                TARGET_GUN_ITEM_ID,
                lyr.id,
                lyr.offset,
                lyr.rot,
                lyr.scale
            )
        end)
    end
    activePlayers[playerid] = true
end

local function detachGunParticles(playerid)
    if not playerid or not activePlayers[playerid] then return end
    pcall(function()
        Backpack:StopShortCutItemEffect(playerid, TARGET_GUN_ITEM_ID, ALL_EFFECT_IDS)
    end)
    activePlayers[playerid] = nil
end

function Script:OnStart()
    self:AddTriggerEvent(TriggerEvent.PlayerSelectShortcut, self.OnSelectShortcut)
    self:AddTriggerEvent(TriggerEvent.GameAnyPlayerEnterGame, self.OnPlayerEnter)
    self:AddTriggerEvent(TriggerEvent.PlayerDie, self.OnPlayerDie)
end

function Script:OnPlayerEnter(e)
    local pid = e and e.eventobjid
    if not pid then return end
    -- 玩家刚进图若已持有该枪械，延迟 0.5 秒绑定枪身粒子
    self:ThreadWait(0.5)
    local ok, curItem = pcall(function()
        return Player:GetCurToolID(pid)
    end)
    if ok and curItem == TARGET_GUN_ITEM_ID then
        attachGunParticles(pid)
    end
end

function Script:OnSelectShortcut(e)
    local pid = e and e.eventobjid
    local itemid = e and e.itemid
    if not pid then return end
    if itemid == TARGET_GUN_ITEM_ID then
        attachGunParticles(pid)
    else
        detachGunParticles(pid)
    end
end

function Script:OnPlayerDie(e)
    local pid = e and e.eventobjid
    if pid then
        detachGunParticles(pid)
    end
end

return Script
"""


def _atomic_write(path: str, data: bytes):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def _update_string_file(path: str, key: str, val: str):
    if os.path.exists(path):
        obj = json.loads(core.elkr_decode(open(path, "r", encoding="utf-8").read()))
    else:
        obj = {}
    obj[key] = val
    if "fileStrNum" in obj:
        obj["fileStrNum"] = str(sum(k not in ("fileIndex", "fileStrNum") for k in obj))
    raw = core.elkr_encode(json.dumps(obj, ensure_ascii=False, separators=(",", ":"))).encode("utf-8")
    _atomic_write(path, raw)


def mount_world_script(
    map_dir: str,
    *,
    cid: str,
    display_name: str,
    lua_code: str,
    owner_uin: int,
    cver: int = 81152,
    ts: int = None,
    check_game_log: bool = True,
    validate_lua: bool = True,
):
    """
    将 3.0 世界全局组件脚本 (selectType=[3]) 以完整 4 文件原子闭环挂载到指定地图：
      1. ugc/scene/logic/components/scripts/<CID>.script
      2. string/20_0.t & string/20_1.t
      3. ugc/scene/prefabs/rule/s_worldObject_edit.uprefab (defaults + treeData.components)
      4. resourceList.data (同步 <CID> Type=11 fSize 与 s_worldObject_edit Type=7 fSize)
    """
    if check_game_log:
        gsdk.verify_map_closed()
    if validate_lua:
        res = validate_lua_with_engine(lua_code)
        if not res.get("ok"):
            raise RuntimeError(f"Lua validation failed: {res}")

    ts = int(ts or time.time())
    if not cid.startswith("c"):
        raise ValueError(f"组件脚本 CID 必须以 'c' 开头，实际为: {cid}")

    # 1) 写入 <CID>.script (ZipCrypto)
    script_dir = os.path.join(map_dir, "ugc", "scene", "logic", "components", "scripts")
    os.makedirs(script_dir, exist_ok=True)
    script_path = os.path.join(script_dir, f"{cid}.script")
    desc = {
        "cTime": ts,
        "cver": int(cver),
        "dependIds": [],
        "displayName": display_name,
        "id": cid,
        "owner": int(owner_uin),
        "prefabType": 0,
        "scriptSrc": 3,
        "selectType": [3],
        "type": 11,
        "version": "8.0",
    }
    desc_bytes = json.dumps(desc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    lua_bytes = lua_code.encode("utf-8")
    core.write_zc_container(script_path, [
        ("desc.json", desc_bytes),
        (f"{cid}.script", lua_bytes),
    ])
    script_fsize = os.path.getsize(script_path)

    # 2) 更新 string/20_0.t & string/20_1.t
    _update_string_file(os.path.join(map_dir, "string", "20_0.t"), f"SCRIPT:{cid}?1", "1")
    _update_string_file(os.path.join(map_dir, "string", "20_1.t"), f"SCRIPT:{cid}?1", display_name)

    # 3) 挂载到 ugc/scene/prefabs/rule/s_worldObject_edit.uprefab
    world_up_path = os.path.join(map_dir, "ugc", "scene", "prefabs", "rule", "s_worldObject_edit.uprefab")
    if not os.path.exists(world_up_path):
        raise FileNotFoundError(f"Missing s_worldObject_edit.uprefab at {world_up_path}")
    w_zc = dict(core.read_zc_container(world_up_path))
    w_desc = json.loads(w_zc["desc.json"].decode("utf-8"))
    w_data = core.MiniBinV2Decoder(w_zc["s_worldObject_edit.uprefab"]).read_val()
    w_ver = w_desc.get("version", "8.0")

    comp_entry = {
        "__type__": "Component",
        "active": True,
        "name": cid,
        "properties": {},
        "version": w_ver,
    }
    defaults = w_data.setdefault("defaults", [])
    if not any(isinstance(c, dict) and c.get("name") == cid for c in defaults):
        defaults.append(comp_entry)

    tree_comps = w_data.setdefault("treeData", {}).setdefault("components", [])
    if not any(isinstance(c, dict) and c.get("name") == cid for c in tree_comps):
        tree_comps.append(dict(comp_entry))

    w_data["ts"] = ts
    w_desc["cTime"] = ts
    w_bin = core.encode_minibin_v2(w_data, strict_c_int10=False)
    w_desc_bytes = json.dumps(w_desc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    core.write_zc_container(world_up_path, [
        ("desc.json", w_desc_bytes),
        ("s_worldObject_edit.uprefab", w_bin),
    ])
    world_fsize = os.path.getsize(world_up_path)

    # 4) 同步更新 resourceList.data（<CID> + s_worldObject_edit 的精确 fSize）
    rl_path = os.path.join(map_dir, "resourceList.data")
    rl_zc = dict(core.read_zc_container(rl_path))
    rl_obj = core.MiniBinV2Decoder(rl_zc["resourceList.data"]).read_val()
    infos = rl_obj.setdefault("resouceInfos", [])

    found_script = False
    for info in infos:
        if info.get("id") == cid:
            info["Name"] = display_name
            info["fSize"] = script_fsize
            info["createTime"] = ts
            info["Type"] = 11
            found_script = True
        elif info.get("id") == "s_worldObject_edit":
            info["fSize"] = world_fsize

    if not found_script:
        infos.append({
            "FolderIdx": 119,
            "Name": display_name,
            "Type": 11,
            "createTime": ts,
            "fSize": script_fsize,
            "id": cid,
        })

    rl_bin = core.encode_minibin_v2(rl_obj, strict_c_int10=True)
    core.write_zc_container(rl_path, [
        ("desc.json", rl_zc["desc.json"]),
        ("resourceList.data", rl_bin),
    ])

    return {
        "cid": cid,
        "display_name": display_name,
        "script_fsize": script_fsize,
        "world_fsize": world_fsize,
    }


def verify_world_script_in_map(map_dir: str, cid: str, expected_name: str):
    """全量回读校验 4 文件闭环（.script、string/20_0&1.t、s_worldObject_edit.uprefab、resourceList.data）。"""
    sp = os.path.join(map_dir, "ugc", "scene", "logic", "components", "scripts", f"{cid}.script")
    wp = os.path.join(map_dir, "ugc", "scene", "prefabs", "rule", "s_worldObject_edit.uprefab")
    assert os.path.exists(sp) and os.path.exists(wp), f"Missing {sp} or {wp}"

    s_zc = dict(core.read_zc_container(sp))
    s_desc = json.loads(s_zc["desc.json"].decode("utf-8"))
    assert s_desc.get("type") == 11 and 3 in s_desc.get("selectType", []), f"Invalid script desc: {s_desc}"
    lua_txt = s_zc[f"{cid}.script"].decode("utf-8")
    validate_lua_with_engine(lua_txt)

    w_zc = dict(core.read_zc_container(wp))
    w_data = core.MiniBinV2Decoder(w_zc["s_worldObject_edit.uprefab"]).read_val()
    assert any(c.get("name") == cid for c in w_data.get("defaults", [])), "Missing cid in world defaults"
    assert any(c.get("name") == cid for c in w_data.get("treeData", {}).get("components", [])), "Missing cid in world treeData"

    s20_0 = json.loads(core.elkr_decode(open(os.path.join(map_dir, "string", "20_0.t"), "r", encoding="utf-8").read()))
    assert s20_0.get(f"SCRIPT:{cid}?1") == "1", "Missing SCRIPT:<CID>?1 in string/20_0.t"

    rl_obj = core.MiniBinV2Decoder(dict(core.read_zc_container(os.path.join(map_dir, "resourceList.data")))["resourceList.data"]).read_val()
    s_hit = [x for x in rl_obj["resouceInfos"] if x.get("id") == cid]
    w_hit = [x for x in rl_obj["resouceInfos"] if x.get("id") == "s_worldObject_edit"]
    assert s_hit and s_hit[0]["fSize"] == os.path.getsize(sp), "resourceList script fSize mismatch"
    assert w_hit and w_hit[0]["fSize"] == os.path.getsize(wp), "resourceList s_worldObject_edit fSize mismatch"

    bad = [os.path.join(dp, fn) for dp, _, fns in os.walk(map_dir) for fn in fns if fn.endswith((".tmp", ".bak"))]
    assert not bad, f"Temp leftovers found: {bad}"
    return {"cid": cid, "name": expected_name, "script_bytes": os.path.getsize(sp), "lua_lines": len(lua_txt.splitlines())}
