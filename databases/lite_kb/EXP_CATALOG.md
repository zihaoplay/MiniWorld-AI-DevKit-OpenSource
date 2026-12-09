# MiniWorld 3.0 实战避坑经验总目录

总计收录：**32** 条实证避坑记录

- **`EXP_SCRIPT_4FILE_CLOSURE`** (script_closure / critical): 3.0 界面组件脚本必须完成四文件闭环（漏改 resourceList.data 会被引擎忽略并重置为模板）
- **`EXP_MINIBIN_INLINE_LIMIT_10`** (binary_protocol / critical): MiniBin 协议短内联编码上限严格是 0..10（不含 11），误写 0x5B/0x6B 会导致 .uprefab 被引擎拒绝并重建模板
- **`EXP_SCRIPT_NO_NONFUNC_FIELDS`** (lua_runtime / critical): 3.0 组件脚本返回表 Script 严禁挂非函数字段（除 propertys/openFnArgs），否则红字报错
- **`EXP_FAIRYGUI_ALPHA_INHERIT`** (ui_rendering / critical): FairyGUI 父节点 alpha 向下乘法继承，严禁用 alpha=1 节点当分组容器或把弹窗挂在半透明遮罩下
- **`EXP_LUA51_THREADWAIT_PCALL`** (lua_runtime / critical): 严禁将 self:ThreadWait 包裹在 pcall 中调用，否则触发 Lua 5.1 跨 C 边界无法挂起导致延时完全失效
- **`EXP_AI_TIMESLICE_COROUTINE`** (lua_runtime / high): 棋类/重计算 AI 必须用 0.1s 协程分批切片计算 + 落子前缓冲，消除掉帧与瞬移感
- **`EXP_UI_MODAL_BLOCK_CLICKS`** (ui_rendering / high): 棋盘中央提示横幅（如將軍!）禁止常驻显示，须用 DoTaskInTime 闪现自动消失并支持点击即关
- **`EXP_UI_LASTMOVE_ORIGIN_MARKER`** (ui_rendering / medium): 棋子移动后原起跳空位不要常驻大号发光框，仅高亮最新落子目标格
- **`EXP_MAP_OPEN_OVERWRITE_CHECK`** (script_closure / critical): 离线写盘前必须核查 GameApp.log 确认地图已退回大厅，防止内存旧态回写覆盖
- **`EXP_UPREFAB_OPENSHOWMOUSE`** (ui_rendering / high): 交互式全屏 UI 必须在 .uprefab 开启 enterGameShow=true 与 openShowMouse=true
- **`EXP_UI_BUTTON_TEXT_AND_FONT`** (ui_rendering / medium): UI 按钮文字独立成 type=3 标签、规避 heiti.ttf 缺字符号、动态位移元件必须同父容器
- **`EXP_UI_INVISIBLE_HITBOX`** (ui_rendering / high): 棋盘隐形点击热区须用 alpha=1（不可用 alpha=0）配 0_10212 白块连续编号
- **`EXP_CUSTOM_PIC_UPLOAD_1080P`** (custom_assets / high): 自研图片批量上传严禁超过 1080p，上传后从 resourceList.data 提取 s_* 并以 8_s_* 引用
- **`EXP_PIL_RGBA_ALPHA_OVERWRITE`** (custom_assets / medium): Pillow 在 RGBA 图片上画半透明高光会直接覆盖底层 alpha，必须用独立图层 alpha_composite
- **`EXP_MINITEX_CRUNCH_DECODE`** (binary_protocol / high): 提取迷你世界 .pkg / CloudAssets 纹理须用 unpack_unity_crunch + 垂直翻转 + .pkg 偏移从 16 起算
- **`EXP_ARCH_STAIR_SLAB_BITFIELDS`** (architecture_3d / high): 离线建筑摆放楼梯/半砖/门等复杂方块必须遵循实测位域规范，禁止猜方向码
- **`EXP_ARCH_REAL_TEX_PREVIEW`** (architecture_3d / medium): 离线造建筑先通过四大资产向量库看清真实方块贴图，再用真实贴图 3D 渲染器审图后写盘
- **`EXP_REAL_LUAJIT_SELF_TEST`** (lua_runtime / high): 所有 Lua 脚本写盘前必须在游戏真引擎 lua51.dll 上跑通全量静态校验与交互闭环测试
- **`EXP_POWERSHELL_QUOTING_SCRIPTS`** (binary_protocol / medium): Windows PowerShell 环境下避免 python -c 嵌套引号与 bash heredoc，优先写独立 .py 脚本
- **`EXP_CUSTOM_RES_DEPEND_UPREFAB`** (custom_assets / medium): 原位修改 .uprefab 时务必保留原 desc.json，防止丢失编辑器自动补齐的全部 8_s_* 云图依赖
- **`EXP_BLENDER_FBX_ANIMATED_MODEL`** (custom_assets / high): 迷你世界 3.0 带动作 3D 骨骼模型经 Blender Binary FBX 7.4 一次导入成功黄金规范
- **`EXP_MINIBIN_V2_SIGNED_AND_DOUBLE`** (binary_protocol / critical): MiniBinV2 全量协议铁律：全部 0xXC 单字节为有符号 int8(<=127)、0x2F 为 float64、resourceList 整数短编码上限为 10
- **`EXP_OFFLINE_CREATURE_5FILE_CLOSURE`** (binary_protocol / critical): 迷你世界 3.0 离线造自定义生物（r1_*）完整 5+1 文件闭环与 allocatedids.json 置换协议
- **`EXP_OFFLINE_GUN_5FILE_AND_3D_ANCHOR`** (binary_protocol / critical): 迷你世界 3.0 离线造自定义枪械（r2_*）5文件闭环与 Model.anchorMeshGroup 双模式 3D 组件挂载协议
- **`EXP_GUN_HOTBAR_SNAPSHOT_AND_V7_ANCHOR`** (binary_protocol / critical): 自定义枪械快捷栏旧实例会冻结在 roles/u<uin>.p，且 anchorMeshGroup 旋转缩放必须用 ver=7.0 + gunAnchorPoint=1014 + 无 canbesimple
- **`EXP_GUN_HANDLEVERSION2_AXES_AND_BONE_LAW`** (custom_assets / critical): 迷你世界 3.0 自定义 3D 枪械（handleversion=2）第一/三人称三轴正负号定律与 Blender FBX 挂点 (-90,0,180) 零误差装配铁律
- **`EXP_ITEM_ALL_TYPES_OFFLINE_SDK_LAW`** (binary_protocol / high): 迷你世界 3.0 自定义装备/投射物/工具/杂物全类型离线开发协议与 EquipEdit.parts 避坑铁律
- **`EXP_GUN_ADS_HOLLOW_SCOPE_AND_ZERO_SWAY_LAW`** (custom_assets / critical): 自研 3D 枪械开镜 adsOffset 符号铁律、全息镜中空透视铁律与零晃动/无致盲枪口焰配置
- **`EXP_GUN_MULTI_ANIM_SLOT_UNPACK_LAW`** (custom_assets / critical): 多骨骼动画 FBX 非确定性 1000..1003 动作槽位顺序解包铁律
- **`EXP_GUN_PISTOL_1H_POSE_AND_ADS_LAW`** (custom_assets / critical): 自研 3D 手枪专属单手姿势 (10221x)、缩放与开镜 adsOffset 像素级校准铁律
- **`EXP_GUN_OPTICAL_LENS_AND_SCOPEXPIC_CONTRACT`** (custom_assets / critical): 自研 3D 枪械双态光学镀膜子节点 (lens) 与定制开镜贴图 (scopeXPic) 及 679|17 审核规避
- **`EXP_STORE_UPLOAD_MEDIA_AND_TEXT_SPEC`** (store_publishing / high): 迷你世界资源中心商业化传图 (1280x640)、名称截断 (12字) 与敏感字避坑实证
