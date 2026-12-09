# 迷你世界 3.0 UGC API 体系化原子知识库 V2 目录

- 原子知识块总数：**889** 块（零邻居语义稀释）
- 类型分布：主动调用API接口 `579` 块 ｜ 内置常量枚举定义 `94` 块 ｜ 被动触发器事件监听 `169` 块 ｜ 触发器事件分类目录 `10` 块 ｜ 专题开发指南 `14` 块 ｜ 模块接口总览目录 `19` 块 ｜ 实战脚本范例 `4` 块
- 向量架构：火山方舟 `doubao-embedding-vision-251215`（2048 维 **双向量**：纯意图向量 + 全文向量）+ Okapi BM25 混合重排

| 域编号 | 知识域名称 | 原子块数 | 涵盖模块 | 分卷文件 |
| :---: | :--- | :---: | :--- | :--- |
| `01` | 核心对象与生命周期 | 33 | `GameObject, GlobalFunc, DevFAQ, TriggerScript, ObjectGuide, Changelog, Script` | `01_核心对象与生命周期.md` |
| `02` | 玩家、角色与生物控制 | 175 | `Actor, Player, Monster, Buff` | `02_玩家、角色与生物控制.md` |
| `03` | 界面与图形渲染 | 100 | `CustomUI, Graphics` | `03_界面与图形渲染.md` |
| `04` | 世界、方块、区域与容器 | 149 | `Block, Area, WorldContainer, World` | `04_世界、方块、区域与容器.md` |
| `05` | 背包、道具与系统服务 | 90 | `Backpack, Mod, Timer, Chat, Item, ItemInstance` | `05_背包、道具与系统服务.md` |
| `06` | 数据持久化与排行榜 | 64 | `Data, Array, Table, Map, KVRankGuide, TableGuide` | `06_数据持久化与排行榜.md` |
| `07` | 内置枚举与触发器事件 | 274 | `Enums, TriggerEvent` | `07_内置枚举与触发器事件.md` |
| `08` | 3.0实战脚本架构范例 | 4 | `Patterns` | `08_3.0实战脚本架构范例.md` |
