# 低面数下的曲面精修与跨端检查

适用于玩具外壳、杯口、金属环、圆头、球面、糖霜、软管和手持近景道具。默认让圆弧读成圆弧。冰晶棱面、折纸、齿轮、徽章尖角及用户明确要求的低多边形风格按设计保留。

## 先判定棱角来自哪里

| 观察到的现象 | 检查 | 做法 |
| --- | --- | --- |
| 黑色剪影也像多边形 | 查看端面和最接近玩家距离的轮廓 | 增加大圆的周向分段、球体纬线，修顺把手转弯路径。装饰小件按面积减面 |
| 外轮廓尚好，反光像一排亮暗砖块 | 让一块大软光扫过，检查面平滑、锐边和角点法线 | 曲面共享法线，折线显式切开。过渡法线在三角化前按拐角及主面面积计算 |
| 高光连续，底色仍有一条条竖纹 | 临时切成纯色与正常贴图对照 | 圆柱、漆面和木纹沿同一片表面连续取样。避免每个四边面都重铺一整张明暗渐变 |
| Blender 好看，导出或展柜重新变硬 | 新场景回读 FBX，检查自定义法线与数据流 | 读角点法线，使用逆转置矩阵转换后归一化。非索引三角面不能用逐面重算法线的方式代替已有法线 |

平滑着色改变光照插值。外轮廓由真实顶点决定。高模烘焙的切线空间法线贴图适合纹章、细褶和浅刻痕，需目标材质明确支持并正确使用非彩色纹理。它不能修复多边形剪影。本套工具走真实轮廓、角点法线和连续 UV，四张纹理分别是底色、金属度、粗糙度和自发光。

## 分配面数

- 先定实际观看距离、屏幕投影大小和细分预算。优先最大外圈、球面两极、弯管外弧、轮缘与手柄边界。导出对象分别统计三角面。静态单件遵守 8000 上限，活动主体遵守 15000 上限，项目另有更低限制时按项目执行。给三角化与返工预留余量。
- 估算圆的最大轮廓偏差可用 `e = R × (1 - cos(π/N))`。半径 R 和误差 e 同单位，可同用像素。用 `surface_finish.circle_segments(R, e)` 估算分段，达到自设上限后仍要复核实际误差。圆柱要照顾端面，球体还需调整纬线。杯口细金边与杯身使用相容的相位、半径和分段，避免相交露齿。
- 平整面板、字牌、切面晶体保留硬边。大平面与窄倒角之间使用面积或角度权重保护平面。硬边顶点分裂时同步传递 UV、颜色、权重和骨骼。不要为改善圆角全局套细分，也不要跨物件按位置无条件焊点。
- 同一套皮肤先做一个有圆口、倒角、清晰材质交界的代表样本。用原始平面版、同面数法线版、正式重建版在同角度和灯光下对照。只改法线的对照要核对三角面坐标保持不变。观察轮廓、高光、UV 接缝和文字。样本通过后再扩展。

## 用法

普通 Python 在外部输出目录运行 `make_atlas.py` 生成材质，Blender 无头脚本在导入本技能的 scripts 目录后可以使用以下示例。

```python
from pathlib import Path
from curved_mesh import Precision, fit_budget
from cosmetic_mesh import geo, material, export_fbx

def make_shape(q):
    g = Precision(q)
    g.turn(0, 0, [(-38, 31), (-35, 38), (37, 40), (41, 38)], [2, 2, 4], 't', 18)
    g.ball(0, 44, 0, 25, 17, 25, 6)
    g.box(0, 0, 41, 20, 39, 4, 3, c=5, b=1)
    return g

shape = fit_budget(make_shape, 5800)
obj = geo(shape, "Demo", material("Demo", Path("atlas").resolve()))
export_fbx("Demo.fbx", [obj])
```

- `curved_mesh.Precision` 继承 `Shape`。形状使用毫米。相连的旋转体和弯管按半径选分段，圆角矩形使用匹配的轮廓环。可用 `ball`、`loft`、`turn`、`disc`、`ring`、`wire`、`box`、`gem` 等。少边棱柱与宝石按切面保留。`fit_budget` 多次调用纯造型函数，构造器里不应创建 Blender 对象或写文件。最终仍要量测 FBX。
- 已有模型可先在独立副本上调用 `surface_finish.shade_object(ob, crease=54)`。它会拆分显式锐边和超过阈值的边，并三角化。对带形态键、多个对象共用同一 mesh 或已有特殊自定义法线的资产先单独评估。对开口面、双面薄片检查原法线方向。阈值要按材质与分段选择，54° 是起点。需要保留艺术家法线时跳过重算。
- 背景运行 `blender -b --factory-startup --python-exit-code 1 -P "<SKILL>/scripts/audit_fbx.py" -- Demo.fbx --out proof --textures atlas --max-triangles 5800 --check-smooth --views --viewer`。检查 fbx-report.json 中的 shading、varying_faces、continuous_curved_edges 和 split_normals_on_shared_curves。严格模式用于有连续曲面的成品，纯切面模型可只看报告。孤立的面可能不构成共享边，数值通过后仍看同机位渲染。
- `--viewer` 的 .dat 在原有 parts 与 tracks 之外保存 normals，每个角点三个有符号 16 位归一化分量。新展柜直接使用该流。缺少 normals 的旧文件只做兼容显示，重新从 FBX 生成数据后再验收。用已有图集组合的展柜要重新打包图、模型与缩略图。FBX 回读通过不代表游戏导入器一定保留这些法线，实机近景仍要单独检查。
- 同一工程改模型后，关联物、共用组件、图标、展示图、展柜、压缩包与哈希清单一起更新。已导入的旧云端资源不会因替换本地 FBX 自动变化。未确认目标地图时不要写盘。

## 系列差异

批量系列用正侧面透明渲染做轮廓检查。先遮掉颜色，再核对主体比例、负空间、侧面标志性结构、活动件和轮廓转折。不同家族按各自主题设计主体和运动方式，避免复用同一主体只替换头尾装饰。皮肤升级保留家族特征，同时给出真实结构、动件或轮廓差异。

`python "<SKILL>/scripts/shape_review.py" shapes.json --out review` 要求输入结构如 `{"groups":{"A":{"A1":"a1.png","A2":"a2.png"},"B":{"B1":"b1.png"}},"reference":{"old":"old.png"}}`。输出 silhouettes.png 与 silhouette_review.json。参考图需同朝向、同镜头规则、透明且未裁切。重合率用于查找值得复审的样本，不能代替美术判断。

可查 [Blender 着色方式](https://docs.blender.org/manual/en/latest/scene_layout/object/editing/shading.html) 和 [Three.js 几何属性](https://threejs.org/docs/pages/BufferGeometry.html#method:computeVertexNormals)。
