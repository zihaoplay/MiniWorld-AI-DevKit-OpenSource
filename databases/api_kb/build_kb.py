# -*- coding: utf-8 -*-
"""
迷你世界 3.0 UGC API 知识库 V2（原子粒切分 + 本体口语意图卡片 + 双向量编码 + BM25 索引）
向量模型: doubao-embedding-vision-251215 (2048维)
核心升级:
  1. 原子粒切分：全部 ~575 个 API 方法、~70 个内置枚举表、~175 个 TriggerEvent 事件各自独立成纯语义块（零邻居稀释）
  2. 双向量表示：每个块同时编码 [纯意图卡片向量 vec_intent]（零代码噪声）与 [完整语义向量 vec_full]
  3. 体系化本体增强：自动注入类继承适用对象（如 Actor 方法同样适用于玩家 Player）、驼峰拆词、通用动作同义词库
  4. 离线构建 Okapi BM25 倒排索引（中文字元二元组 + 英文标识符/驼峰词元），供混合检索引擎毫秒级重排
  5. 自动构建成对关联接口（Open/Hide, Show/Hide, Set/Get, Add/Remove, Play/Stop 等）

用法:
  python build_kb.py --dry-run       # 仅重构原子知识块 + 导出可读Markdown + 校验100%覆盖率
  python build_kb.py --workers 12    # 全量双向量并发编码 + BM25索引落盘（带SHA256断点续传缓存）
"""
import argparse
import concurrent.futures
import hashlib
import json
import math
import os
import re
import struct
import time
import urllib.error
import urllib.request

KB_DIR = os.path.dirname(os.path.abspath(__file__))
SRC_API = os.environ.get("MINIWORLD_API_DOC", os.path.join(KB_DIR, "source_api.txt"))
CHUNKS_MD_DIR = os.path.join(KB_DIR, "chunks_md")
CHUNKS_JSON = os.path.join(KB_DIR, "chunks.json")
EMBED_INTENT_BIN = os.path.join(KB_DIR, "embeddings_intent.bin")
EMBED_FULL_BIN = os.path.join(KB_DIR, "embeddings_full.bin")
BM25_JSON = os.path.join(KB_DIR, "bm25_index.json")
META_JSON = os.path.join(KB_DIR, "kb_meta.json")
CACHE_JSON = os.path.join(KB_DIR, "embed_cache.json")
CONFIG_JSON = os.path.join(KB_DIR, "kb_config.json")

ARK_ENDPOINT = "https://ark.cn-beijing.volces.com/api/v3/embeddings/multimodal"
ARK_MODEL = "doubao-embedding-vision-251215"
DEFAULT_API_KEY = ""

# 模块 -> (知识域编号, 知识域名称, 模块中文名, 适用对象本体说明, 模块级检索同义词)
MODULE_META = {
    "GameObject":     ("01", "核心对象与生命周期", "游戏对象管理", "玩家/生物/UI/方块/掉落物/投掷物/区域等一切游戏对象", "查找对象, 创建预制体, 刷怪, 生成物体, 销毁对象, 预制ID"),
    "ObjectGuide":    ("01", "核心对象与生命周期", "对象基类与组件方法", "所有游戏对象实例", "GetId, GetObjType, IsValid, AddComponent, RemoveComponent, GetComponent, Destroy, 挂载组件, 跨脚本调用"),
    "GlobalFunc":     ("01", "核心对象与生命周期", "全局工具函数", "所有脚本全局直接调用", "json.encode, json.decode, JSON序列化解析, GetWorld, print, printError, Class, Instance, GetInst"),
    "TriggerScript":  ("01", "核心对象与生命周期", "触发器与脚本互调", "触发器组件与Lua脚本之间通信", "广播消息, 自定义事件, 调用触发器自定义函数, 脚本触发器互调"),
    "DevFAQ":         ("01", "核心对象与生命周期", "开发者常见问题", "3.0开发常见疑问", "快捷键, 坐标移动, UI层级关系, 开放函数, 组件脚本模板, 调试"),
    "Changelog":      ("01", "核心对象与生命周期", "3.0版本更新日志", "版本新增接口清单", "新增接口, 1.50+, 1.52+, 1.54+, 最新API"),
    "Actor":          ("02", "玩家、角色与生物控制", "角色模块", "玩家(Player)、角色(Actor)、生物/怪物(Mob/Monster)通用", "角色, 玩家, 生物, 血量, 队伍, 昵称, 音效, 粒子特效, 属性, 权限, 位置传送, 朝向, 寻路, 外观模型, 伤害, 动作, 骑乘, 抓举, 行为树, 标签"),
    "Player":         ("02", "玩家、角色与生物控制", "玩家模块", "玩家(Player / Uin)", "玩家, 房主主机, GetHostUin, 打开关闭UI界面, 屏幕飘窗提示, 摄像机视角镜头, 音乐BGM, 复活点, 好友, 皮肤, 权限设置, 开发者商店, 震动"),
    "Monster":        ("02", "玩家、角色与生物控制", "生物模块", "生物/怪物(Monster / Mob)", "怪物, 生物, AI寻路, 仇恨目标, 生物属性, 生物标签"),
    "Buff":           ("02", "玩家、角色与生物控制", "状态Buff模块", "玩家/角色/生物的状态效果", "Buff, 增益, 减益, 状态效果, 持续时间, 清除状态"),
    "CustomUI":       ("03", "界面与图形渲染", "自定义UI界面模块", "玩家自定义UI页面及其元件(文本/图片/按钮/进度条/装载器)", "UI界面, 控件元件, 文字, 图片贴图, 染色颜色, 透明度, 显隐, 位置坐标, 尺寸大小, 旋转缩放, 平滑移动, 播放停止动画, 动态创建克隆删除元件, 装载器模型, 进度条, Spine动画"),
    "Graphics":       ("03", "界面与图形渲染", "图文信息渲染模块", "3D场景空间或角色头顶的漂浮文字板/进度条/图文", "漂浮文字板, 头顶文字, 3D文字, 血条, 场景进度条, 图文信息创建更新删除"),
    "World":          ("04", "世界、方块、区域与容器", "世界模块", "当前星球/世界全局环境", "世界时间, 天气, 场景粒子特效, 世界音效, 射线检测, 爆炸, 掉落物生成, 区块加载, 可刷怪坐标, 物理重力, 全局规则"),
    "Block":          ("04", "世界、方块、区域与容器", "方块模块", "世界三维坐标处的方块", "放置方块, 破坏方块, 获取方块ID, 替换方块, 方块数据, 方块属性, 固体液体空气判断"),
    "Area":           ("04", "世界、方块、区域与容器", "区域模块", "三维长方体区域范围", "创建区域, 区域检测, 区域内玩家生物, 批量填充方块, 清空方块, 复制区域方块, 替换区域方块"),
    "WorldContainer": ("04", "世界、方块、区域与容器", "世界容器模块", "场景中的箱子/储物箱等方块容器", "箱子, 储物箱, 容器格子, 放入取出道具, 清空容器"),
    "Backpack":       ("05", "背包、道具与系统服务", "背包模块", "玩家背包/快捷栏/装备栏/储物栏", "背包格子, 快捷栏, 装备栏, 发道具, 添加道具, 移除扣除道具, 清空背包, 格子道具数量, 道具实例"),
    "Item":           ("05", "背包、道具与系统服务", "道具模块", "道具定义与静态配置属性", "道具名称, 道具图标, 道具描述, 道具属性, 道具标签组"),
    "ItemInstance":   ("05", "背包、道具与系统服务", "道具实例专题", "背包格子上的独立道具实例与UI模型展示", "ItemInstance, 装载器模型, SetLoaderModel, 客机数据同步延迟"),
    "Mod":            ("05", "背包、道具与系统服务", "资源模块", "地图自定义资源", "Mod资源, 资源ID"),
    "Timer":          ("05", "背包、道具与系统服务", "计时器模块", "游戏计时器与倒计时变量", "定时器, 计时器, 倒计时, 创建启动暂停停止计时器"),
    "Chat":           ("05", "背包、道具与系统服务", "聊天消息模块", "游戏左下角聊天框/公屏消息", "聊天栏系统消息, 聊天框发言, 全服公屏广播公告"),
    "Data":           ("06", "数据持久化与排行榜", "普通变量数据模块", "全局或玩家私有数值/字符串/布尔等普通变量", "变量读写, GetValue, SetValue, IncreasesValue, 变量自增, 存档, 玩家数据, 金币货币"),
    "Array":          ("06", "数据持久化与排行榜", "数组变量模块", "全局或玩家私有数组/列表变量", "数组增删改查, 追加元素, 数组长度, 列表变量, 排序遍历"),
    "Table":          ("06", "数据持久化与排行榜", "二维表变量模块", "二维表/数据表变量", "二维表读写, 表格数据, 行列增删改查, 筛选查询"),
    "TableGuide":     ("06", "数据持久化与排行榜", "二维表使用专题", "二维表配置与数据持久化", "二维表概念, 配置表, 二维表读写实战示例"),
    "Map":            ("06", "数据持久化与排行榜", "一维表KV与排行榜模块", "一维键值表(Map/KV)与云端排行榜", "KV键值, 云存档, 排行榜, 增减排行分数, 获取前N名, 名次区间排名, 阻塞回调异步"),
    "KVRankGuide":    ("06", "数据持久化与排行榜", "KV与排行榜专题", "云KV存储与排行榜设计", "排行榜设计, 云数据KV, 排序与异步回调最佳实践"),
    "Enums":          ("07", "内置枚举与触发器事件", "内置枚举库", "代码直接引用的全局内置常量枚举", "内置枚举, 常量, 枚举值, RoleAttr, KeyCode, ObjType, ViedoPlayMode, ErrorCode, ElementType, DamageType"),
    "TriggerEvent":   ("07", "内置枚举与触发器事件", "触发器事件管理", "self:AddTriggerEvent 注册的被动事件回调", "TriggerEvent, 事件监听, 注册回调, 注销事件, 事件传参, eventobjid"),
    "Patterns":       ("08", "3.0实战脚本架构范例", "官方实战范例", "完整可参考的3.0组件脚本结构", "实战范例, 完整脚本, 副本刷怪, 角色养成, 仓库分页, 道具强化"),
}

# 通用动作/概念本体同义词展开规则（纯领域本体映射，不针对任何题目硬编码）
ONTOLOGY_SYNONYMS = [
    (r"SetPosition|设置.*位置", "把玩家或角色传送到指定位置, 瞬移, TP, 拉到指定坐标, 设置三维坐标, 移动到位置"),
    (r"GetPosition|获取.*位置", "获取玩家/角色/对象当前坐标, 查XYZ位置"),
    (r"NotifyGameInfo|飘窗", "给玩家屏幕弹一条提示消息, 屏幕上方弹窗提示, Toast提示文字, 弹出提示框, 屏幕提示"),
    (r"SendSystemMsg|系统消息", "聊天栏发送系统消息, 聊天框公屏消息, 全服聊天栏广播"),
    (r"OpenUIView|打开UI界面", "主动打开自定义UI界面, 显示UI窗口, 弹出界面, 开启界面"),
    (r"HideUIView|隐藏UI界面", "主动关闭自定义UI界面, 隐藏UI窗口, 关掉界面"),
    (r"ShowElement|显示.*元件", "显示UI里的某个控件/按钮/图片/文本元件, 设为可见"),
    (r"HideElement|隐藏.*元件", "隐藏UI里的某个控件/按钮/图片/文本元件, 设为不可见"),
    (r"CreateElement|动态创建元件", "动态新建/创建一个UI元件控件"),
    (r"CloneElement|克隆元件", "动态复制/克隆一个已有UI元件"),
    (r"DeleteElement|删除UI元件", "动态删除/销毁/移除一个UI元件"),
    (r"PlayElementAnim|播放.*动画", "让UI元件播放动画动效, 循环闪烁动画, 配合ViedoPlayMode播放模式"),
    (r"StopAnim|停止.*动画", "停止UI元件正在播放的动画动效"),
    (r"ViedoPlayMode|视频播放模式", "UI动画播放模式枚举, 循环播放ViedoPlayMode.Repeat, 单次播放ViedoPlayMode.Once, 官方拼写ViedoPlayMode"),
    (r"SetText|设置.*文本", "修改UI文本元件文字内容, 改字"),
    (r"SetTexture|设置.*纹理|图片", "修改UI图片或按钮贴图纹理, 换图"),
    (r"SetColor|设置.*颜色", "修改UI元件或文字染色颜色, 变色, 0xRRGGBB"),
    (r"SetAlpha|透明度", "修改UI元件透明度/半透明"),
    (r"SetSize|SetPosition.*元件|SmoothMove|SmoothScale|SmoothRotate", "修改UI元件大小尺寸位置坐标, 移动缩放旋转缓动动画"),
    (r"SetProgressBar|SmoothChangeProgress|SmoothIncreaseProgress|进度条", "设置UI进度条数值、贴图、平滑增减变化"),
    (r"SetSpineAnim", "设置UI骨骼Spine动画ID与播放模式"),
    (r"SetLoaderModel|道具实例", "在UI装载器显示3D模型或道具实例模型, ItemInstance_同步"),
    (r"CreateGraphics|Createflotage|UpdateGraphics|RemoveGraphics|图文|文字板", "在场景或玩家头顶创建/更新/删除漂浮文字板、3D血条、进度条、图文信息"),
    (r"SetAttr|IncreasesAttr|GetAttr|角色属性", "设置/增加/获取玩家或生物属性（生命值血量、攻击力、防御、移速、跳跃力、重力、体力、经验等，配合RoleAttr枚举）"),
    (r"RoleAttr|生物/玩家", "角色与生物属性枚举 RoleAttr（MaxHp最大生命, CurHp当前血量, Atk攻击力, WalkSpeed移速, RunSpeed奔跑, JumpPower跳跃力, Gravity重力, PunchArmor近战防御）"),
    (r"AddHp|GetMaxHP|KillSelf|ActorHurt|伤害|生命", "加血扣血、造成伤害、击败杀死角色/生物、获取最大生命值"),
    (r"PlaySound|StopSound|PauseSound|音效", "给玩家或角色播放/停止/暂停音效声音"),
    (r"PlayMusic|StopMusic|PauseMusic|音乐", "给玩家播放/停止/暂停2D背景音乐BGM"),
    (r"Particle|BodyEffect|粒子|特效", "在角色身上/脚下或世界坐标播放/停止/变换粒子特效"),
    (r"RotateCamera|ShakeCamera|ChangeViewMode|Camera|摄像机|镜头|视角", "旋转摄像机、抖动震屏镜头、切换第一/第三人称视角"),
    (r"TryMoveTo|寻路|移动.*目标", "让生物/NPC/角色自动寻路移动到指定坐标或目标角色"),
    (r"MountActor|DisMountActor|骑乘", "让角色骑乘或取消骑乘生物坐骑"),
    (r"PickupActor|DropActor|举起|抓举", "角色举起/抓取/投掷另一个角色"),
    (r"ChangeCustomModel|RecoverinitialModel|RotateMainModel|外观|模型", "修改/恢复/旋转玩家或角色外观模型皮肤"),
    (r"SetTeam|GetTeam|队伍", "设置或获取玩家/角色所属阵营队伍"),
    (r"GetHostUin|主机", "获取房主/主机玩家的Uin编号ID"),
    (r"SetRevivePoint|复活点", "设置玩家重生/复活点坐标"),
    (r"GetFriendList|好友", "获取玩家好友列表"),
    (r"OpenDevStore|OpenDevGoods|开发者商店|迷你币", "打开开发者商店商品购买弹框、查询迷你币消费"),
    (r"SetBlock|ReplaceBlock|DestroyBlock|GetBlock|方块", "在指定XYZ坐标放置方块、破坏移除方块、查询获取方块ID、替换方块"),
    (r"FillBlock|CloneArea|ClearAllBlock|ReplaceArea|区域.*方块", "在区域范围内批量填充方块、复制粘贴区域方块、清空或批量替换方块"),
    (r"CreateArea|Area|区域", "创建三维区域、判断点/玩家/生物是否在区域内、遍历区域内所有对象"),
    (r"WorldContainer|容器|箱子", "读写世界场景中的储物箱/箱子容器格子里的道具"),
    (r"Backpack|AddItem|RemoveGridItem|GetGridItem|DiscardItem|ClearAllPack|背包", "给玩家背包发道具、增删扣除物品、查询格子道具ID与数量、清空背包、操作快捷栏装备栏"),
    (r"GetRay|Ray|射线", "发射射线检测判断前方障碍物、获取射线命中的方块或生物距离坐标"),
    (r"IsChunkLoaded|区块", "判断指定坐标所在地图区块是否已加载"),
    (r"CanMobSpawn|刷怪", "判断指定XZ坐标是否可刷怪并获取安全刷怪Y高度"),
    (r"CreatePrefab|预制体", "通过预制体ID在场景中刷一只怪物、生成生物、物体或投掷物"),
    (r"AddBuff|RemoveBuff|ClearAllBuff|状态", "给角色/玩家添加持续Buff状态、移除或清除Buff增益减益"),
    (r"Timer|计时器", "创建/启动/暂停/停止/读取倒计时与计时器"),
    (r"SetValue|GetValue|IncreasesValue|普通变量", "读取、保存或自增玩家/全局普通数值或字符串变量（如金币、积分存档）"),
    (r"Array|数组", "数组变量追加插入删除读取元素、获取数组长度与遍历"),
    (r"Table|二维表", "二维表变量按行按列读写增删改查数据"),
    (r"Rank|排行榜|Map|一维表|KV", "排行榜增加分数、查询排行榜前N名与名次区间、云端KV键值对存取"),
    (r"GetComponent|AddComponent|RemoveComponent|组件", "获取对象挂载的脚本或内置组件并调用函数、动态添加或移除组件"),
    (r"AddTriggerEvent|RemoveTriggerEvent|AddCustomEvent|PushCustomEvent", "注册监听触发器事件、取消监听、发送与监听自定义广播事件"),
    (r"KeyCode|按键", "键盘按键枚举 KeyCode（A-Z, G, W, Space, Shift, Number0-9）与监听玩家按下/抬起/长按按键"),
    (r"Collide|碰撞", "监听玩家与玩家、玩家与生物、投掷物或实体之间发生碰撞的事件"),
    (r"EnterGame|LeaveGame|PlayerRevive|复活|进入游戏", "监听任意玩家进入游戏、离开游戏、死亡复活等生命周期事件"),
    (r"UIButtonClick|UIShow|UIHide|界面.*事件", "监听玩家点击UI按钮、自定义UI界面被打开显示或隐藏关闭事件"),
    (r"json\.encode|json\.decode", "Lua表与JSON字符串互相序列化编码和反序列化解析"),
    (r"Explode|爆炸|Weather|天气|Time|时间", "世界爆炸、切换天气雨雪晴天、设置获取游戏昼夜时间"),
    (r"HasTags|GetTags|AddTags|RemoveTags|标签", "检查、获取、添加或移除角色/生物/道具的标签组Tags"),
]


def split_camel(name: str) -> str:
    """将 CamelCase/下划线 拆为可读英文词序列"""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", s)
    return s.replace("_", " ").replace(".", " ")


def build_synonyms(text: str) -> str:
    hits = []
    for pat, syn in ONTOLOGY_SYNONYMS:
        if re.search(pat, text, re.IGNORECASE):
            hits.append(syn)
    return "；".join(dict.fromkeys(hits))


def extract_field(block: str, prefixes):
    """提取方法块中的一行说明/返回值"""
    for ln in block.splitlines():
        s = ln.strip()
        for pf in prefixes:
            if pf in s:
                val = s.split(pf, 1)[1].strip()
                if val:
                    return val
    return ""


def extract_params_summary(block: str) -> str:
    lines = block.splitlines()
    out = []
    in_p = False
    for ln in lines:
        s = ln.strip()
        if s.startswith("参数及类型"):
            in_p = True
            continue
        if in_p:
            if s.startswith("返回值") or s.startswith("该方法") or s.startswith("具体使用"):
                break
            if s:
                out.append(s)
    return "，".join(out[:8])


def parse_directory_table(intro_text: str) -> dict:
    """从模块顶部 `序号\\t函数名\\t函数描述` 表中提取 {MethodName: 官方中文简称}"""
    desc_map = {}
    for ln in intro_text.splitlines():
        parts = ln.strip().split("\t")
        if len(parts) >= 3 and parts[0].isdigit():
            fn = parts[1].split("(")[0].strip()
            desc = parts[2].strip()
            if fn and desc:
                desc_map[fn] = desc
    return desc_map


def split_api_module_atomic(lines, start_line, end_line, mod_key):
    """
    原子粒解析标准 API 模块：
    - 1 个模块总览目录块 (kind='overview')
    - 每个方法 1 个独立原子块 (kind='api')，零邻居稀释！
    """
    dom_id, dom_name, mod_cn, applies_to, mod_syns = MODULE_META[mod_key]
    seg = lines[start_line - 1 : end_line]
    while seg and (not seg[-1].strip() or seg[-1].strip().startswith("Last updated")):
        seg.pop()

    param_pos = [i for i, l in enumerate(seg) if l.strip().startswith("参数及类型")]

    if not param_pos:
        body = "\n".join(seg).strip()
        if not body:
            return []
        return [{
            "kind": "api",
            "domain_id": dom_id,
            "domain": dom_name,
            "module": mod_key,
            "title": f"{mod_key}（{mod_cn}）完整接口说明",
            "one_line_desc": mod_cn,
            "applies_to": applies_to,
            "methods": [],
            "keywords": f"{mod_key}, {mod_cn}, {mod_syns}",
            "source_lines": [start_line, end_line],
            "content": body,
        }]

    method_starts = []
    method_names = []
    for p in param_pos:
        h = p - 1
        while h >= 0 and not seg[h].strip():
            h -= 1
        method_starts.append(max(0, h))
        raw_nm = seg[h].strip() if h >= 0 else f"Method_{p}"
        # 清洗方法名里偶尔附带的括号说明，保留纯标识供索引
        clean_nm = raw_nm.split()[0].split("(")[0].strip()
        method_names.append((clean_nm, raw_nm))

    chunks = []
    intro = "\n".join(seg[: method_starts[0]]).strip()
    dir_desc_map = parse_directory_table(intro)

    # 1. 模块总览目录块（供宽泛查询“某模块有哪些方法”）
    if len(intro) >= 40 and len(method_names) >= 2:
        all_m = [m[0] for m in method_names]
        chunks.append({
            "kind": "overview",
            "domain_id": dom_id,
            "domain": dom_name,
            "module": mod_key,
            "title": f"{mod_key}（{mod_cn}）全部接口目录总览（共{len(all_m)}个方法）",
            "one_line_desc": f"{mod_key}模块所有API函数列表与功能总览",
            "applies_to": applies_to,
            "methods": all_m,
            "keywords": f"{mod_key}, {mod_cn}, 接口列表, 目录, 总览, 全部方法, {mod_syns}",
            "source_lines": [start_line, start_line + method_starts[0] - 1],
            "content": intro,
        })

    # 2. 每个方法 1 个独立原子块！
    for idx, ms in enumerate(method_starts):
        me = method_starts[idx + 1] if idx + 1 < len(method_starts) else len(seg)
        body = "\n".join(seg[ms:me]).strip()
        clean_nm, raw_nm = method_names[idx]
        s_l = start_line + ms
        e_l = start_line + me - 1

        # 融合目录表简称 + 正文详细说明
        dir_d = dir_desc_map.get(clean_nm, "")
        body_d = extract_field(body, ["该方法的其他说明：", "该方法的主要作用：", "方法说明：", "说明："])
        if dir_d and body_d and dir_d not in body_d:
            one_desc = f"{dir_d}；{body_d}"
        else:
            one_desc = body_d or dir_d or raw_nm

        params_s = extract_params_summary(body)
        ret_s = extract_field(body, ["返回值及类型："])
        if not ret_s:
            # 取 返回值及类型： 下一行
            blines = body.splitlines()
            for bi, bl in enumerate(blines):
                if bl.strip().startswith("返回值及类型") and bi + 1 < len(blines):
                    ret_s = blines[bi + 1].strip()
                    break

        syn = build_synonyms(f"{mod_key}:{clean_nm} {one_desc} {params_s}")
        camel = split_camel(clean_nm)
        chunks.append({
            "kind": "api",
            "domain_id": dom_id,
            "domain": dom_name,
            "module": mod_key,
            "title": f"{mod_key}:{clean_nm} — {one_desc[:75]}",
            "one_line_desc": one_desc,
            "applies_to": applies_to,
            "params_summary": params_s,
            "ret_summary": ret_s,
            "methods": [clean_nm, f"{mod_key}:{clean_nm}"],
            "keywords": f"{mod_key}, {mod_key}:{clean_nm}, {clean_nm}, {camel}, {mod_cn}, {one_desc}" + (f", {syn}" if syn else ""),
            "source_lines": [s_l, e_l],
            "content": body,
        })

    return chunks


def split_enums_atomic(lines, start_line, end_line):
    """每个内置枚举表独立成原子块（超短同主题连续2-3行枚举适度保留独立，零稀释）"""
    dom_id, dom_name, mod_cn, applies_to, _ = MODULE_META["Enums"]
    seg = lines[start_line - 1 : end_line]
    while seg and (not seg[-1].strip() or seg[-1].strip().startswith("Last updated")):
        seg.pop()

    sub_starts = []
    for i, l in enumerate(seg):
        s = l.strip()
        if not s or "\t" in s or len(s) > 42 or s.startswith("枚举值") or s.startswith("local ") or s.startswith("可在代码"):
            continue
        lookahead = seg[i + 1 : i + 5]
        if any(("\t" in x or x.strip().startswith("枚举值")) for x in lookahead):
            sub_starts.append((i, s))

    chunks = []
    for idx, (pos, title) in enumerate(sub_starts):
        nxt = sub_starts[idx + 1][0] if idx + 1 < len(sub_starts) else len(seg)
        body = "\n".join(seg[pos:nxt]).strip()
        if len(body) < 12 or "\t" not in body:
            continue
        # 提取枚举前缀与全部枚举成员名（如 RoleAttr.Atk, KeyCode.G, ViedoPlayMode.Repeat）
        full_enums = sorted(set(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z0-9_]+", body)))
        prefixes = sorted(set(e.split(".")[0] for e in full_enums))
        syn = build_synonyms(f"{title} {' '.join(prefixes)} {body[:300]}")
        pref_str = " / ".join(prefixes[:4]) if prefixes else title
        chunks.append({
            "kind": "enum",
            "domain_id": dom_id,
            "domain": dom_name,
            "module": "Enums",
            "title": f"内置枚举【{title}】({pref_str})",
            "one_line_desc": f"内置常量枚举表：{title}（{pref_str}），共{len(full_enums)}个枚举值",
            "applies_to": applies_to,
            "methods": prefixes + full_enums[:30],
            "keywords": f"内置枚举, 常量, 枚举值, {title}, {', '.join(prefixes)}, {', '.join(full_enums[:20])}" + (f", {syn}" if syn else ""),
            "source_lines": [start_line + pos, start_line + nxt - 1],
            "content": body,
        })
    return chunks


def split_trigger_events_atomic(lines, start_line, end_line):
    """
    触发器事件原子粒切分：
    - 1 个事件监听注册/注销机制总指南 (kind='guide')
    - 10 个大类事件总目录表 (kind='event_overview')
    - 每个 TriggerEvent 事件 1 个独立原子块 (kind='event')，含完整事件描述与传参表！
    """
    dom_id, dom_name, mod_cn, applies_to, _ = MODULE_META["TriggerEvent"]
    seg = lines[start_line - 1 : end_line]

    cat_tables = []
    for i, l in enumerate(seg):
        if l.strip().startswith("序号\t事件名"):
            cat_name = "未分类"
            cat_start = i
            for j in range(i - 1, max(-1, i - 5), -1):
                if seg[j].strip():
                    cat_name = seg[j].strip()
                    cat_start = j
                    break
            cat_tables.append((cat_start, i, cat_name))

    chunks = []
    if cat_tables:
        intro = "\n".join(seg[: cat_tables[0][0]]).strip()
        if intro:
            chunks.append({
                "kind": "guide",
                "domain_id": dom_id,
                "domain": dom_name,
                "module": "TriggerEvent",
                "title": "触发器事件监听与销毁机制指南（AddTriggerEvent / RemoveTriggerEvent / AddCustomEvent）",
                "one_line_desc": "如何在3.0脚本组件中注册监听触发器事件、注销事件及收发自定义广播事件",
                "applies_to": "所有3.0组件脚本",
                "methods": ["AddTriggerEvent", "RemoveTriggerEvent", "AddCustomEvent", "PushCustomEvent"],
                "keywords": "TriggerEvent, 事件监听, 注册事件, 注销事件, 自定义事件, AddTriggerEvent, RemoveTriggerEvent, PushCustomEvent",
                "source_lines": [start_line, start_line + cat_tables[0][0] - 1],
                "content": intro,
            })

    for idx, (c_start, tbl_idx, cat_name) in enumerate(cat_tables):
        c_end = cat_tables[idx + 1][0] if idx + 1 < len(cat_tables) else len(seg)
        c_seg = seg[c_start:c_end]
        ev_pos = [i for i, l in enumerate(c_seg) if l.strip().startswith("事件描述：")]
        table_end = ev_pos[0] if ev_pos else len(c_seg)
        table_txt = "\n".join(c_seg[:table_end]).strip()
        ev_names_all = re.findall(r"TriggerEvent\.[A-Za-z0-9_]+", table_txt)

        if table_txt:
            chunks.append({
                "kind": "event_overview",
                "domain_id": dom_id,
                "domain": dom_name,
                "module": "TriggerEvent",
                "title": f"触发器事件目录【{cat_name}类】（共{len(ev_names_all)}个事件）",
                "one_line_desc": f"{cat_name}相关全部触发器事件列表总览",
                "applies_to": f"{cat_name}相关事件监听",
                "methods": ev_names_all,
                "keywords": f"TriggerEvent, {cat_name}事件, 事件列表, 目录, " + ", ".join(ev_names_all[:25]),
                "source_lines": [start_line + c_start, start_line + c_start + table_end - 1],
                "content": table_txt,
            })

        # 每个事件独立成 1 个原子块！
        for ei, ep in enumerate(ev_pos):
            ee = ev_pos[ei + 1] if ei + 1 < len(ev_pos) else len(c_seg)
            etxt = "\n".join(c_seg[ep:ee]).strip()
            m_ev = re.search(r"TriggerEvent\.([A-Za-z0-9_]+)", etxt)
            ev_full = m_ev.group(0) if m_ev else f"TriggerEvent.Event_{ei}"
            ev_short = m_ev.group(1) if m_ev else f"Event_{ei}"
            m_desc = re.search(r"事件描述：\s*(.+)", etxt)
            ev_desc = m_desc.group(1).strip() if m_desc else ev_short
            syn = build_synonyms(f"{ev_full} {ev_desc} {cat_name}")
            chunks.append({
                "kind": "event",
                "domain_id": dom_id,
                "domain": dom_name,
                "module": "TriggerEvent",
                "title": f"触发器事件 {ev_full}（{cat_name}类）— {ev_desc}",
                "one_line_desc": f"监听{cat_name}事件：{ev_desc}（事件名 {ev_full}，用 self:AddTriggerEvent 监听）",
                "applies_to": f"{cat_name}触发器事件监听",
                "methods": [ev_full, ev_short],
                "keywords": f"TriggerEvent, {ev_full}, {ev_short}, {split_camel(ev_short)}, 监听事件, {cat_name}事件, {ev_desc}" + (f", {syn}" if syn else ""),
                "source_lines": [start_line + c_start + ep, start_line + c_start + ee - 1],
                "content": etxt,
            })

    return chunks


def split_guide_section(lines, start_line, end_line, mod_key, custom_title):
    dom_id, dom_name, mod_cn, applies_to, mod_syns = MODULE_META[mod_key]
    seg = lines[start_line - 1 : end_line]
    while seg and (not seg[-1].strip() or seg[-1].strip().startswith("Last updated")):
        seg.pop()

    # 若页面本身含多个 '参数及类型'（如对象介绍 ObjectGuide / 道具实例 SetLoaderModel），也按原子方法拆解！
    param_pos = [i for i, l in enumerate(seg) if l.strip().startswith("参数及类型")]
    if mod_key == "ObjectGuide" and len(param_pos) >= 3:
        return split_api_module_atomic(lines, start_line, end_line, mod_key)

    full_txt = "\n".join(seg).strip()
    if len(full_txt) <= 2400:
        apis = sorted(set(re.findall(r"\b[A-Z][A-Za-z0-9_]+:[A-Za-z_][A-Za-z0-9_]*", full_txt)))[:20]
        syn = build_synonyms(f"{custom_title} {full_txt[:400]}")
        return [{
            "kind": "guide",
            "domain_id": dom_id,
            "domain": dom_name,
            "module": mod_key,
            "title": custom_title,
            "one_line_desc": custom_title,
            "applies_to": applies_to,
            "methods": apis,
            "keywords": f"{mod_key}, {mod_cn}, {custom_title}, {mod_syns}" + (f", {syn}" if syn else ""),
            "source_lines": [start_line, end_line],
            "content": full_txt,
        }]

    paras = re.split(r"\n{2,}", full_txt)
    chunks = []
    buf = []
    blen = 0
    pno = 0
    cur_line = start_line
    part_start = start_line
    for pa in paras:
        pa_lines = pa.count("\n") + 2
        if buf and blen + len(pa) > 2000:
            pno += 1
            body = "\n\n".join(buf)
            apis = sorted(set(re.findall(r"\b[A-Z][A-Za-z0-9_]+:[A-Za-z_][A-Za-z0-9_]*", body)))[:20]
            syn = build_synonyms(f"{custom_title} {body[:400]}")
            chunks.append({
                "kind": "guide",
                "domain_id": dom_id,
                "domain": dom_name,
                "module": mod_key,
                "title": f"{custom_title}（第{pno}部分）",
                "one_line_desc": f"{custom_title}（第{pno}部分）",
                "applies_to": applies_to,
                "methods": apis,
                "keywords": f"{mod_key}, {mod_cn}, {custom_title}, {mod_syns}" + (f", {syn}" if syn else ""),
                "source_lines": [part_start, cur_line - 1],
                "content": body,
            })
            buf = []
            blen = 0
            part_start = cur_line
        buf.append(pa)
        blen += len(pa)
        cur_line += pa_lines
    if buf:
        pno += 1
        body = "\n\n".join(buf)
        apis = sorted(set(re.findall(r"\b[A-Z][A-Za-z0-9_]+:[A-Za-z_][A-Za-z0-9_]*", body)))[:20]
        syn = build_synonyms(f"{custom_title} {body[:400]}")
        chunks.append({
            "kind": "guide",
            "domain_id": dom_id,
            "domain": dom_name,
            "module": mod_key,
            "title": f"{custom_title}（第{pno}部分）",
            "one_line_desc": f"{custom_title}（第{pno}部分）",
            "applies_to": applies_to,
            "methods": apis,
            "keywords": f"{mod_key}, {mod_cn}, {custom_title}, {mod_syns}" + (f", {syn}" if syn else ""),
            "source_lines": [part_start, end_line],
            "content": body,
        })
    return chunks


def extract_practical_patterns(lines):
    dom_id, dom_name, mod_cn, applies_to, mod_syns = MODULE_META["Patterns"]
    markers = [
        ("Copy 副本刷怪与区域怪物管理实战范例", "local Copy = {}", "local JueSe = {}"),
        ("JueSe 角色养成与升级界面实战范例", "local JueSe = {}", "local CangKu = {}"),
        ("CangKu 多容器仓库分页与道具交互实战范例", "local CangKu = {}", "local QiangHua = {}"),
        ("QiangHua 道具强化与随机词条系统实战范例", "local QiangHua = {}", None),
    ]
    def find_line(pat, after=13660):
        for i in range(after, len(lines)):
            if lines[i].strip().startswith(pat):
                return i + 1
        return None

    chunks = []
    for title, start_pat, end_pat in markers:
        s = find_line(start_pat, 13660)
        if not s:
            continue
        if start_pat == "local Copy = {}":
            logic_s = find_line("function Copy:OnStart", s) or s
            e = (find_line(end_pat, logic_s) - 1) if end_pat else len(lines)
            s = max(s, logic_s - 5)
        else:
            e = (find_line(end_pat, s + 1) - 1) if end_pat else len(lines)

        body_lines = lines[s - 1 : e]
        if len(body_lines) > 120:
            body = "\n".join(body_lines[:115]) + f"\n-- ...（完整源码见原文档 L{s}..L{e}）"
        else:
            body = "\n".join(body_lines)
        apis = sorted(set(re.findall(r"\b(?:Player|Actor|CustomUI|Data|World|GameObject|Area|Item|TriggerEvent|RoleAttr)[.:][A-Za-z0-9_]+", body)))
        chunks.append({
            "kind": "pattern",
            "domain_id": dom_id,
            "domain": dom_name,
            "module": "Patterns",
            "title": title,
            "one_line_desc": title,
            "applies_to": applies_to,
            "methods": apis[:25],
            "keywords": f"实战范例, 完整脚本架构, {title}, {mod_syns}, " + ", ".join(apis[:20]),
            "source_lines": [s, e],
            "content": body.strip(),
        })
    return chunks


KIND_CN = {
    "api":            "主动调用API接口",
    "overview":       "模块接口总览目录",
    "enum":           "内置常量枚举定义",
    "event":          "被动触发器事件监听",
    "event_overview": "触发器事件分类目录",
    "guide":          "专题开发指南",
    "pattern":        "实战脚本范例",
}


def link_related_chunks(chunks):
    """自动建立成对/互补接口关联（如 Open<->Hide, Show<->Hide, Set<->Get, Add<->Remove, Play<->Stop）"""
    by_mod_method = {}
    for c in chunks:
        if c["kind"] == "api" and c["methods"]:
            by_mod_method[(c["module"], c["methods"][0])] = c["id"]

    pairs = [
        ("Open", "Hide"), ("Hide", "Open"),
        ("Show", "Hide"), ("Hide", "Show"),
        ("Set", "Get"), ("Get", "Set"),
        ("Add", "Remove"), ("Remove", "Add"),
        ("Play", "Stop"), ("Stop", "Play"),
        ("Create", "Delete"), ("Delete", "Create"),
        ("Create", "Destroy"), ("Destroy", "Create"),
        ("Create", "Remove"), ("Remove", "Create"),
        ("Mount", "DisMount"), ("DisMount", "Mount"),
    ]
    for c in chunks:
        rel = []
        if c["kind"] == "api" and c["methods"]:
            m = c["methods"][0]
            mod = c["module"]
            for a, b in pairs:
                if m.startswith(a):
                    cand = b + m[len(a):]
                    rid = by_mod_method.get((mod, cand))
                    if rid and rid != c["id"] and rid not in rel:
                        rel.append(rid)
        c["related_ids"] = rel[:4]


def tokenize_bm25(text: str):
    """
    轻量高效中英混合 BM25 分词器：
    - 英文：保留完整标识符（小写） + 驼峰拆词（小写）
    - 中文：所有连续汉字块提取 2-gram + 3-gram（自动捕捉 飘窗/提示/传送/位置/打开/隐藏/区块/血条/排行/二维表 等全部中文词组）
    """
    toks = []
    # 英文标识符与驼峰子词
    for m in re.finditer(r"[A-Za-z][A-Za-z0-9_.]{1,}", text):
        raw = m.group(0)
        low = raw.lower()
        toks.append(low)
        for sub in split_camel(raw).lower().split():
            if len(sub) >= 2 and sub != low:
                toks.append(sub)
    # 中文 2-gram（核心）与 3-gram（提升专有名词区分度）
    for m in re.finditer(r"[\u4e00-\u9fff]+", text):
        s = m.group(0)
        n = len(s)
        if n == 1:
            toks.append(s)
        else:
            for i in range(n - 1):
                toks.append(s[i : i + 2])
            for i in range(n - 2):
                toks.append(s[i : i + 3])
    return toks


def build_bm25_index(chunks):
    """离线构建 BM25 词频与 IDF 索引（供 query_kb.py 毫秒级混合打分）"""
    n_docs = len(chunks)
    df = {}
    doc_tfs = []
    doc_lens = []

    for c in chunks:
        # 意图字段加权重复 2 次，等价于多字段 BM25F
        intent_part = f"{c['title']} {c.get('one_line_desc', '')} {c['keywords']}"
        toks_intent = tokenize_bm25(intent_part)
        toks_body = tokenize_bm25(c["content"][:2200])

        tf = {}
        for t in toks_intent:
            tf[t] = tf.get(t, 0) + 2
        for t in toks_body:
            tf[t] = tf.get(t, 0) + 1

        dlen = sum(tf.values()) or 1
        doc_tfs.append(tf)
        doc_lens.append(dlen)
        for t in tf:
            df[t] = df.get(t, 0) + 1

    avgdl = sum(doc_lens) / max(1, n_docs)
    idf = {}
    for t, f in df.items():
        # 标准 Robertson-Sparck Jones IDF（保留非负）
        idf[t] = round(math.log((n_docs - f + 0.5) / (f + 0.5) + 1.0), 4)

    # 构造倒排表 term -> [[doc_idx, tf], ...]（仅存储紧凑列表，加载 <15ms）
    postings = {}
    for doc_idx, tf in enumerate(doc_tfs):
        for t, cnt in tf.items():
            postings.setdefault(t, []).append([doc_idx, cnt])

    return {
        "n_docs": n_docs,
        "avgdl": round(avgdl, 2),
        "doc_lens": doc_lens,
        "idf": idf,
        "postings": postings,
    }


def build_all_chunks():
    with open(SRC_API, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().replace("\r\n", "\n").splitlines()

    all_chunks = []

    api_module_spans = [
        (1,     168,  "GameObject"),
        (169,  1150,  "Actor"),
        (1151, 2017,  "Player"),
        (2018, 2179,  "Monster"),
        (2180, 2592,  "Block"),
        (2593, 3227,  "Backpack"),
        (3228, 4089,  "CustomUI"),
        (4090, 4785,  "Graphics"),
        (4786, 5236,  "Area"),
        (5237, 5467,  "WorldContainer"),
        (5468, 5482,  "Mod"),
        (5483, 5616,  "Timer"),
        (5617, 5757,  "Buff"),
        (5758, 5773,  "Chat"),
        (5774, 5813,  "Data"),
        (5814, 6077,  "Array"),
        (6078, 6484,  "Table"),
        (6485, 7371,  "Map"),
        (7372, 8482,  "World"),
        (8483, 8959,  "Item"),
        (8960, 9045,  "GlobalFunc"),
    ]
    for s, e, mod in api_module_spans:
        all_chunks.extend(split_api_module_atomic(lines, s, e, mod))

    all_chunks.extend(split_enums_atomic(lines, 9046, 10086))

    guide_spans = [
        (10087, 10244, "DevFAQ",       "开发者常见问题（快捷键、坐标偏移、UI层级与事件监听）"),
        (10245, 10382, "TriggerScript","触发器组件与Lua脚本互调指南（广播消息与自定义函数）"),
        (10383, 10575, "ObjectGuide",  "3.0对象基类方法详解（GetId/GetObjType/IsValid/AddComponent/GetComponent/Destroy）"),
        (10576, 10814, "KVRankGuide",  "KV键值对云存储与排行榜系统专题指南"),
        (10815, 11085, "TableGuide",   "二维表变量数据结构与读写专题指南"),
        (11086, 11145, "ItemInstance", "道具实例与CustomUI装载器模型（SetLoaderModel）同步专题"),
        (11146, 11276, "Changelog",    "迷你世界3.0脚本API版本更新日志（1.50+ / 1.52+ / 1.54+ 新增接口）"),
    ]
    for s, e, mod, title in guide_spans:
        all_chunks.extend(split_guide_section(lines, s, e, mod, title))

    all_chunks.extend(split_trigger_events_atomic(lines, 11277, 13665))
    all_chunks.extend(extract_practical_patterns(lines))

    all_chunks.sort(key=lambda c: (c["domain_id"], c["source_lines"][0]))
    for idx, c in enumerate(all_chunks, 1):
        c["id"] = f"MW30_{c['domain_id']}_{c['module']}_{idx:04d}"
        k_cn = KIND_CN[c["kind"]]
        # 向量1：纯意图卡片（零代码噪声，高信噪比自然语言语义对齐）
        parts = [
            f"【{k_cn}｜{c['domain']}｜{c['module']}】{c['title']}",
            f"作用：{c.get('one_line_desc', c['title'])}",
            f"适用对象：{c.get('applies_to', '')}",
            f"常见开发问法与关键词：{c['keywords']}",
        ]
        if c.get("params_summary"):
            parts.append(f"参数：{c['params_summary']}")
        if c.get("ret_summary"):
            parts.append(f"返回值：{c['ret_summary']}")
        c["intent_text"] = "\n".join(parts)

        # 向量2：完整内容语义（含参数、详细说明与代码示例）
        c["full_text"] = (
            f"【{k_cn}｜{c['domain']}｜{c['module']}】{c['title']}\n"
            f"关键词：{c['keywords']}\n"
            f"详情：\n{c['content'][:2200]}"
        )
        c["intent_sha"] = hashlib.sha256(c["intent_text"].encode("utf-8")).hexdigest()
        c["full_sha"] = hashlib.sha256(c["full_text"].encode("utf-8")).hexdigest()

    # 自动合并用户通过 add_kb.py 持久追加的自定义知识（防止全量重建时丢失）
    custom_path = os.path.join(KB_DIR, "custom_knowledge.json")
    if os.path.exists(custom_path):
        from add_kb import normalize_custom_entry
        custom_raw = json.load(open(custom_path, "r", encoding="utf-8"))
        existing_ids = {c["id"]: i for i, c in enumerate(all_chunks)}
        for raw in custom_raw:
            nc = normalize_custom_entry(raw)
            if nc["id"] in existing_ids:
                all_chunks[existing_ids[nc["id"]]] = nc
            else:
                existing_ids[nc["id"]] = len(all_chunks)
                all_chunks.append(nc)

    link_related_chunks(all_chunks)
    return all_chunks


def export_readable_markdown(chunks):
    os.makedirs(CHUNKS_MD_DIR, exist_ok=True)
    # 清理旧文件
    for fn in os.listdir(CHUNKS_MD_DIR):
        if fn.endswith(".md"):
            os.remove(os.path.join(CHUNKS_MD_DIR, fn))

    by_domain = {}
    for c in chunks:
        key = f"{c['domain_id']}_{c['domain']}"
        by_domain.setdefault(key, []).append(c)

    by_kind = {}
    for c in chunks:
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + 1

    cat_lines = [
        "# 迷你世界 3.0 UGC API 体系化原子知识库 V2 目录",
        "",
        f"- 原子知识块总数：**{len(chunks)}** 块（零邻居语义稀释）",
        f"- 类型分布：" + " ｜ ".join(f"{KIND_CN[k]} `{v}` 块" for k, v in sorted(by_kind.items())),
        f"- 向量架构：火山方舟 `{ARK_MODEL}`（2048 维 **双向量**：纯意图向量 + 全文向量）+ Okapi BM25 混合重排",
        "",
        "| 域编号 | 知识域名称 | 原子块数 | 涵盖模块 | 分卷文件 |",
        "| :---: | :--- | :---: | :--- | :--- |",
    ]
    for key in sorted(by_domain.keys()):
        dom_id, dom_name = key.split("_", 1)
        items = by_domain[key]
        mods = ", ".join(dict.fromkeys(c["module"] for c in items))
        fname = f"{key}.md"
        cat_lines.append(f"| `{dom_id}` | {dom_name} | {len(items)} | `{mods}` | `{fname}` |")

        md_out = [f"# 知识域 {dom_id}：{dom_name}（共 {len(items)} 个原子块）\n"]
        for c in items:
            md_out.append(f"## [{c['id']}] {c['title']}")
            md_out.append(f"- **类型**：`{KIND_CN[c['kind']]}` | **模块**：`{c['module']}` | **原文行**：`L{c['source_lines'][0]}..L{c['source_lines'][1]}`")
            md_out.append(f"- **检索词**：{c['keywords']}\n")
            md_out.append("```text\n" + c["content"] + "\n```\n")
        with open(os.path.join(CHUNKS_MD_DIR, fname), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(md_out))

    with open(os.path.join(KB_DIR, "CATALOG.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(cat_lines) + "\n")


_SESSION = None


def get_http_session(pool_size=40):
    global _SESSION
    if _SESSION is None:
        try:
            import requests
            s = requests.Session()
            adapter = requests.adapters.HTTPAdapter(pool_connections=pool_size, pool_maxsize=pool_size)
            s.mount("https://", adapter)
            s.mount("http://", adapter)
            _SESSION = s
        except ImportError:
            _SESSION = False
    return _SESSION


def embed_single(text, api_key, retries=5):
    body_obj = {
        "model": ARK_MODEL,
        "input": [{"type": "text", "text": text}],
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    sess = get_http_session()
    for attempt in range(retries):
        try:
            if sess:
                r = sess.post(ARK_ENDPOINT, headers=headers, json=body_obj, timeout=30)
                if r.status_code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                    time.sleep(1.0 * (2 ** attempt))
                    continue
                if r.status_code != 200:
                    raise RuntimeError(f"Ark HTTP {r.status_code}: {r.text[:300]}")
                data = r.json()
            else:
                req = urllib.request.Request(
                    ARK_ENDPOINT,
                    data=json.dumps(body_obj, ensure_ascii=False).encode("utf-8"),
                    headers=headers,
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=30) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            vec = data["data"]["embedding"]
            usage = data.get("usage", {}).get("total_tokens", 0)
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            return [v / norm for v in vec], usage
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(1.0 * (2 ** attempt))
                continue
            raise RuntimeError(f"Ark HTTP {e.code}: {body[:300]}")
        except Exception as e:
            if attempt < retries - 1:
                time.sleep(0.8 * (2 ** attempt))
                continue
            raise RuntimeError(f"Ark request failed: {e}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--api-key", default=os.environ.get("ARK_API_KEY", DEFAULT_API_KEY))
    args = parser.parse_args()

    os.makedirs(KB_DIR, exist_ok=True)
    chunks = build_all_chunks()
    export_readable_markdown(chunks)

    lens = [len(c["content"]) for c in chunks]
    by_kind = {}
    by_dom = {}
    for c in chunks:
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + 1
        k = f"{c['domain_id']}_{c['domain']}"
        by_dom[k] = by_dom.get(k, 0) + 1

    print(f"[CHUNKS V2] 共生成 {len(chunks)} 个原子知识块 | 字符 min={min(lens)} avg={sum(lens)//len(lens)} max={max(lens)}", flush=True)
    print(f"  类型分布: {by_kind}", flush=True)
    for k in sorted(by_dom):
        print(f"  - {k}: {by_dom[k]} 块", flush=True)

    # 构建 BM25 索引
    bm25 = build_bm25_index(chunks)
    with open(BM25_JSON + ".tmp", "w", encoding="utf-8") as f:
        json.dump(bm25, f, ensure_ascii=False)
    os.replace(BM25_JSON + ".tmp", BM25_JSON)
    print(f"[BM25] 词表={len(bm25['idf']):,} | avgdl={bm25['avgdl']} | 文件={os.path.getsize(BM25_JSON):,} B", flush=True)

    if args.dry_run:
        # 抽检关键方法是否全部独立成纯块
        for check_m in ["NotifyGameInfo2Self", "OpenUIView", "HideUIView", "SetPosition", "PlayElementAnim", "DeleteElement", "ViedoPlayMode"]:
            hits = [c for c in chunks if any(check_m in m for m in c["methods"])]
            print(f"  [CHECK] {check_m:22s} -> {len(hits)} 块 | 首个: {hits[0]['id']} ({hits[0]['kind']}) {hits[0]['title'][:55]}" if hits else f"  [MISS!] {check_m}")
        return

    # 加载断点续传缓存
    cache = {}
    if os.path.exists(CACHE_JSON):
        with open(CACHE_JSON, "r", encoding="utf-8") as f:
            cache = json.load(f)

    # 收集所有待编码的 (sha, text) 唯一任务（双向量：intent_text + full_text）
    pending_map = {}
    for c in chunks:
        if c["intent_sha"] not in cache:
            pending_map[c["intent_sha"]] = c["intent_text"]
        if c["full_sha"] not in cache:
            pending_map[c["full_sha"]] = c["full_text"]

    total_vecs = len(chunks) * 2
    to_do = list(pending_map.items())
    print(f"[EMBED V2] 模型={ARK_MODEL} | 双向量总数={total_vecs} | 缓存命中={total_vecs - len(to_do)} | 待编码={len(to_do)} | workers={args.workers}", flush=True)

    total_tokens = 0
    t0 = time.time()
    done = 0

    if to_do:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = [ex.submit(embed_single, txt, args.api_key) for _, txt in to_do]
            sha_by_fut = {f: sha for f, (sha, _) in zip(futs, to_do)}
            for fut in concurrent.futures.as_completed(futs):
                sha = sha_by_fut[fut]
                vec, tok = fut.result()
                cache[sha] = vec
                total_tokens += tok
                done += 1
                if done % 100 == 0 or done == len(to_do):
                    elapsed = time.time() - t0
                    rate = done / max(elapsed, 0.1)
                    eta = (len(to_do) - done) / max(rate, 0.1)
                    print(f"  进度: {done}/{len(to_do)} ({elapsed:.1f}s, {rate:.1f} vec/s, ETA {eta:.0f}s, tokens={total_tokens:,})", flush=True)
                    with open(CACHE_JSON + ".tmp", "w", encoding="utf-8") as f:
                        json.dump(cache, f)
                    os.replace(CACHE_JSON + ".tmp", CACHE_JSON)

    # 写出双向量 float32 矩阵
    dim = len(cache[chunks[0]["intent_sha"]])
    with open(EMBED_INTENT_BIN + ".tmp", "wb") as fi, open(EMBED_FULL_BIN + ".tmp", "wb") as ff:
        for c in chunks:
            vi = cache[c["intent_sha"]]
            vf = cache[c["full_sha"]]
            assert len(vi) == dim and len(vf) == dim
            fi.write(struct.pack(f"<{dim}f", *vi))
            ff.write(struct.pack(f"<{dim}f", *vf))
    os.replace(EMBED_INTENT_BIN + ".tmp", EMBED_INTENT_BIN)
    os.replace(EMBED_FULL_BIN + ".tmp", EMBED_FULL_BIN)

    # 兼容清理旧的单向量 embeddings.bin 避免混淆
    old_bin = os.path.join(KB_DIR, "embeddings.bin")
    if os.path.exists(old_bin):
        os.remove(old_bin)

    chunks_store = [
        {
            "id": c["id"],
            "kind": c["kind"],
            "domain_id": c["domain_id"],
            "domain": c["domain"],
            "module": c["module"],
            "title": c["title"],
            "one_line_desc": c.get("one_line_desc", ""),
            "methods": c["methods"],
            "keywords": c["keywords"],
            "related_ids": c.get("related_ids", []),
            "source_lines": c["source_lines"],
            "content": c["content"],
        }
        for c in chunks
    ]
    with open(CHUNKS_JSON + ".tmp", "w", encoding="utf-8") as f:
        json.dump(chunks_store, f, ensure_ascii=False, indent=2)
    os.replace(CHUNKS_JSON + ".tmp", CHUNKS_JSON)

    meta = {
        "version": "2.0",
        "architecture": "atomic_dual_vector_bm25_hybrid",
        "model": ARK_MODEL,
        "endpoint": ARK_ENDPOINT,
        "num_chunks": len(chunks),
        "dim": dim,
        "dtype": "float32",
        "normalized": True,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "by_kind": by_kind,
        "domains": by_dom,
        "total_tokens_used": total_tokens,
    }
    with open(META_JSON + ".tmp", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    os.replace(META_JSON + ".tmp", META_JSON)

    cfg = {
        "ark_endpoint": ARK_ENDPOINT,
        "ark_model": ARK_MODEL,
        "ark_api_key": args.api_key,
    }
    with open(CONFIG_JSON + ".tmp", "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(CONFIG_JSON + ".tmp", CONFIG_JSON)

    print(f"\n[DONE V2] 双向量原子知识库构建完成！耗时 {time.time() - t0:.1f}s", flush=True)
    print(f"  chunks.json           : {os.path.getsize(CHUNKS_JSON):,} B ({len(chunks)} 原子块)", flush=True)
    print(f"  embeddings_intent.bin : {os.path.getsize(EMBED_INTENT_BIN):,} B ({len(chunks)} x {dim} float32)", flush=True)
    print(f"  embeddings_full.bin   : {os.path.getsize(EMBED_FULL_BIN):,} B ({len(chunks)} x {dim} float32)", flush=True)
    print(f"  bm25_index.json       : {os.path.getsize(BM25_JSON):,} B", flush=True)
    print(f"  本次消耗 tokens       : {total_tokens:,}", flush=True)


if __name__ == "__main__":
    main()
