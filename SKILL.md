---
name: miniworld-dev-suite
description: >-
  迷你世界 3.0（v8.0 引擎）跨宿主离线全栈开发与资源中心商业化技能包：覆盖离线地图/UI（project.proj / .uprefab）、3.0 UGC Lua 脚本（.script / resourceList.data / string）、Blender 5.2 自研 3D 枪械/配件（含手枪单手姿态 10221x、adsOffset 像素校准、非确定动画槽位解包、双态光学镀膜 lens 节点 + scopeXPic 定制开镜准星）、7 口径弹药、生物/怪物、4 类道具、离线建筑、.pkg 客户端脚本逆向解析，以及资源中心商品封面/展示图渲染排版（1280×640）与文案规范（NameLimit=12 / DescLimit=1000 / 敏感词避坑）。当用户涉及任何迷你世界开发、3D 造枪造物、离线注图或资源中心上架时激活本技能。
---

# 迷你世界 3.0 跨宿主离线全栈开发技能包 (`miniworld-dev-suite`)

> 本技能包为 **完全自包含、零外部路径强绑定** 的便携包：自带 `sdk/`（含 `.uprefab` 二进制编解码与 8 份原生模板）、`tools/`（CLI 工具集）、`kb/`（889 条 API + 32 条避坑经验 + 2609 条官方粒子离线检索）、`scripts/`（Blender 3D 枪械镀膜镜片 + 准星绘制 + `1280×640` 商业排版）及 `references/`（8 份分主题技术手册）。任何宿主（Antigravity / Codex / Claude Code / OpenCode / Cursor）均可直接调用本目录脚本开箱执行。

---

## 0. 开工第一步：自检与工具入口（跨宿主统一 CLI）

假设 `<SKILL>` 为本 `SKILL.md` 所在目录，所有 CLI 工具均支持**直接运行、零硬编码**：

```powershell
# 1. 环境与模板自检（检查依赖、本地数据目录、lua51.dll、8 份 .uprefab 模板）
python "<SKILL>/tools/mw_cli.py" verify-env

# 2. 写盘前必检关图锁（确认玩家已退回主菜单，防止内存旧态回写覆盖磁盘）
python "<SKILL>/tools/mw_cli.py" check-closed

# 3. 扫描指定存档内已导入的 3D 模型/2D 贴图(s_*)及自定义枪械/子弹清单
python "<SKILL>/tools/mw_cli.py" scan-map --map <地图号或完整路径>

# 4. 解包指定地图 sandbox/asset/upload 中 Multi-Anim FBX 的真实动画槽位(1000..1003)
python "<SKILL>/tools/mw_cli.py" unpack-gun-anims --map <地图号> --filter <模型关键词>

# 5. 离线零 Key 检索 3.0 API / 实战避坑经验 / 2609 官方循环粒子 ID
python "<SKILL>/tools/mw_cli.py" kb api "Backpack PlayShortCutItemParticle" --top 4
python "<SKILL>/tools/mw_cli.py" kb exp "开镜 手枪 adsOffset lens" --top 4
python "<SKILL>/tools/mw_cli.py" kb particle "能量 蓝 电" --loop-only --top 10

# 6. 验证 3.0 Lua 脚本是否通过真实引擎 lua51.dll 与 Script 纯函数校验
python "<SKILL>/tools/mw_cli.py" validate-lua --file <path.lua>

# 7. 校验资源中心商品封面与展示图尺寸/比例/体积是否全部合规
python "<SKILL>/tools/mw_cli.py" validate-store-media --dir <图片文件夹>

# 8. 逆向检索游戏客户端 .pkg (game_script.pkg / patch_game_script.pkg) 与 LuaJIT 常量
python "<SKILL>/tools/mw_pkg_tool.py" search "<关键词>"
```

*(Shell 提示：Windows PowerShell 5.1 严禁使用 `&&` 或 `||`，请用 `;` 分隔并检查 `$LASTEXITCODE`；复杂 Python 逻辑优先写 `.py` 后执行。)*

---

## 1. 任务路由表（按需精准读取对应参考文档）

| 任务类型 | 必读文档（相对 `<SKILL>` 目录） | 核心 SDK / 工具 |
| :--- | :--- | :--- |
| **UI 界面 / `.script` 挂载 / 离线地图核心协议** | [`references/01_离线地图与UI脚本核心手册.md`](./references/01_离线地图与UI脚本核心手册.md) · [`02_UI提取溯源与100%引擎复刻指南.md`](./references/02_UI提取溯源与100%引擎复刻指南.md) | `sdk/script_sdk.py`, `sdk/creature_sdk.py` |
| **3D 硬表面枪械 / 4槽配件 / 动作校准 / 双态开镜 (`lens` + `scopeXPic`)** | [`references/03_自定义枪械与3D枪械组件完全指南.md`](./references/03_自定义枪械与3D枪械组件完全指南.md) · [`07_双态光学镀膜lens与开镜准星scopeXPic实战规范.md`](./references/07_双态光学镀膜lens与开镜准星scopeXPic实战规范.md) · [`PLAYBOOK_LEGENDARY_PARTICLE_GUN.md`](./references/PLAYBOOK_LEGENDARY_PARTICLE_GUN.md) | `sdk/gun_sdk.py`, `scripts/scope_lens_helper.py`, `tools/mw_cli.py` |
| **资源中心商店传图 (`1280×640`)、标题介绍规范与防屏蔽** | [`references/08_资源中心商业化传图与文案合规规范.md`](./references/08_资源中心商业化传图与文案合规规范.md) | `scripts/render_store_showcase_3d.py`, `scripts/compose_store_media.py` |
| **装备 / 投射物 / 近战工具 / 杂物 / 7口径子弹** | [`references/04_自定义道具全类型离线开发指南.md`](./references/04_自定义道具全类型离线开发指南.md) | `sdk/item_sdk.py`, `sdk/templates/base_ammo.uprefab` |
| **3D 自定义生物 / 怪物 / NPC / BOSS** | [`references/05_自定义生物数据结构与离线造生物完全指南.md`](./references/05_自定义生物数据结构与离线造生物完全指南.md) | `sdk/creature_sdk.py` |
| **离线建筑 / 蓝图 / 地形方块 (`arch_codec`)** | [`references/06_建筑方块数据结构完全指南.md`](./references/06_建筑方块数据结构完全指南.md) | `sdk/arch_codec.py` |
| **3D FBX 导入标准 & 本地 2048 维重型向量库调用** | [`references/3D_FBX_IMPORT_SPEC.md`](./references/3D_FBX_IMPORT_SPEC.md) | 本地 `databases/api_kb\` & `miniworld_exp_kb\`（同机自动可用） |

---

## 2. 十六条不可违背的引擎与商业化铁律

### A. 写盘、序列化与注册闭环红线
1. **【关图锁】** 修改任何 `w<地图号>` 文件前必先 `mw_cli.py check-closed` 确认已退出到主菜单；否则游戏退出保存时直接覆盖磁盘修改。
2. **【地图外备份 + 原子写盘】** 备份放在地图目录之外；写入走 `.tmp` + `os.replace`，地图目录内严禁残留 `.bak` / `.tmp`。
3. **【MiniBinV2 内联上限 `0..10`】** 绝不手写 MiniBin 编码器！必须调 `sdk/creature_sdk.py` 的 `encode_minibin_v2`（`resourceList.data` 用 `strict_c_int10=True`，`.uprefab` 用 `False`），且 `resourceList.data` 的 `fSize`（2 字节 u16 小端）须严格等于目标文件字节数；局部改动优先做原位字节替换。
4. **【道具/生物 5 文件注册闭环】** `.uprefab` + `.png_` + `allocatedids.json` + `string/38_0&1.t` + `resourceList.data`（**枪械 `FolderIdx=119`，其他道具 `FolderIdx=39`**）。
5. **【UI/Lua 脚本 4 文件闭环 + `Script` 纯函数红线】** `.script` + `.uprefab` + `string/20_0&1.t` + `resourceList.data`；返回的 `Script` 表除 `propertys` / `openFnArgs` 外**严禁挂载任何非函数字段**（常量全用 `local`），且 `project.proj` 中**严禁使用半透明（`alpha<100`）父节点包裹可见子节点**（FairyGUI 乘法透传会让整组子控件消失）。
6. **【真实 `s_*` 资产依赖不可伪造】** Blender 离线导出 FBX 与 PNG，必须由用户在游戏编辑器「资源中心」导入拿到真实 `s_<雪花ID>`，再扫描 `resourceList.data` 写入 `desc.json -> dependIds`。
7. **【快捷栏快照缓存】** 每次更新已有枪械/道具后，务必提醒用户**丢弃快捷栏旧道具，从「背包 → 道具 → 自定义」重拿新实例**测试！

### B. 3D 硬表面枪械、动作与双态真开镜铁律
8. **【FBX 标准坐标系 & 接口契约】** Binary FBX 7.4，导出前应用旋转并按 `-Z` 前、`+Y` 上；Blender 本地握把中心为 `(0,0,0)`、枪口 `-Y`、上方 `+Z`、枪管轴线 `Z=0.084`、准镜挂点 `d_sight2=(0,-0.055,0.119)`、光学中心点 `OPTIC_POINT=(0,0.005,0.0475)`；配 `EdgeSplit(38°)` 与 4 张内嵌 `1024×1024` PBR 贴图。配件挂点使用 `base_gun_v7.uprefab` (`gun_anchor_point=1014`, `rot=(-90,0,180)`), **严禁写 `canbesimple: true`**。
9. **【零站立晃动 + 去致盲枪口焰】** Blender `idle` 轨枪体/瞄具 `delta == 0`；`GunEdit` 强设 `gunIdle=""`、FPS/ADS 晃动全 `0`、`particlesGunFire=-1002`（防贴脸黄光），保留弹道与命中粒子 `5072 / 3090 / 3091`。
10. **【非确定性 FBX 动画槽位必须解包映射】** 游戏导入多动画 FBX 时非确定性分配 `1000..1003`；严禁硬编码 `"1002"` 为射击！必用 `mw_cli.py unpack-gun-anims` 从 `sandbox/asset/upload/` 解包映射 `shoot`/`reload` 精确槽位。
11. **【分枪型手持姿势 & `adsOffset` 像素标定】**
    - **长枪（步/冲/狙/霰）**：`fpsAnim="100137"`（`102181..102188` 组），`fpsscale=(0.44,0.44,0.44)`，`fpspos=(-0.03,-0.01,0.01)`，`adsOffset=(-1.04,+2.14,-2.90)`。
    - **手枪（如沙漠之鹰）**：严禁复用步枪组或 G17(`102171` 歪斜 16°)。采用**沙漠之鹰单手专属动作组**（`fpsAnim="100136"`, `equipAnim="102210"`, `fpsHipHandIdle="102211"`, `fpsHipHandFire="102212"`, `fpsAdsHandIdle="102216"`, `fpsAdsHandFire="102217"`, `fpsHipHandReloadPhase2="102213"`, `2Empty="102214"`, `Inspect="102215"`, `Run="102271"`, TPS `100136/100127/100138`），`fpsscale=(0.58,0.58,0.58)`，`fpspos=(-0.02,-0.01,0.01)`，`adsOffset=(-1.04,-3.20,+1.00)`，`scopeMagnification=1.25`。
12. **【双态真开镜协议：`lens` 子节点 + `scopeXPic`】**
    - 瞄准镜内孔仍需 100% 物理镂空（防普通 PBR 变死白墙），但支持在 `Att_*_Scope_*` 下挂载唯一子网格 **`lens`**（单面朝 `+Y` 射手眼侧，1 个材质槽带暗色 AR 镀膜纹理用于腰射展示）；配合 `GunEdit` 设置 `gunVersion=1`、`adsXFunction=true`、`scopeXPic="8_s_<id>"`、`adsXScale`，进开镜瞬间引擎自动用 `Sight.templatemat` 替换 `lens` 并透射高精准星分划。
    - `ScopeReticle_*.png`（`512×512` RGBA）**审核避坑（`679|17`）**：避免大号对称圆环+放射星芒辐条结构（易被图片审核误伤），优先采用断弧、短刻度线与居中微小准点。

### C. 资源中心商品上架（传图 / 文案 / 过审）铁律
13. **【商店图精确像素规范】** `comppluginpacksetpicsctrl` / `compmarketpacksetpicsctrl` 强制要求：**`512×256` ~ `1280×640`（推荐统一导出精确 `1280×640` `2:1` RGB PNG）**，单张上限 `PicFileLimit=5120KB`（`< 5MB`），插件包需 **1 封面 + 3~9 展示图**（`AddPicMin=3, Max=9`）。
14. **【商品名与介绍字数 & 转义红线】** `NameLimit = 12` 字符、`DescLimit = 1000` 字符、`MaxTagCnt = 10`；介绍框会将 `<` / `>` 转义为 `&lt;` / `&gt;`，一律使用纯文本 + Unicode 符号排版。
15. **【客户端敏感词避坑】** 实测 **`"12号战术鹿弹"` 会被前端屏蔽成 `*****`**！任何涉及 12 口径霰弹请改写为 **`"12口径"`** 或 **`"战术散弹"`**；商业文案避免现实暴力/血腥字眼。
16. **【枪身常驻能量粒子双层方案】** `GunEdit` 无枪身常驻粒子字段；需结合「Blender 自发光骨骼晶粒动画 + 3.0 Lua `Backpack:PlayShortCutItemParticle`（如 `1019/1210/1185/1023/1301`，缩放 `0.25~0.45`）」。
