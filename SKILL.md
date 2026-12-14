---
name: miniworld-dev-suite
description: >-
  迷你世界 3.0（v8.0 引擎）跨宿主离线全栈开发与资源中心商业化技能包：覆盖离线地图/UI（project.proj / .uprefab）、本地主角存档位置与飞行状态查询和修改、3.0 UGC Lua 脚本（.script / resourceList.data / string）、Blender 5.2 自研 3D 枪械/配件（默认 2 件套一体化枪体[含 d_mag1 动骨弹匣]+独立镀膜瞄准镜[lens + scopeXPic]，亦兼容 5 件套 DIY 拆件，含手枪单手姿态 10221x、adsOffset 几何与实测像素校准、非确定动画槽位解包）、7 口径弹药、生物/怪物、4 类道具、离线建筑、原生地形分区与实机走查、.pkg 客户端脚本逆向解析，批量皮肤、曲面精修、轮廓差异化、音效与 FBX 法线回读、导入配对、静态外观修订、离线展柜，以及资源中心商品封面/展示图渲染排版（1280×640）与文案规范（NameLimit=12 / DescLimit=1000 / 敏感词避坑）。当用户涉及任何迷你世界开发、3D 造枪造物、离线注图或资源中心上架时激活本技能。
---

# 迷你世界 3.0 跨宿主离线全栈开发技能包 (`miniworld-dev-suite`)

> 本技能包为 **完全自包含、零外部路径强绑定** 的便携包：自带 `sdk/`（含 `.uprefab` 二进制编解码、8 份原生模板、`player_pos_sdk` 及原生地形 7 模块）、`tools/`（CLI / 地形 / 实机走查 / ADS 标定 / 批量导入配对）、`kb/`（889 条 API + 47 条避坑经验 + 2609 条官方粒子离线检索）、`scripts/`（Blender 3D 枪械镀膜镜片 + 曲面精修 + FBX 回读 + 准星绘制 + `1280×640` 商业排版 + 离线展柜）及 `references/`（全套分主题技术手册）。任何宿主（Antigravity / Codex / Claude Code / OpenCode / Cursor）均可直接调用本目录脚本开箱执行。

---

## 0. 开工第一步：自检与工具入口（跨宿主统一 CLI）

假设 `<SKILL>` 为本 `SKILL.md` 所在目录，所有 CLI 工具均支持**直接运行、零硬编码**：

```powershell
# 1. 环境与模板自检（检查依赖、本地数据目录、lua51.dll、8 份 .uprefab 模板）
python "<SKILL>/tools/mw_cli.py" verify-env

# 2. 写盘前必检关图锁（确认玩家已退回主菜单，防止内存旧态回写覆盖磁盘）
python "<SKILL>/tools/mw_cli.py" check-closed

# 3. 扫描指定存档内已导入的 3D 模型/2D 贴图(s_*)/音效及自定义枪械/子弹清单
python "<SKILL>/tools/mw_cli.py" scan-map --map <地图号或完整路径>

# 4. 解包指定地图 sandbox/asset/upload 中 Multi-Anim FBX 的真实动画槽位（从 1000 起，按实际动作数）
python "<SKILL>/tools/mw_cli.py" unpack-gun-anims --map <地图号> --filter <模型关键词>

# 5. 离线零 Key 检索 3.0 API / 实战避坑经验 / 2609 官方循环粒子 ID
python "<SKILL>/tools/mw_cli.py" kb api "Backpack PlayShortCutItemParticle" --top 4
python "<SKILL>/tools/mw_cli.py" kb exp "2件套 开镜 手枪 adsOffset lens" --top 4
python "<SKILL>/tools/mw_cli.py" kb particle "能量 蓝 电" --loop-only --top 10

# 6. 验证 3.0 Lua 脚本是否通过真实引擎 lua51.dll 与 Script 纯函数校验
python "<SKILL>/tools/mw_cli.py" validate-lua --file <path.lua>

# 7. 校验资源中心商品封面与展示图尺寸/比例/体积是否全部合规
python "<SKILL>/tools/mw_cli.py" validate-store-media --dir <图片文件夹>

# 8. 逆向检索游戏客户端 .pkg (game_script.pkg / patch_game_script.pkg) 与 LuaJIT 常量
python "<SKILL>/tools/mw_pkg_tool.py" search "<关键词>"

# 9. 查询主角的存档位置与移动方式，预演下次进图时在空中悬停
python "<SKILL>/tools/mw_cli.py" get-player-pos --map <地图号>
python "<SKILL>/tools/mw_cli.py" set-player-pos --map <地图号> --x 22 --y 115 --z 95 --move-mode fly --dry-run

# 10. 回读原生自定义枪械，核对专用图标和普通/空仓换弹
python "<SKILL>/tools/mw_cli.py" validate-gun-bindings --map MAP_ID --item GUN_RID --icon-id ICON_S_ID --reload-clip RELOAD_ACTION --empty-reload-clip EMPTY_RELOAD_ACTION

# 11. 用当前模型的开镜原图计算实际 X/Y 平移
python "<SKILL>/tools/calibrate_ads.py" fit ADS_PROBES.json --axes xy
```

*(Shell 提示：Windows PowerShell 5.1 严禁使用 `&&` 或 `||`，请用 `;` 分隔并检查 `$LASTEXITCODE`；复杂 Python 逻辑优先写 `.py` 后执行。)*

---

### 先做可近看的曲面与独立轮廓

新建或翻修 3D 资产时，涉及圆、圆角、弯管、球体、光泽或低面数精修，先读[曲面精修与验收](./references/surface-finish.md)。按实际观察距离分配轮廓分段。曲面按角点插值，锐边与大平面单独保护，颜色渐变沿连续 UV 展开。不要只切硬边、全局细分或只平滑展柜。实体回读和展柜都检查角点法线与轮廓。保留明确需要的切面风格。

- 建模可用 `scripts/curved_mesh.py`、`scripts/surface_finish.py`、`scripts/cosmetic_mesh.py`。回读用 `scripts/audit_fbx.py --check-smooth --viewer`，检查转动时的反光、端面和细节。
- 系列量产前先做一件代表样本，按原版、同面数法线版、轮廓与材质精修版比较。不同批次先用 `scripts/shape_review.py` 看剪影。各家族采用独立主体与动件设计，避免沿用同一个机身只替换装饰。

### 批量皮肤与共享外观

- 多款资源、补导、动作同名、静态模型误报、批量装配、返工、音效或离线展柜，读[成套资源工具](./references/collection-tools.md)。入口为 `mw_cli.py audit-assets / match-imports / map-clips / check-items / replace-models`。复用最新地图副本，保留角色和快捷栏数据。实际改图仅限用户授权的地图和道具。
- **开镜只有空心环或没有准点**时先读[实机反例](./references/07_双态光学镀膜lens与开镜准星scopeXPic实战规范.md)。中心净空和图案可见是两项检查。窄环 `lens` 加有效 `scopeXPic` 仍可能只看到空圈。要常显时可用父网格小图案，要动态显示时先实测一件。离线通过不能写成实机通过。
- **多动作导入**按模型核对完整动作名与依赖数量，缓存创建时间相同要有独立顺序证据。静态外观不要一律要求 `resType=11`。按现象搜索 `mw_cli.py kb exp "空心环"` 或 `"静态模型"`。

## 1. 任务路由表（按需精准读取对应参考文档）

| 任务类型 | 必读文档（相对 `<SKILL>` 目录） | 核心 SDK / 工具 |
| :--- | :--- | :--- |
| **UI 界面 / `.script` 挂载 / 离线地图核心协议** | [`references/01_离线地图与UI脚本核心手册.md`](./references/01_离线地图与UI脚本核心手册.md) · [`02_UI提取溯源与100%引擎复刻指南.md`](./references/02_UI提取溯源与100%引擎复刻指南.md) | `sdk/script_sdk.py`, `sdk/creature_sdk.py` |
| **3D 硬表面枪械 / 默认2件套(一体化枪体+独立瞄镜) / 动作与 ADS 校准 / 双态开镜 (`lens` + `scopeXPic`)** | [`references/03_自定义枪械与3D枪械组件完全指南.md`](./references/03_自定义枪械与3D枪械组件完全指南.md) · [`07_双态光学镀膜lens与开镜准星scopeXPic实战规范.md`](./references/07_双态光学镀膜lens与开镜准星scopeXPic实战规范.md) · [`ads-geometry.md`](./references/ads-geometry.md) · [`PLAYBOOK_LEGENDARY_PARTICLE_GUN.md`](./references/PLAYBOOK_LEGENDARY_PARTICLE_GUN.md) | `sdk/gun_sdk.py` (`build_2part_gun_uprefab`), `scripts/scope_lens_helper.py`, `tools/calibrate_ads.py`, `tools/mw_cli.py` |
| **批量皮肤 / 曲面精修 / FBX 回读 / 离线展柜** | [`references/collection-tools.md`](./references/collection-tools.md) · [`surface-finish.md`](./references/surface-finish.md) | `tools/mw_assets.py`, `tools/mw_items.py`, `scripts/audit_fbx.py`, `scripts/surface_finish.py`, `scripts/pack_collection.py` |
| **资源中心商店传图 (`1280×640`)、标题介绍规范与防屏蔽** | [`references/08_资源中心商业化传图与文案合规规范.md`](./references/08_资源中心商业化传图与文案合规规范.md) | `scripts/render_store_showcase_3d.py`, `scripts/compose_store_media.py` |
| **装备 / 投射物 / 近战工具 / 杂物 / 7口径子弹** | [`references/04_自定义道具全类型离线开发指南.md`](./references/04_自定义道具全类型离线开发指南.md) | `sdk/item_sdk.py`, `sdk/templates/base_ammo.uprefab` |
| **3D 自定义生物 / 怪物 / NPC / BOSS** | [`references/05_自定义生物数据结构与离线造生物完全指南.md`](./references/05_自定义生物数据结构与离线造生物完全指南.md) | `sdk/creature_sdk.py` |
| **离线建筑 / 蓝图 / 地形方块 (`arch_codec` & 原生 `m0` 施工走查)** | [`references/06_建筑方块数据结构完全指南.md`](./references/06_建筑方块数据结构完全指南.md) · [`architecture-workflow.md`](./references/architecture-workflow.md) | `sdk/arch_codec.py`, `sdk/terrain_*.py`, `tools/mw_terrain.py`, `tools/mw_build_review.py`, `tools/mw_game_window.py` |
| **离线查看 / 设置本地主角位置与飞行状态** | [`references/player-position.md`](./references/player-position.md) | `sdk/player_pos_sdk.py`, `mw_cli.py get-player-pos / set-player-pos` |
| **3D FBX 导入标准 & 本地 2048 维重型向量库调用** | [`references/3D_FBX_IMPORT_SPEC.md`](./references/3D_FBX_IMPORT_SPEC.md) | 本地 `databases/api_kb/` & `databases/exp_kb/`（自带完整预构建索引，配 `ARK_API_KEY` 即开 2048 维检索） |

使用自研 FBX 的原生枪械入图和修订按[交付验收流程](./references/03_自定义枪械与3D枪械组件完全指南.md#十原生自定义枪械交付验收)操作。首次打包就按任务范围安排枪身动作、专用图标和瞄准校准。写盘后运行 `validate-gun-bindings` 核对本次交付项。存档回读记录为离线通过，客户端效果按实测记录。用户选择自行实测时，完成离线工作后把测试留给用户。

---

### 建筑场景验收

制作和返工地图时，以玩家眼高沿实际路线看到的细节验收。覆盖室外物件、台阶与门槛、可进入的室内、异形块接缝与净空。按用途布置车辆或推车、家具和设备。按 [建筑方块指南第七节](./references/06_建筑方块数据结构完全指南.md#七玩家眼高的细节设计与实机验收) 记录近景、问题和复验。

需要原生姿态样板、近景和通行核验，或从设计体素安全写回地形时，读[建筑施工、实机走查和避坑](./references/architecture-workflow.md)。工具入口为 `mw_build_review.py`、`mw_terrain.py` 和 `mw_game_window.py`。

## 2. 十六条不可违背的引擎与商业化铁律

### A. 写盘、序列化与注册闭环红线
1. **【关图锁】** 修改任何 `w<地图号>` 文件前必先 `mw_cli.py check-closed` 确认已退出到主菜单；否则游戏退出保存时直接覆盖磁盘修改。
2. **【地图外备份 + 原子写盘】** 备份放在地图目录之外；写入走 `.tmp` + `os.replace`，地图目录内严禁残留 `.bak` / `.tmp`。
3. **【MiniBinV2 内联上限 `0..10`】** 绝不手写 MiniBin 编码器！必须调 `sdk/creature_sdk.py` 的 `encode_minibin_v2`（`resourceList.data` 用 `strict_c_int10=True`，`.uprefab` 用 `False`），且 `resourceList.data` 的 `fSize`（2 字节 u16 小端）须严格等于目标文件字节数；局部改动优先做原位字节替换。
4. **【道具/生物 5 文件注册闭环】** `.uprefab` + `.png_` + `allocatedids.json` + `string/38_0&1.t` + `resourceList.data`（**枪械 `FolderIdx=119`，其他道具 `FolderIdx=39`**）。
5. **【UI/Lua 脚本 4 文件闭环 + `Script` 纯函数红线】** `.script` + `.uprefab` + `string/20_0&1.t` + `resourceList.data`；返回的 `Script` 表除 `propertys` / `openFnArgs` 外**严禁挂载任何非函数字段**（常量全用 `local`），且 `project.proj` 中**严禁使用半透明（`alpha<100`）父节点包裹可见子节点**（FairyGUI 乘法透传会让整组子控件消失）。
6. **【真实 `s_*` 资产依赖不可伪造】** FBX 与专用图标 PNG 经编辑器「资源中心」导入后，从目标地图 `resourceList.data` 取真实 ID 写入 `desc.json -> dependIds`。枪械运行时专用图标用 `ItemEdit.icon = "8_s_<图片ID>"` 和 `customicon = true`，`.png_` 单独存放本地缩略图。
7. **【快捷栏快照缓存】** 更新已有枪械或道具后，请用户从「背包 → 道具 → 自定义」取新实例测试，优先用空快捷栏位。保留用户已有物品。

### B. 3D 硬表面枪械、动作与双态真开镜铁律
8. **【默认 2 件套造枪架构 + FBX 标准坐标系与接口契约】**
   - **默认量产方案（强烈推荐）**：每把枪仅导出 **2 个 FBX**（上传量锐减 60%，可直接调用 `gun_sdk.build_2part_gun_uprefab(...)`）：
     1. `Gun_<Name>_Body.fbx`：整合机匣/枪管/护木/**枪托/枪口装置**（100% 绑 `gun_body` 骨）+ 枪机（100% 绑 `bolt`）+ **一体内置弹匣**（弹匣顶点 **100% 严格仅绑 `d_mag1` 骨**，严禁与 `gun_body` 混权，换弹动作由体内 `d_mag1` 直接驱动拨插/甩换）；合并后三角面必须 **`<= 15,000`**（建议适度简化导轨倒角至 **`10,000~13,500`** 面）、`<= 4` 材质槽、1~2 套 `1024×1024` PBR 贴图，只需留 **`d_sight2`** 外部挂点；
     2. `Att_<Name>_Scope_<Optic>.fbx`：保留独立挂载 `d_sight2`，确保 `lens` + `scopeXPic` 双态真开镜与倍镜跨枪混搭正常。仅当确需游戏内/离线 DIY 替换枪口/弹匣/枪托时，才切换为「5 件套模块化拆分模式」。
   - **坐标系与表面法线**：Binary FBX 7.4，导出前应用旋转并按 `-Z` 前、`+Y` 上。Blender 本地将实际握持中心置于 `(0,0,0)`，枪口朝 `-Y`，上方为 `+Z`。枪管高度、镜座与物理光心按模型确定（原 M416 范例固定坐标仅适用于该模型）。按形状划分锐边和平滑法线（`scripts/surface_finish.py`），保留 4 张内嵌 `1024×1024` PBR 贴图。配件挂点使用 `base_gun_v7.uprefab`（`gun_anchor_point=1014`，`rot=(-90,0,180)`），**严禁写 `canbesimple: true`**。
9. **【零站立晃动与去致盲枪口焰】** Blender `idle` 轨的枪体和瞄具保持静止。静态待机使用 `gunIdle=""`，有独立能量待机动画时核对其导入槽位。FPS/ADS 晃动全 `0`，用 `particlesGunFire=-1002` 避免贴脸黄光，保留弹道和命中粒子 `5072 / 3090 / 3091`。
10. **【导入后按动作名绑定】** 用 `unpack-gun-anims`（或批量 `map-clips`）核对目标模型的导入槽位。自研整弹匣枪的普通和空仓枪身动作分别绑定 `gunReloadPhase2`、`gunReloadPhase2Empty`，并检查手部动作和时长。手部预设只负责对应的手部动作。
11. **【沿模型光轴做 ADS 校准】** 按[ADS 几何校准](./references/ads-geometry.md)标记握持点、后照门或近端镜孔、前准星或远端光心。先验证方向和净空，再用当前配置的实测位移求 `adsOffset`。新枪或换镜使用 X/Y 两探针，单轴修订只用该轴已有的两次可比截图。
    - **长枪（步/冲/狙/霰）起始预设**采用 `fpsAnim="100137"`（`102181..102188` 组），`fpsscale=(0.44,0.44,0.44)`，`fpspos=(-0.03,-0.01,0.01)`，`adsOffset=(-1.04,+2.14,-2.90)`。初值以后的位移按本模型的画面计算。
    - **手枪（如沙漠之鹰）**：严禁复用步枪组或 G17(`102171` 歪斜 16°)。采用**沙漠之鹰单手专属动作组**（`fpsAnim="100136"`, `equipAnim="102210"`, `fpsHipHandIdle="102211"`, `fpsHipHandFire="102212"`, `fpsAdsHandIdle="102216"`, `fpsAdsHandFire="102217"`, `fpsHipHandReloadPhase2="102213"`, `2Empty="102214"`, `Inspect="102215"`, `Run="102271"`, TPS `100136/100127/100138`），`fpsscale=(0.58,0.58,0.58)`，`fpspos=(-0.02,-0.01,0.01)`，`adsOffset=(-1.04,-3.20,+1.00)`，`scopeMagnification=1.25`。
12. **【双态真开镜协议：`lens` 子节点 + `scopeXPic`】**
    - 镜窗保持通透，避免普通 PBR 整片遮挡。常显图案可占用局部。采用原生双态方案时，`Att_*_Scope_*` 下的 `lens` 子网格与 `GunEdit` 中的 `gunVersion`、`adsXFunction`、`scopeXPic`、`adsXScale` 需共同核对。窄环子网格可能仍然显示空圈，须在游戏内检查。
    - `ScopeReticle_*.png`（`512×512` RGBA）**审核避坑（`679|17`）**：避免大号对称圆环+放射星芒辐条结构（易被图片审核误伤），优先采用断弧、短刻度线与居中微小准点。

### C. 资源中心商品上架（传图 / 文案 / 过审）铁律
13. **【商店图精确像素规范】** `comppluginpacksetpicsctrl` / `compmarketpacksetpicsctrl` 强制要求：**`512×256` ~ `1280×640`（推荐统一导出精确 `1280×640` `2:1` RGB PNG）**，单张上限 `PicFileLimit=5120KB`（`< 5MB`），插件包需 **1 封面 + 3~9 展示图**（`AddPicMin=3, Max=9`）。
14. **【商品名与介绍字数 & 转义红线】** `NameLimit = 12` 字符、`DescLimit = 1000` 字符、`MaxTagCnt = 10`；介绍框会将 `<` / `>` 转义为 `&lt;` / `&gt;`，一律使用纯文本 + Unicode 符号排版。
15. **【客户端敏感词避坑】** 实测 **`"12号战术鹿弹"` 会被前端屏蔽成 `*****`**！任何涉及 12 口径霰弹请改写为 **`"12口径"`** 或 **`"战术散弹"`**；商业文案避免现实暴力/血腥字眼。
16. **【枪身常驻能量粒子双层方案】** `GunEdit` 无枪身常驻粒子字段；需结合「Blender 自发光骨骼晶粒动画 + 3.0 Lua `Backpack:PlayShortCutItemParticle`（如 `1019/1210/1185/1023/1301`，缩放 `0.25~0.45`）」。
