# MiniWorld 3.0 AI DevKit (Open-Source Cross-Host Skill & Offline SDK)

> **面向 AI Coding Agent（Claude Code / Codex / OpenCode / Cursor / Antigravity）与开发者的迷你世界 3.0（v8.0 引擎）全栈离线辅助开发工具包 + 离线/多模态向量知识库 + 3D 枪械/商店资源自动化管线。**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10+-green.svg)](https://www.python.org/)
[![Agent Skill](https://img.shields.io/badge/Agent_Skill-SKILL.md_Ready-cyan.svg)](./SKILL.md)

---

## 核心特性

1. **完整离线二进制定制 SDK（`sdk/` + `tools/`）**
   - 内置 `MiniBinV2` 严格 `0..10` 内联编解码器、ZipCrypto 读写器与 8 份实机提取并脱敏的 `.uprefab` 协议模板；
   - 支持 **自定义 3D 枪械（默认 2 件套一体化枪体 [含 `d_mag1` 动骨弹匣] + 独立 `lens` 双态光学镀膜瞄镜，亦兼容 5 件套 DIY 拆件 + `scopeXPic` 定制准星 + 手枪单手 `10221x` 校轴 + 7 口径子弹 + 几何与截图像素级 ADS 校准 `calibrate_ads.py`）**、**4 类自定义道具**、**自定义 3D 生物**、**3.0 UI/世界 Lua `.script` 挂载闭环**、**离线 UI（`project.proj`）与原生 `m0` 地形施工/事务回读/窗口走查（`terrain_*.py`、`mw_terrain.py`、`mw_build_review.py`、`mw_game_window.py`、`player_pos_sdk.py`）**；
   - 内置 **批量资产与 FBX 工业化 QA 工具链（`mw_assets.py`、`mw_items.py`、`audit_fbx.py`、`surface_finish.py`、`curved_mesh.py`、`pack_collection.py` 离线 Three.js 四档展柜）**。
2. **六大混合向量知识库与索引数据库（`databases/`，开箱即带全部预构建索引与 `.bin` 向量库）**
   - **`api_kb`**：889 个原子知识块（579 API + 94 枚举 + 169 事件 + 指南），`2048` 维双向量（意图向量 + 全文向量）+ Okapi BM25 混合检索；
   - **`exp_kb`**：47 条实战深坑经验库（`MiniBinV2`、`FairyGUI alpha` 继承、默认 2 件套造枪架构、手枪动作槽、双态 `lens` 与空心环排查、原生地形掩码与事务施工、低面曲面法线精修、批量导入配对、商店审核规避等）；
   - **`lite_kb`**：零外部密钥、纯本地极速检索 API / 经验 / **2,609 条官方粒子 ID**；
   - **`asset_kbs`**：官方 **567 种生物 (`mob`) + 3,909 种道具 (`item`) + 2,063 张 UI 图片 (`ui`) + 3,414 种方块 (`block`)** 的 `2048` 维多模态向量库与结构化索引。
   - **离线友好**：未配置密钥时自动降级为 **本地 BM25 / 关键词离线检索**，零报错可用；填入用户自己的火山方舟 `ARK_API_KEY` 即可开启完整 **2048 维语义/图文检索**。
3. **跨宿主 Agent Skill 标准包装（`SKILL.md` + `tools/` + `agents/openai.yaml`）**
   - 一条命令安装至本机 `.codex` / `.agents` / `.claude` / `.gemini` 目录，任何 AI 宿主均可直接识别加载工具。

---

## 快速上手

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置向量检索密钥（可选，增强 2048 维向量检索）

本开源仓库 **不包含任何私有 API 密钥**。向量数据库 `.bin` 已全部预构建随库附带；如需在查询时实时编码您的提问文本或参考图，请自备火山方舟（Volcengine ARK，`doubao-embedding-vision-251215`）API Key，任选以下方式之一配置：

- **方式 A（推荐 · 环境变量）**：
  ```powershell
  $env:ARK_API_KEY = "your-ark-api-key"
  ```
- **方式 B（配置文件，已被 `.gitignore` 忽略）**：
  复制 [databases/kb_config.example.json](./databases/kb_config.example.json) 为 `databases/kb_config.json`，填入 `"ark_api_key"`。

> 若暂不配置 `ARK_API_KEY`，`query_kb.py` / `exp_kb.py` / `search_assets.py` / `query_blocks.py` / `tools/mw_cli.py kb` 均会自动启用纯本地 BM25 / 词法离线检索。

### 3. 安装为本机 AI 宿主技能（Codex / Claude Code / OpenCode / Antigravity）

```bash
python install_skills.py
```

### 4. 常用 CLI 工具自检与查询

```bash
# 环境与模板自检
python tools/mw_cli.py verify-env

# 离线/向量混合检索（未配 Key 时自动走纯离线 BM25，配 Key 后自动走双向量+BM25 RRF）
python databases/api_kb/query_kb.py "怎么给玩家屏幕弹一条提示消息" --top 4
python databases/exp_kb/exp_kb.py query "手枪 单手 动作 开镜" --top 3
python tools/mw_cli.py kb particle "能量 蓝" --loop-only --top 10

# 官方资产检索（生物 / 道具 / UI / 方块）
python databases/asset_kbs/search_assets.py item "狙击枪" --top 6
python databases/asset_kbs/query_blocks.py "白色大理石" --top 6

# 写盘前关图锁检查 & 地图资产扫描
python tools/mw_cli.py check-closed
python tools/mw_cli.py scan-map --map w12345678901234
```

---

## 目录结构

```text
MiniWorld-AI-DevKit-OpenSource/
├── SKILL.md                    # 跨宿主 AI Agent 技能总纲
├── agents/openai.yaml          # Codex 技能元数据
├── install_skills.py           # 多宿主一键安装脚本
├── tools/                      # mw_cli.py / mw_terrain.py / mw_build_review.py / mw_game_window.py / mw_assets.py / mw_items.py / calibrate_ads.py / mw_pkg_tool.py
├── sdk/                        # 核心离线编解码 SDK + 原生地形 7 模块 + player_pos_sdk + 8 份脱敏 .uprefab 模板
├── databases/                  # 脱敏完整向量库 (47条经验双2048维+889 API+4类资产) & BM25 索引
├── scripts/                    # Blender 5.2 3D枪械镀膜/曲面精修/FBX回读/准星/商店封面/离线展柜管线
├── assets/                     # 离线单文件 Three.js 四档展柜模板 (collection.html / collection.js)
└── references/                 # 15 份全套技术参考手册 (01~08 + 传奇粒子枪 + FBX规格 + 地形走查 + 曲面精修 + ADS标定 + 角色位置 + 成套工具)
```

---

## 免责与合规说明

- 本项目仅作迷你世界 3.0 UGC 地图/资源开发辅助研究与本地开发工作流自动化使用，**不包含任何游戏客户端二进制本体或受版权保护的游戏原始贴图素材**；
- `databases/` 中的脱敏向量与文本索引仅供开发者与 AI 代理检索 API/属性元数据之用；若需在本地提取官方图像缩略图配合可视化拼图矩阵，请先使用 `databases/asset_kbs/build_asset_kbs.py` 从您本机合法安装的客户端读取；
- 请勿将任何个人 `ark_api_key`、地图隐私存档号或个人身份信息提交至公共代码仓库。
