# 迷你世界 3.0 本地角色位置

做大型离线地图或验证远处地标时，可以把当前账号下次进图的位置提前设置在目标附近。空中验收点用 `--move-mode fly`，角色进入本地编辑模式后处于飞行状态。工具读写本地地图的 `roles/u<UIN>.p`。查询返回上一次存档的坐标与飞行状态。

## 命令

```powershell
$mw = '<SKILL>/tools/mw_cli.py'
python $mw get-player-pos --map 12345678901234
python $mw set-player-pos --map 12345678901234 --x 22 --y 115 --z 95 --move-mode fly --dry-run
python $mw set-player-pos --map 12345678901234 --x 22 --y 115 --z 95 --move-mode fly
python $mw set-player-pos --map 12345678901234 --x -1 --y 7 --z 243 --move-mode walk
```

- `--map` 支持地图号、带 `w` 的地图号或本地存档目录完整路径。只有一个本地角色存档时自动定位。多个角色存档时用 `--uin` 选人。若还没有该账号的存档，先正常进图并退出一次。
- XYZ 支持负坐标和 0.01 格精度，游戏小地图按整数格显示。Y 是角色脚底高度。选空中验收点时，要给角色留出净空。地面验收点应有可站立地面。
- `--move-mode fly` 启用飞行并清除上次存档的速度。`--move-mode walk` 关闭飞行，角色按地图规则落地。`--move-mode keep` 为默认值，沿用存档里的状态。三个坐标可以一同省略，只切换移动方式。
- `--dry-run` 回显前后坐标、移动方式和是否会变更，在实际写入前可先确认。写入需退回地图列表，且 `GameApp.log` 确认地图已释放。可用 `MINIWORLD_LAUNCHER_DIR` 指定启动器目录。写入后用「编辑模式」重进验证。玩法模式的权限或进图脚本可能会切换位置和移动方式。
- 备份默认放在地图父目录下的 `.miniworld-player-pos-backups`，可用 `--backup-dir` 指向地图外的其他目录。要恢复原设置，用同一工具写回 `previous_position` 和 `previous_move_mode`。

## 存档结构与验证方法

在当前实测的迷你世界 PC 1.61.0 本地开发 3.0 存档中，FlatBuffers 根表 `f[0]` 指向角色 Actor 表。Actor `f[0]` 是用于身份核对的 UIN，`f[1]` 是 `<iii` 内联 XYZ，每格对应 100 个存储单位。`f[6]` 的 `0x08` 位表示飞行。地面存档可能省略 `f[6]`，工具校验 vtable 属于该 Actor，然后用新 vtable 补入此字段，保留其他 Actor 字段的地址。`fly` 启用时清零 `f[2]` 的保存速度。验证新布局时应在独立地图重进，间隔采集至少两次高度，并在退出后读取角色档。
