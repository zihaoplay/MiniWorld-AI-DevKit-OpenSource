# 迷你世界 3.0 外部 3D 模型（FBX）导入与自研枪械/生物建模硬性规范

> 近景模型先执行[曲面精修与回读](./surface-finish.md)。保留有意棱角，但一般圆形与圆角应有连续高光、足够的真实轮廓分段。使用旧范例时复查着色方式、法线和 UV。分档造型需分辨主体。

> 本文基于迷你世界 3.0 客户端官方资源导入模块逆向与真机多轮验收沉淀，任何使用 Blender 5.2 生成 FBX 导入资源中心的任务必须严格遵守以下硬性红线。

---

## 一、客户端 FBX 导入硬指标（超限必被拒收或异常）

| 指标 | 硬性限制 / 推荐规范 | 说明 |
|---|---|---|
| **导出格式** | **Binary FBX**（推荐 `Blender 5.2` `bpy.ops.export_scene.fbx`） | 务必设置 `path_mode='COPY', embed_textures=True` 将贴图内嵌到 FBX |
| **三角面数上限** | 静态组件/配件 `<= 8,000`；骨骼主枪身/生物 `<= 15,000`（越精炼越流畅，传奇步枪主体 `3,500~8,000` 三角面质感极佳） | 禁止无脑高倍细分导致卡顿或导入失败 |
| **贴图分辨率** | `512x512` 或 `1024x1024`（PNG RGBA，2 的幂） | 严禁超过 `2048x2048`；优先合并 UV Atlas，减少材质槽数量（`<= 4` 个材质球） |
| **骨骼数量** | 枪械主干建议 `4~12` 根（如 `root`, `receiver`, `bolt`, `mag`, `trigger`, `energy_ring_1`, `energy_ring_2`）；生物 `<= 60` 根 | 导出时关闭多余叶骨 `add_leaf_bones=False` |
| **动作轨道（NLA / Actions）** | 每个动作命名清晰全小写英文：`idle`, `shoot`, `reload`, `sprint`（生物为 `idle`, `walk`, `run`, `attack`, `die`） | 导出时开启 `bake_anim=True, bake_anim_use_all_actions=True, bake_anim_use_nla_strips=False` |
| **缩放与朝向** | 导出前对所有 Mesh 与 Armature 执行 `Apply Rotation & Scale`；枪械主轴与 `gun_m416_legend/build_m416_body.py` 保持完全一致（枪口沿实证轴向对齐，避免进图歪斜 90°） | 务必参考 `blender_3d/gun_m416_legend/build_m416_body.py` 的坐标系 |

---

## 二、自研 3D 枪械的 4 条黄金设计铁律（实机血泪验证！）

1. **全息/红点瞄准镜必须 100% 物理镂空通孔**：
   - 迷你世界标准 PBR 材质对实体玻璃面片默认按不透明渲染！若在镜窗里建了实体透明玻璃 Quad，游戏内开镜会变成一堵**死白/死黑墙**直接挡住准星。
   - **正确做法**：参照 `blender_3d/gun_m416_legend/build_hollow_scope.py`，只建外护罩边框与极细中心发光十字/红点几何体，镜窗内部必须 100% 镂空通透！
2. **站立 `idle` 轨道严禁给枪身加呼吸晃动**：
   - 枪身/瞄具在 `idle` 动作下必须 **100% 静止不动**，避免玩家站立瞄准时感到不适；
   - 如果想让枪械拥有**传奇级动态能量表现**，把循环旋转/呼吸微动**只做在独立的能量环/浮游能量晶体骨骼（如 `energy_core`, `energy_shard_1..4`）上**，枪身主骨与瞄具保持纹丝不动！
3. **枪身自发光能量导轨 + 物理浮游能量微粒（与引擎粒子双层叠加）**：
   - 在枪身凹槽内嵌高饱和霓虹能量导轨（如青蓝 `#00F0FF` / 紫电 `#B04CFF` / 炽金 `#FFD447`），配合 `Emission` 贴图 + 独立能量晶体骨骼做高频微幅流转动画，再叠加引擎端 `Backpack:PlayShortCutItemParticle` 真实 GPU 粒子流，可呈现顶级传奇武器质感！
4. **默认「2 件套一体化枪体 + 独立镀膜瞄镜」vs 可选「5 件套模块化拆件」**：
   - **默认量产架构（强烈推荐，上传量少 60%）**：每把枪只导 **2 个 FBX** ——
     1. **`Gun_<Name>_Body.fbx`**：整合机匣、枪管、护木、**枪托、枪口装置**（100% 仅绑 `gun_body` 骨骼）、枪机（100% 仅绑 `bolt`）及 **内置动态弹匣**（弹匣顶点 **100% 严格仅绑 `d_mag1` 骨骼**，严禁与 `gun_body` 发生权重渗透；`reload` 动画直接在体内驱动 `d_mag1` 拔插甩换）。务必把导轨小倒角/圆柱分段控制好，确保合体总面数严格 **`<= 15,000`**（黄金区间 **`10,000~13,500`** 三角面）且合并为 `<= 4` 个 PBR 材质槽，只需预留 **`d_sight2`** 外部锚点。
     2. **`Att_<Name>_Scope_<Optic>.fbx`**：瞄准镜继续保持独立（含 `+Y` 朝向 `lens` 子节点），通过 `gun_sdk.build_2part_gun_uprefab(...)` / `make_v7_blender_anchor(..., "d_sight2", "part_scope")` 挂在 `d_sight2`，确保 `lens` + `Sight.templatemat` + `scopeXPic` 双态真开镜与倍镜跨枪混搭无损。
   - **可选 5 件套 DIY 模式**：仅当需要游戏内或离线自由替换消音器/扩容弹匣/战术枪托等组件时，再将枪口 (`d_muzzle`)、弹匣 (`d_mag1`)、枪托 (`d_stock`) 拆分为独立静态 FBX 并配合 `base_gun_v7.uprefab` + `gunAnchorPoint=1014` + 禁写 `canbesimple` 挂载。

---

## 三、Blender 5.2 无头命令行运行方式

本机 Blender 5.2 路径：`C:\Program Files\Blender Foundation\Blender 5.2\blender.exe`（若在其他路径可用 `where blender` 或查找 `Program Files\Blender Foundation`）：

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --python "<你的建模拟脚本.py>"
```
