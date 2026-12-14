# 自研枪械与瞄具的 ADS 几何校准

## 在模型上标明瞄准线

- `ADS_Grip` 放在导出的实际握持原点，局部上轴与握持坐标一致。`ADS_Rear` 和 `ADS_Front` 放在实际瞄准点上。铁瞄取后照门的开口中心和前准星的有效瞄点，光学镜取近端和远端的光轴中心。挂载点负责装配，饰件外沿和模型包围盒不参与定标。
- 将标记随对应枪身骨或瞄具组件一起变换。换镜、调镜座角度或更换握持姿势后，用装配后的坐标复查。取稳定 ADS 帧，并把枪身、瞄具和可能遮挡光轴的装饰放在同一检查集合中。
- 先按眼距建立眼点和光轴，再沿光轴检查窗口和前景净空。有实体前准星时指定其独立零件为允许的终点。客户端在 ADS 时会切换材质的透明镜片可以单独排除，实体遮挡保留在检查中。

```powershell
blender --background GUN.blend --python-exit-code 4 --python "<SKILL>/scripts/check_ads_geometry.py" -- --collection "Gun assembly" --eye-relief 0.12 --frame 1
```

`0.12` 是示例眼距，按模型单位和实际镜窗选择。前准星为实体时增加 `--terminal-surface "Front bead"`。检测报告给出握持坐标中的两点、方向、眼点和最先碰到的网格。需要对齐 Blender 内指定的第一人称透视相机时增加 `--camera "ADS Preview"`。报告给出绕握持点的旋转与随后的世界平移，以及两个基准点的投影。预览相机的解用来校验结构和姿态，游戏内平移按当前引擎的响应标定。

## 用同一把枪的画面测出偏移响应

先选定 ADS 倍率、合适的眼距和 `adsOffset.z`。取同一画幅、倍率、武器与镜具版本、手持动作状态的原图，等后坐和进入 ADS 的插值结束。记录游戏十字准星中心或当前光学中心和明确的模型瞄点。屏幕像素从左上起算，Y 向下。

单轴修订用两次只改变该轴的实测。整枪或换镜定标用一张基线，再各取一次只改 X、只改 Y 的画面。把实际偏移和像素坐标写入 JSON，填整张截图的像素尺寸。下面是一次 Y 轴拟合的输入示例。

```json
{
  "viewport_px": [1920, 1080],
  "target_px": [960, 540],
  "samples": [
    {"offset": [-1, 2, -3], "front_px": [960, 508]},
    {"offset": [-1, 1.5, -3], "front_px": [960, 528]}
  ]
}
```

```powershell
python "<SKILL>/tools/calibrate_ads.py" fit ADS_PROBES.json --axes y
python "<SKILL>/tools/calibrate_ads.py" fit ADS_XY_PROBES.json --axes xy
```

求解使用本模型的实测位移，双轴模式也计算 X/Y 的联动。每张图可再记录 `rear_px` 来预测后照门或近端镜孔的位置。若两点经过平移仍指向屏幕不同位置，先用几何报告校正光轴角度或镜座姿态，再标定平移。沿用单轴拟合时只写该轴。本次求解超出实测区间会在报告中标明，最终位置以修订后的开镜画面测量。

## 回读与最终画面

通过 `validate-gun-bindings --ads-offset X Y Z` 回读实际写入值。目标道具应从背包取新实例，以免沿用旧快捷栏配置。最终截图 JSON 包含 `viewport_px`、`target_px`、`front_px`，有双参照时加 `rear_px`。按任务的像素容差运行 `calibrate_ads.py verify FINAL_CAPTURE.json --tolerance-px 2`。开镜贴图和实物镜窗同时可见时，另核对贴图中心与镜窗的光轴中心。

几何、离线绑定和客户端画面分别记录。用户自行测试时，把当前已通过的项目和需要确认的开镜画面交给用户。
