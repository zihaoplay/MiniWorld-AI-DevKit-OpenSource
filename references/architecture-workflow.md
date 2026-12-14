# 建筑施工、实机走查和避坑

按 [方块状态指南](06_建筑方块数据结构完全指南.md) 选原生方块。下面的工具来自岚石城堡的修订和实机走查，可用于其他地图。输入坐标统一按世界 `X Y Z`。截图输入坐标单独按 Windows 游戏客户区左上角计像素。

## 实际踩过的坑

| 现象 | 处理和复验 |
| :--- | :--- |
| 鸟瞰房屋数量够，玩家走在长街上只看到空铺地 | 用行走模式从门口到转角、平台和室内。在玩家下一个可到达的位置安排有用途的近物件，例如靠路座位、卸货台、停靠车辆、灯和台阶。岚石在同一站位补拍前庭，用前景座凳、分货桌、中距篷车和远处喷泉对照。 |
| 连续长门洞里每格都略有错位，斜看时串成一排阴影。窗梃被横档切断 | 先统一前后内轮廓。让弧板集中在拱脚转折，连续坡段用同一截面。横档和竖梃分别落到前后两层。用剖切看实际厚度，再从正面、斜侧和洞内贴近检查，屋面也沿公共边找高差。 |
| 查验室的旧灯悬空，桌面比正常站姿视线还高 | 让吊杆接到梁或顶板。家具做成薄边和有接触的支脚，桌上物件要落在实际台面，正常眼高应能看见。近拍桌脚、灯座、架脚，也看相邻车辆的轮轴、车身和地面是否接实。 |
| 方块编号看起来对，半砖却表现成整块，栽植重载后变色或衰减 | 编码前对照实际目录的 `type`，例如深栗红木板 `211` 和它的薄板 `519` 是两种方块。用 `board` 先摆朝向与厚度样板。叶片检查方块家族及持久化字段，必要时在测试图里重载再回读。 |
| 离线找到通路，实机按直线却走到布市门柱上 | 自动通行检查给出两格净空、踏面与楼梯方向。实机按路线转弯再进门，登台时看站立标高是否变化，并核对两侧净空。角色存档用 `walk` 做步行，临时取高处机位才用 `fly`。 |
| 喷泉远处只剩浮着的一截，或前后截图朝向有偏差 | 先排查视距裁切。两版用同一站位、同一视距和对齐的视线取证，重载后重对朝向。调过画质或视距后复核还原原设置。客户端加载与菜单切换看当前帧，`F9` 隐藏界面时先确认 `Esc` 返回了哪一层，再点击按钮。 |
| 区域文件外观一样，换图后却打不开。实机退出后又多了区块 | 用当前目标图实测出的区域掩码封包。空区域无法证明掩码。读出并核对 `0x30` Zstd 与 `0x20` 裸 LZMA，后者按原声明长度解压再用于测试图。引擎可写入周边探索区块和时间戳，复验应核对施工范围的原生状态。 |
| 写盘后进图是旧版本，或者改到了用户在预备之后改过的内容 | 正常退出，再用 `GameApp.log` 闭图校验。三方合并要对照旧设计、新设计和实际地形，只在设计变化的格位写入。工作包仍要过当前源哈希。发现重叠编辑时先回读具体方块并对齐版本。备份和事务记录放在地图外，角色和资源存档通过各自的工具处理。 |

## 可复用入口

| 工具 | 用途 |
| :--- | :--- |
| [`mw_build_review.py`](../tools/mw_build_review.py) | 制作异形块姿态样板，输出贴图斜视预览或精确坐标剖切，检查设计体素与原生地形里的台阶和通路 |
| [`mw_terrain.py`](../tools/mw_terrain.py) | 读取区域压缩和方块属性，按世界坐标比对，三方合并、烘焙光照和预备施工档，适配隔离图区域掩码，带外部备份写入并逐格回读 |
| [`mw_game_window.py`](../tools/mw_game_window.py) | 找到 Windows 迷你世界窗口，截取游戏客户区，回放行走和转头。支持输入前校验当前地图号和界面颜色 |
| [`mw_cli.py`](../tools/mw_cli.py) | 查存档角色位置，设取景站位和 `walk`、`fly`，也可单独检查闭图状态 |

地形工具用 NumPy 和 zstandard。渲染用 Pillow，贴图斜视另用 ModernGL 和可用的 OpenGL 3.3。窗口工具需 Windows 桌面和 Pillow。使用自己的方块目录 JSON，包含 `id`、`type`、`light`、`fullCube` 等字段。以 `--textures` 指定目录 JSON 中 `topTex`、`sideTex` 贴图路径的根目录。缺少贴图时用目录色预览。未覆盖的异形块用格位代替，工具会报告这些格位。部分透明、四分之一厚度、楼梯自动转角和装饰方块外形以客户端为准。

离线知识库可搜索 `玩家眼高`、`窗梃`、`区域掩码` 或 `视距裁切`。PowerShell 5.1 抓取中文输出出现乱码时，可先设置 `[Console]::OutputEncoding = [Text.UTF8Encoding]::new()`，再用 `python -X utf8` 运行。

## 从样板到地形预备档

在 PowerShell 中将 `$suite` 指向当前这份技能包。`$map` 是明确指定的正式地图，`$qaMap` 是编辑器建出的独立本地测试图。`$catalog` 和 `$textures` 指向现有目录 JSON 与贴图根目录。建议将 `$work` 设在地图目录外。

```powershell
$terrain = Join-Path $suite 'tools/mw_terrain.py'
$review = Join-Path $suite 'tools/mw_build_review.py'
$window = Join-Path $suite 'tools/mw_game_window.py'
$pos = Join-Path $suite 'tools/mw_cli.py'

# 各方向样板，产出 before.npz、after.npz 和样板世界坐标
python $review board --catalog $catalog --origin 20 8 20 --block 171010 --block 1253 --block 519 --block 166 --backing 412 --output "$work/board"

# 分区格式和施工位的方块状态
python $terrain inspect --map $map
python $terrain inspect --map $map --bounds -20 6 232 20 47 234 --catalog $catalog

# 用原生地图出断面和贴图斜视，也可改用 --volume 指向设计 NPZ
python $review section --map $map --bounds -20 6 232 20 47 234 --axis z --at 233.5 --catalog $catalog --output "$work/gate.png"
python $review preview --map $map --bounds 5 6 137 31 14 153 --catalog $catalog --textures $textures --output "$work/cart.png"
python $review routes --map $map --bounds -25 5 135 10 13 155 --start -9 7 148 --to -17 8 148 --catalog $catalog
```

`stage-build` 接收设计工具导出的 `blocks` 和 `palette`。`blocks` 是 `(Y,Z,X)` 的整数索引数组，调色板是 JSON 文本，索引 `0` 是作者未接管的格位，`1` 是显式空气。前后体素用同一范围，原点按 `X Y Z` 随 NPZ 保存或由 `--origin` 提供。旧设计有方块、新设计索引回到 `0` 时，用 `--foundation` 提供建造前的原生地形快照，避免把原来的地面当作空气。`--flat` 只用于已核实地表在 Y=6 的对应平坦草地预设。

```powershell
python $terrain stage-build --map $map --before $beforeNpz --after $afterNpz --origin $originX $originY $originZ --catalog $catalog --stage "$work/build"

# 先从正式图种入基线，再用已预备的分区覆盖测试图中相应区域。
python $terrain stage-fixture --source $map --fixture $qaMap --stage "$work/qa-base"
python $terrain install --map $qaMap --stage "$work/qa-base"
python $terrain stage-fixture --source "$work/build" --fixture $qaMap --stage "$work/qa-build"
python $terrain install --map $qaMap --stage "$work/qa-build"
```

先在游戏里建档、生成区块，再退出测试图。`stage-fixture` 写进预备包，`install` 只交付到该包指明的目标目录。它的范围是源包中选定的地形区域。用干净的测试图可避免先前测试留在其他区块的物件。含脚本、实体或自定义资源的体验需用有相应资源的合法副本再测。

## 取景、复验和写回

```powershell
python $pos set-player-pos --map $qaMap --x $x --y $y --z $z --move-mode walk --dry-run
python $pos set-player-pos --map $qaMap --x $x --y $y --z $z --move-mode walk

# 手动进测试图核对地图卡片后再取景，$qaId 为卡片里的纯数字 ID。
python $window windows
python $window capture --pid $gamePid --expect-map $qaId --output "$work/before-walk.png"
python $window run --pid $gamePid --expect-map $qaId --output "$work/after-walk.png" hold:W,1.4 wait:1
```

窗口工具以当前可见的 `minigameapp.exe` 客户区为准。需要主动把游戏调到前台时用 `--activate`。`look:DX,DY` 是鼠标像素增量；重进图后看截图再对齐。`expect-color:X,Y,R,G,B,容差` 可放在点击前核对刚看到的界面。进图、退图和设置切换建议分段确认，切换地图时 `--expect-map` 会拦截后续输入。正常退出后再回读。

```powershell
# QA 地形在客户端正常退出以后，逐格核对施工区块中的原生状态。
python $terrain verify --map $qaMap --stage "$work/build"

# 在正式图关闭并确认目标后才写回，备份在地图目录外。
python $terrain install --map $map --stage "$work/build" --backup-dir "$work/backups"
python $terrain verify --map $map --stage "$work/build"
```

本机自动定位不到 `GameApp.log` 时，可用 `--log` 指定日志文件，或用 `MINIWORLD_LAUNCHER_DIR` 指定启动器目录。写入因中断留下事务时，关图后可用 `mw_terrain.py recover --map ...` 复原。哈希报冲突时先回读现场保存的分区。`verify` 会比对区域掩码解码后的方块和属性，能用于引擎重载之后。提交记录附原生回读、步行路线和实机照片。工程没有进入客户端复看时，按已有的离线证据记录进度，保留实机复验项。
