# 专题实战 SOP：离线打造「传奇级别 + 枪身弥漫能量粒子」3D 自定义枪械

> 本文档是面向零记忆 AI 的完整端到端作业指导书。严格按以下 **5 个阶段** 执行，即可在无记忆状态下一次性产出**造型媲美顶级传奇皮肤、开镜准星死锁居中、零站立晃动、无致盲枪口焰、且枪身内外弥漫真实能量粒子**的迷你世界 3.0 自定义枪械。

---

## 核心技术揭秘：为什么传奇「能量粒子枪」必须采用双层特效架构？

经跨全量地图 `.uprefab` 逆向实证：
- 迷你世界原生 `GunEdit` 组件只包含 **开火/弹道/抛壳/命中** 粒子字段（`particlesGunFire` / `particlesBullet` / `particlesBulletOut` / `particlesBulletBlockHit` / `particlesBulletMobHit`），**没有「枪身常驻环境粒子」字段**。
- 因此，要在枪身中弥漫出震撼且不挡瞄准的能量粒子，必须组合 **Layer 1（3D 物理能量结构）+ Layer 2（真引擎 GPU 手持粒子流）**：

| 特效层级 | 实现载体 | 视觉效果 | 避坑红线 |
|---|---|---|---|
| **Layer 1：3D 枪身物理能量核 + 浮游晶粒** | Blender 5.2 FBX（独立骨骼 `energy_core` / `energy_mote_1..6` + 高饱和自发光 PBR 贴图） | 枪身护木/机匣镂空槽内嵌炽热等离子能量柱，微米级结晶能量碎粒沿枪身骨架缓缓漂浮旋转，第一/三人称都极度立体 | 枪身主骨与瞄具在 `idle` 轨 **100% 静止不动**，仅让独立能量骨骼运动，绝不引发瞄准晃动 |
| **Layer 2：引擎原生 GPU 循环粒子流** | 3.0 Lua 世界组件脚本（`sdk/script_sdk.py` 调用 `Backpack:PlayShortCutItemParticle`） | 真正会飘散、发光、带拖尾的引擎级动态能量粒子（如 `1019 蓝色粒子` + `1210 蓝色光点` + `1185 电旋` / `1000 紫焰` / `1023 金色光芒`）沿机匣→护木→枪管多点弥漫 | 单层 `scale` 控制在 `0.25~0.45`，粒子偏移沿枪身中下侧布置，既炫酷又不糊开镜视窗；切枪自动 `StopShortCutItemEffect` 清理 |

---

## 阶段一：Blender 5.2 建模、骨骼绑定、能量晶粒动画与 FBX 导出

1. **坐标系与骨架基线**：直接参考 [`blender_3d/gun_m416_legend/build_m416_body.py`](./blender_3d/gun_m416_legend/build_m416_body.py)（该脚本已实机通过射击/奔跑/换弹/开镜全动作验收！）与 [`blender_3d/3D_FBX_IMPORT_SPEC.md`](./blender_3d/3D_FBX_IMPORT_SPEC.md)。
2. **传奇级造型升级要点（默认 2 件套一体化枪体架构）**：
   - **枪身结构**：推荐按**默认 2 件套架构**打造一体化 `Gun_Body`——将**机匣 + 镂空散热护木 + 消焰枪口 + 战术枪托**合体 100% 绑定 `gun_body`，**内置能量弹匣**顶点 **100% 严格仅绑 `d_mag1` 骨骼**以保留完整换弹动作（控面 `<= 15,000`、建议 `10,000~13,500` 面）；仅将**双态镀膜瞄准镜 (`lens` + `d_sight2`)** 拆为第 2 个独立 FBX（仅需多配件 DIY 换装时才额外拆出 `d_muzzle`/`d_mag1`/`d_stock` 5 件套）。
   - **能量贴图（PBR `1024x1024`）**：深曜石/钛银金属主漆 + 烫金/玄金描边 + 霓虹青蓝/紫电/星金高饱和能量发光通道（参考 `blender_3d/gun_m416_legend/gen_textures.py`）。
   - **枪身浮游能量粒子几何体（Layer 1）**：在护木镂空槽和机匣核心周围建立 8~16 颗细小八面体/菱形能量微粒，分别绑定到 `d_energy_ring`、`d_mote_a`、`d_mote_b` 等子骨骼；在 `idle` 动作里做平滑无缝循环旋转与微小上下浮动（例如 60 帧循环），同时确保 `root`/`receiver` 主骨 **零位移、零旋转**！
   - **瞄准镜（强制铁律）**：必须采用 **100% 物理镂空通孔全息镜**（参考 [`blender_3d/gun_m416_legend/build_hollow_scope.py`](./blender_3d/gun_m416_legend/build_hollow_scope.py)），镜窗内严禁放置实体玻璃面片！
3. **4 轨标准动作规范**：
   - `idle`：枪身 100% 静止，仅能量环/浮游微粒平滑循环流动
   - `shoot`：枪栓后坐 + 枪身干脆短促后坐回弹
   - `reload`：卸弹匣 + 充能插回 + 拉栓
   - `sprint`：标准战术低姿持枪奔跑
4. **渲染多视角预览图自检**：在 Blender 无头脚本末尾用 EEVEE/Workbench 渲染正侧/三四分/开镜后视三张预览 PNG，目视确认：**全息镜中心完全透光、枪口朝向正确、能量导轨与浮游微粒清晰、三角面数 `<= 15,000`**。
5. **导出 Binary FBX**：`path_mode='COPY', embed_textures=True, add_leaf_bones=False, bake_anim=True, bake_anim_use_all_actions=True, bake_anim_use_nla_strips=False`。

---

## 阶段二：获取引擎真实 3D 资产 `s_*` ID（用户导入或复用已有）

- **情况 A（全新自研 FBX）**：把导出的 `.fbx` 文件路径交给用户（默认仅 **2 个 FBX：`Gun_Body` 含动作 + `Att_Scope` 含 `lens` 静态网格**；若选 5 件套 DIY 模式才附带独立枪口/弹匣/枪托），请用户在迷你世界编辑器打开目标地图 → **资源中心 → 导入模型** 勾选导入，保存并**退出地图回到主菜单**。
- **情况 B（快速验证/复用已有模型）**：如果用户希望跳过上传，直接用目标地图 `resourceList.data` 里已存在的 `Type=16` 模型（如 `s_591447805040050178` 骨骼主枪身 + `s_591468038819725316` 镂空全息镜 + 配件），可直接进入阶段三！

导入并退图后，先运行关图锁与资产扫描：

```python
import os, sys
sys.path.insert(0, os.path.abspath("sdk"))
import creature_sdk as core, gun_sdk as gsdk

MAP_DIR = r"%APPDATA%\miniworddata110\data\w<目标地图号>"
gsdk.verify_map_closed()  # 强制校验 GameApp.log 关图锁

rl = core.MiniBinV2Decoder(
    dict(core.read_zc_container(os.path.join(MAP_DIR, "resourceList.data")))["resourceList.data"]
).read_val()
for x in rl["resouceInfos"]:
    if x.get("Type") == 16:  # 自定义 3D 模型
        print(x.get("id"), x.get("Name") or x.get("exData"))
```

---

## 阶段三：使用 `sdk/gun_sdk.py` 离线封装并注册传奇 3D 枪械

参考 [`examples/deploy_legendary_gun.py`](./examples/deploy_legendary_gun.py)，务必锁死以下实机验证过的黄金参数：

1. **模板与多配件挂载**：使用 `template_name="base_gun_v7.uprefab"`（确保版本为 `7.0` 使 `anchorMeshGroup` 旋转缩放 100% 生效）。默认 **2 件套模式** 直接调用 `gun_sdk.build_2part_gun_uprefab(..., main_model_id=body_sid, scope_model_id=scope_sid)` 自动完成 `d_sight2` 挂载与长枪/手枪实机校轴；若使用 5 件套 DIY 模式则用 `gun_sdk.make_v7_blender_anchor(...)` 组合全部挂件。
2. **开镜死锁居中 (`adsOffset`)**：
   - 符号铁律：**`+Y`=抬高枪身/瞄具，`-Y`=压低，`-X`=左移，`+X`=右移，`-Z`=拉近放大镜窗**。
   - 若基于 `build_m416_body.py` 同一套基准坐标系与瞄具高度（`d_sight2=(0,-0.055,0.119)` + `OPTIC_POINT=(0,0.005,0.0475)` + `fpsscale=0.44`），直接套用双全开镜像素级精确居中解：**`ads_offset=(-1.04, 2.14, -2.90)`**（灵敏度：`ΔadsX=1.0 → 2.31%` 屏宽、`ΔadsY=1.0 → 4.95%` 屏高）。
3. **零晃动 + 无致盲枪口焰**：
   - `gunIdle=""`（若希望 `idle` 中独立的能量骨骼持续旋转，则保留 `gunIdle="idle"` 并将 Blender 主枪身骨关键帧设死为 0 偏移！）
   - `fpsArmShakeAmplitude=0`, `fpsArmShakeSpeed=0`, `adsArmShakeAmplitude=0`, `adsArmShakeSpeed=0`
   - `particlesGunFire=-1002`（禁用贴脸致盲原点枪口焰）
   - `particlesBullet=5072`, `particlesBulletOut=5069`, `particlesBulletBlockHit=3090`, `particlesBulletMobHit=3091`
4. **传奇数值与 200×200 RGBA 图标**
   - `quality_level=5` 表示传奇金品质。制作小尺寸清晰的专用 PNG，经资源中心导入，以实际图片 ID 配置 `ItemEdit.icon`。缩略图副本写入 `.png_`。图标和普通、空仓换弹按[整枪交付验收](./03_自定义枪械与3D枪械组件完全指南.md#十原生自定义枪械交付验收)回读。
5. **写入前地图外备份 + 5 文件原子注册**：
   - 备份 `resourceList.data`、`ugc/scene/allocatedids.json`、`string/38_0.t`、`string/38_1.t` 到**地图目录之外**。
   - 调用 `gun_sdk.register_item_to_map(MAP_DIR, ..., folder_idx=119)`，拿到返回值中的 **运行时整数 `GUN_RUNTIME_ITEM_ID`**（如 `10000037`）！

---

## 阶段四：使用 `sdk/script_sdk.py` 挂载「枪身弥漫能量粒子」3.0 世界脚本（Layer 2）

拿到新枪的 `GUN_RUNTIME_ITEM_ID` 后，立刻执行 [`examples/attach_gun_energy_particles.py`](./examples/attach_gun_energy_particles.py) 的流程：

1. **挑选官方实证循环粒子 ID**（详见 [`kb/ENERGY_PARTICLES_CHEATSHEET.md`](./kb/ENERGY_PARTICLES_CHEATSHEET.md) 或执行 `python kb/query_tool.py particle "能量" --loop-only`）：
   - **星枢青蓝能量风（推荐）**：`1019`（蓝色粒子循环）+ `1210`（蓝色光点循环）+ `1185`（电旋循环）
   - **虚空紫电暗能风**：`1000`（紫焰上升1循环）+ `1269`（引力黑洞循环）+ `1301`（雷电循环）
   - **圣辉炽金传奇风**：`1023`（金色光芒循环）+ `1020`（闪烁循环）+ `1042`（流火循环）
2. **多点分段分布沿枪身弥漫**（机匣核心 + 护木中段 + 枪管前段，小缩放不挡开镜）：
   ```python
   layers = [
       {"id": 1019, "offset": (0.0, 0.08, 0.28), "rot": (0.0, 0.0, 0.0), "scale": (0.42, 0.42, 0.42)},
       {"id": 1210, "offset": (0.0, 0.10, 0.52), "rot": (0.0, 0.0, 0.0), "scale": (0.35, 0.35, 0.35)},
       {"id": 1185, "offset": (0.0, 0.06, 0.16), "rot": (0.0, 0.0, 0.0), "scale": (0.26, 0.26, 0.26)},
   ]
   lua_code = script_sdk.generate_gun_energy_particle_lua(
       gun_item_id=GUN_RUNTIME_ITEM_ID,
       particle_layers=layers,
       gun_name="星枢量子·传奇脉冲步枪",
   )
   ```
3. **真引擎 `lua51.dll` 校验 + 4 文件原子挂载 + 回读验收**：
   ```python
   script_sdk.validate_lua_with_engine(lua_code)
   script_sdk.mount_world_script(
       MAP_DIR,
       cid="c771590000000000000009951",
       display_name="传奇枪身能量粒子控制器",
       lua_code=lua_code,
       owner_uin=OWNER_UIN,
   )
   script_sdk.verify_world_script_in_map(MAP_DIR, "c771590000000000000009951", "传奇枪身能量粒子控制器")
   ```

---

## 阶段五：交付前全量回读与实机测试验收清单

1. **二进制回读检查**：
   - 枪械 `.uprefab` 可解码、`desc.json -> dependIds` 覆盖全部 `s_*` 模型且不为空、`resourceList.data` 中枪械 `fSize` 与 `.script` `fSize` 与 `s_worldObject_edit` `fSize` 全部 100% 精确相等。
   - `allocatedids.json` 含新枪 `runtimeId`；`string/38_1.t` 含新枪中文名；`string/20_0.t` 含 `SCRIPT:<CID>?1`。
   - 地图目录内 **0 个 `.tmp` / `.bak` 残留文件**。
2. **进图测试指引**
   - 记录进图测试由谁执行。用户选择自行实测时，交付离线结果后由用户操作。进入玩法测试模式，从 **背包 → 道具 → 自定义** 取新实例，优先使用空快捷栏位，核对背包和快捷栏图标。
   - 切换到该枪械快捷栏 → 观察枪身表面与枪管沿线是否**自动涌现弥漫的循环能量粒子 + 3D 自发光晶粒**；切换至空手/其他道具时粒子是否干净熄灭。
   - 按任务范围核对站立、开镜、连射、普通换弹、空仓换弹和奔跑。测试换弹前准备对应的备弹。仅对观察到的客户端效果记录实测通过。
