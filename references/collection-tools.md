# 成套资源工具

本页路径相对技能根目录。PowerShell 下用当前技能的绝对路径设置 `$suite`，再设置 `$cli = Join-Path $suite 'tools/mw_cli.py'`。用本机实际 Blender 可执行文件设置 `$blender`，用目标地图号或副本目录设置 `$map`。所有报告和备份均放在地图外。命令成功返回 0，失败先看错误或报告，避免继续发布。

## 先查踩坑记录

| 现象 | 处理和证据 |
| --- | --- |
| 开镜只有空心环 | 先读[实际漏检案例](./07_双态光学镀膜lens与开镜准星scopeXPic实战规范.md)。单测中心净空会让空窗通过。常显标记要验证中心命中父网格、周边留白和正面颜色。只在开镜显示的 UI 需要客户端实测。 |
| 新 FBX 已导入却报缺少 11 | 资源表顶层 Type 与 meta.dependInfo 内的 resType 分开读。此次静态外观依赖只有 20 和 31。不要用固定数字组或固定数量代替语义检查。 |
| 导入后 PNG 暴增 | 匹配和打包跳过 .fbm 中由编辑器解出的内嵌图。音效按 Type 6 查，图标按 5 查，模型按 16 查。 |
| 动作对不上 | 每款保留唯一的源动作名。一个实际批次有 32 个模型、160 段动作，8 个模型发生缓存时间并列。缺少独立证据时保留失败状态。 |
| 共享外观修改后仍是旧款 | 对照道具 ID、模型引用、完整依赖和版本，再从背包取新实例放入空位。保留已有物品。不要用初版副本覆盖新导入和玩家数据。 |
| 模型花纹闪烁或细件悬空 | 查重面、退化面，检查正反面、端面和动作。实际出现过 7 款初版的装饰重面。视觉相交仍需看图。 |
| 补导后配套或声音漏项 | 单独匹配每一批，核对成员的关联编号和每组引用总数。声音检查属性中的 Type 6 引用，不能只数 desc.json 的依赖。 |

可运行 `python $cli kb exp "空心环" --top 2`。切换关键词为 `静态模型 resType`、`fbm`、`五动作`、`旧模型`、`重面`、`补导` 可查其余记录。

## 制作道具外观、图标和音效

默认先看[曲面精修、连续 UV 和剪影复审](./surface-finish.md)。加载旧工程后应检查平滑法线是否真的随 FBX 和展柜数据交付。

- 普通 Python 3.10+。图像用 Pillow，材质还用 NumPy。音效用 NumPy、SciPy、SoundFile。可选工具缺依赖时只影响对应命令。在新输出目录运行，已有输出可能被覆盖。
- `scripts/cosmetic_mesh.py` 供 Blender Python 导入。支持面板、嵌边、镂空环、宝石、曲线、花瓣、齿轮、四档装饰符号、16 格 UV 图集和 FBX 导出。局部形状单位为毫米，沿纵向、高度、侧向输入，自动转 Blender 米。图集槽号为 0 至 15。该库不创建整套造型，主题和动画由项目决定。
- `scripts/asset_studio.py` 提供 `studio(samples)` 和 `snap(...)`，在单独 Blender 进程内使用。图标工具按输入顺序每四张循环配色，可用 `--tier` 指定固定档位。仅导入 PNG 子目录，sheet.png 是预览。
- 音效工具有 8 套音色、4 档和 S/E/R 三类反馈。只导入 OGG 子目录，preview.wav 供试听。默认生成全套，示例只生成两套。峰值通过后还要试听音色、音量和叠放。

```powershell
python "$suite/scripts/make_atlas.py" --id Star --out atlas --colors 304050 8598FF EEC89E 86EDED D92452 --pattern 2 --tier 4 --ink
python "$suite/scripts/collection_icons.py" renders/a.png renders/b.png --out icons --angle -20
python "$suite/scripts/synth_cues.py" --prefix Nova --voices 1 2 --out music
```

从 Blender 脚本导入技能的 scripts 目录后，下面的示例生成一个常显装饰徽章。先使用空场景。

```python
from pathlib import Path
from cosmetic_mesh import add_glyph, material, geo, export_fbx
from curved_mesh import Precision
g = Precision(quality=1.0)
g.ring(0, 0, 0, 29, 25, 3, 2, "f", 36, b=.5)
add_glyph(g, 0, 0, -1.8, tier=4)
obj = geo(g, "Star", material("Star", Path("atlas").resolve()))
export_fbx("Star.fbx", [obj])
```

## 模型回读

```powershell
& $blender -b --factory-startup --python-exit-code 1 -P "$suite/scripts/audit_fbx.py" -- Star.fbx --out proof --textures atlas --marker 0 0 0.024 0.0215 --min-clear 90 --views --viewer --check-smooth
```

- 一次接受多个文件或目录，目录只读第一层 FBX。脚本会清空后台场景并导入临时副本，避免污染原目录。输出 fbx-report.json。默认按 Binary 7.4、4 张 1024 贴图、材质上限 4、三角面上限 15000 检查。按项目指定 `--embedded`、`--pixels`、`--materials`、`--max-triangles`。`--textures` 与源图逐字节比较。`--rigid` 检查单权重，`--strip-prefix` 去掉动作短名前缀，`--require` 指定需要存在的短名。
- `--lens` 检查同名子网格父级和材质槽。`--marker X Z RX RZ` 从 +Y 观察，按模型世界坐标的米制中心与椭圆半径采样。它要求中心命中常显网格且避开 lens，`--min-clear` 是视窗最低通透百分比。示例仅用于上方徽章。仅靠动态 UI 的模型不用这个测试。旧版空环应在常显测试中失败。采样无法证明颜色、图案内容、遮挡顺序或游戏效果，需检查 `--views` 的正面图和实机。
- `--viewer` 导出离线展柜的 .dat。限单材质、至多一套骨架、单权重、每面同一组、0 至 1 UV、坐标绝对值约 1 米以内。展柜按 30 帧播放。静态模型可用，动作名以 idle 等短名传递。

## 素材清单、打包和导入

```powershell
python $cli audit-assets --dir IMPORT --icons 200 512 --audio --unique --report audit.json --zip media.zip
python $cli match-imports --map $map --dir IMPORT --manifest audit.json --report imports.json
python $cli map-clips --map $map --manifest collection.json --report clips.json
python $cli check-items --map $map --record installed.json --clips clips.json --csv ids.csv --report checked.json
```

1. `audit-assets` 读取 FBX 文件头、PNG 像素及 OGG 解码波形。三个可选严格检查分别限制图标、44.1 kHz 单声道与四倍采样估算峰值、禁止重复内容。含有意复用时省略 `--unique`。可用 `--manifest` 验证已有文件摘要。ZIP 写入 IMPORT/ 后复验 CRC 及 SHA-256。完整 FBX 验收另用 Blender。
2. `match-imports` 使用名称、扩展名、类型、来源 MD5 与真实登记状态。可传 `--aliases`，JSON 形如 `{"models/Star.fbx":["Star_Export"]}`。清单支持 files_sha256 或元素含 body、icon、sha256 数组的配对列表。未匹配和多解都返回失败。即使唯一名称命中，也要检查版本，尤其是同名重导。缺项只补导缺项，不生成任何新 ID。
3. `map-clips` 读取 `{"skins":{"A1":{"files":{"body":"A1.fbx"},"source_actions":{"idle":"a1_idle","spin":"a1_spin"}}}}`。填写每个模型全部动作，files.body 也可填真实编号。工具复用本地 MiniRes 读取器，在近期窗口内按完整名或带分隔符的后缀筛选。并列时间仅在本机 Windows 能读取 USN 且顺序证据一致时通过。缓存不全、过大、移动过或读不出时，不要硬填槽位。可以用 `--cache` 指定实际导入缓存目录。
4. `check-items` 支持装配记录的 items 数组或独立列表。每项必填 rid，按需加 name、runtime、size、copyid、files、energy、code、slots 和 expect。files 的可用键有 body、frame、frame2、icon、mark、shot、equip、renew、renew_empty，值均为实际媒体编号。expect 形如 `{"ItemEdit.customicon":true}`。传 `--clips` 时用 code 关联对应模型。顶层 links 可指定每个关联道具的预期引用数。未提供预期值的字段只做可识别的结构检查。不会证明游戏内效果。单件仍可用原有 validate-gun-bindings。

## 新增与修订

写入必须在授权范围内。先核对关图锁、地图号、原记录及备份空间。所有地图备份位于地图外。SDK 按副本注册、闭环回读、原图版本检查、逐文件原子写入的顺序执行，资源表最后写。故障会尝试恢复本批已改且仍匹配摘要的文件。游戏重新打开、文件发生外部变化或进程中断时，保留备份并先检查实际差异。

- 首次新增可将技能 tools 目录放到 Python 搜索路径，调用 `from mw_items import install_batch`。调用 `install_batch(map_dir, records, backup_dir)` 在副本上注册，返回备份、stage 路径和编号。records 为本地图 SDK 已构造的记录列表，按被引用者在前的顺序排列，每项含 rid、name、uprefab_bin、uprefab_desc、icon_png_bytes 和 folder_idx。每次从最新地图生成副本。确认要提交本次新增时传 `apply=True`。遇到已占用编号会拒绝覆盖。保留返回的 record.json。
- 修订已有静态外观用 `replace-models`。计划文件为 `{"map":"地图号","changes":[{"rid":"现有道具编号","old":"旧模型编号","new":"新模型编号"}]}`。占位文字换成资源表中的真实编号。每行只允许唯一的旧引用。工具仅接受有静态元数据和依赖的模型，不会替换动画主体。先预演，核对变更范围。实际应用需要明确的 `--apply` 和 `--backup-dir`。对照应用报告把项目装配记录的模型编号和 size 同步到新版本，保留历史记录。已导入的资源无需再导入。新实例实机验收前保持 client_test 为 pending。

```powershell
python $cli replace-models --map $map --plan change.json --report preview.json
# 仅在本批写入已获授权、预演通过且地图已关闭时执行
python $cli replace-models --map $map --plan change.json --apply --backup-dir backups --report changed.json
```

## 四档离线展柜

`python "$suite/scripts/pack_collection.py" gallery.json --modules node_modules --out gallery.html` 使用本地 three 和 esbuild 构建单文件展柜。可用 `--esbuild` 指定可执行文件。保留 three 的许可。清单以所在目录为根，图片和音频需在其内，生成后对嵌入内容做回读。浏览器可离线打开，检查旋转、缩放、四档对照、连听、窄屏布局和网络请求。

- 顶层填写 title、mesh、groups。mesh 按模型键索引，各条指定 shape 的 .dat 路径和 base、rough、metal、glow 四张图的相对路径。可选附属模型 offset 为三个数值。重复素材可共用键。
- groups 中每组有 name 和 tiers，另可填写 type、en。tiers 按顺序恰好四项。每项至少填 `{"id":"Star","name":"星光","pic":"proof/Star_hero.png","audio":{"S":"s.ogg","E":"e.ogg","R":"r.ogg"}}`。可选字段为 extra 附属模型键、tier、voice、note、color 六位 RGB。动态动作依赖对应短名，静态预览只展示模型和声音。
