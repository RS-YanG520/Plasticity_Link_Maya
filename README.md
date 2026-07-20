# Plasticity Link Maya v1.0

Maya 2023+ 的 Plasticity CAD 桥接插件。通过 WebSocket 与 Plasticity 实时通信，支持模型双向传输、重构网格、UV、网格工具、Maya ↔ Blender 双向桥接，以及 Maya → Rhino 折痕管线。

## 安装

将整个 `Plasticity_Link_Maya` 文件夹放到 Maya scripts 目录：
```
D:\My Documents\maya\2023\zh_CN\scripts\Plasticity_Link_Maya\
```

## 启动

在 Maya Script Editor (Python) 中运行：

```python
from Plasticity_Link_Maya.reload import reload_plugin
reload_plugin()
```

会自动清除缓存、注册菜单，并打开可停靠面板。

---

## 标签页说明

### 主要
| 功能 | 说明 |
|---|---|
| 连接 / 断开 | 连接 Plasticity WebSocket 服务器 (localhost:8980) |
| 订阅全部 / 取消订阅 | 开启/关闭 Live Link 实时同步 |
| 刷新 | 从 Plasticity 拉取当前文件的所有模型 |
| 仅 Plasticity 中可见 / 仅选中 / 仅新对象 | 刷新过滤器 |
| 发送选中到 Plasticity | 将 Maya 选中的 mesh 推送到 Plasticity |
| 创建 Sub-D | 发送 cage 网格，Plasticity 自动细分 |
| 圆角 / 合并面片 / 精确插值边界 | SubD 选项 (对应 options bit 8/9/10) |
| Y轴朝上转Z轴朝上 | Maya Y-up → Plasticity Z-up 坐标转换 |
| 单位缩放 | Refresh 时对导入模型应用的缩放比例 |

### 重构网格
| 功能 | 说明 |
|---|---|
| 预设管理 | 保存/加载/删除重构网格参数预设 (JSON) |
| 密度 | 滑块 0.01~1.0，自动联动容差和角度 |
| 容差 / 角度 / 面片类型 | 基本重网格参数 |
| 高级设置 | 最小/最大宽度、边弦/边角/面平面/面角容差、仅凸多边形、匹配拓扑、相对包围盒 |
| 重构网格选中对象 | 发送 Refacet 请求到 Plasticity |

### 实用工具
| 功能 | 说明 |
|---|---|
| 选择 Plasticity 面组 / 边界边 | 面组选择工具 |
| 自动标记边界边 | 在面组分界处标记硬边 |
| 选择相邻倒角 | 面组选择自动扩展到边相邻面 |
| 按面组着色 | 按 Plasticity 面组分配颜色 |
| 折痕：在 Plasticity 边界添加折痕 | 标硬边 + polyCrease + 导出 JSON（支持手动选边） |
| 折痕：移除选中折痕 / 硬边 | 清除折痕数据 |
| 折痕：导出折痕数据 (JSON → Rhino) | 导出世界空间边位置 |

### UV 工具
| 功能 | 说明 |
|---|---|
| 自动展开 UV / 打包 UV 岛 / 松弛 UV | UV 操作 |
| 赋予 / 移除棋盘格纹理 | Checker 材质管理 |
| 选择无 UV 的对象 / 移除 UV / 移除材质 | UV 管理 |

### 网格工具
| 功能 | 说明 |
|---|---|
| 选择相似几何体 / 含多边形的网格 | 选择工具 |
| 合并 / 分离 / 合并非重叠网格 / 镜像 | 网格操作 |
| 删除历史 / 烘焙历史 | 历史清理 |
| 导入/导出 FBX / OBJ | 文件 I/O |
| **发送到 Blender** + 加 SubSurf | 导出 FBX 并触发 Blender 自动导入 |
| **打开 Blender** | 启动 Blender 程序 |

### 首选项
| 功能 | 说明 |
|---|---|
| 变换控制 | Plasticity 模式 / Maya 模式 |
| Blender 路径 | 选择 blender.exe（用于"打开 Blender"） |
| Blender 插件路径 | 选择 scripts/addons 文件夹（用于自动安装桥接插件） |
| 安装 Blender 桥接插件 | 自动复制 `Maya_to_blender/` 到 Blender addons 目录并启用 |

---

## Maya ↔ Blender 桥接

双向实时传输模型。

### 初始设置（一次性）
1. 首选项 → Blender 路径 → 选择 `blender.exe`
2. 首选项 → Blender 插件路径 → 选择 Blender 的 `scripts/addons` 文件夹
3. 首选项 → 安装 Blender 桥接插件

### Maya → Blender
- 选中模型 → 网格工具 → 发送到 Blender
- 勾选"加 SubSurf"则在 Blender 导入时自动套 Subdivision Surface 修改器
- Blender 需正在运行且插件已启用

### Blender → Maya
- Blender 侧边栏 (N键) → Maya Link → Send to Maya
- Maya 自动检测并导入，不应用修改器（导出 cage 原样）

### 双向工作流
```
Maya ──FBX──→ Blender (可选加 SubSurf)
Maya ←──FBX── Blender (cage 原样)
```

---

## 折痕工作流 (Maya → Rhino)

### Maya 侧
1. 选中 mesh → 实用工具 → 在 Plasticity 边界添加折痕（支持手动选边 F10）
2. 实用工具 → 导出折痕数据 → 查看 JSON 保存路径
3. 网格工具 → 导出 FBX

### Rhino 侧
4. 导入 FBX
5. `_RunPythonScript` → 选择 `rhino_apply_crease.py`
6. 选 JSON → 选 mesh → 查看匹配结果
7. `_ToSubD` → `_Crease`

---

## 兼容性

| Maya 版本 | 状态 |
|---|---|
| 2017 ~ 2022 | 理论兼容 (PySide2，未测试) |
| 2023 ~ 2024 | ✅ 测试通过 |
| 2025+ | 需修改: PySide2→PySide6, shiboken2→shiboken6 |

## 依赖

- Maya 2017+ (Maya 2023+ 测试通过)
- PySide2 (Maya 内置)
- Plasticity CAD (WebSocket 服务器)
- Blender 4.2+ (可选，用于桥接功能)
- 无需 pip 安装任何第三方库

## 文件结构

```
Plasticity_Link_Maya/
├── __init__.py              # 包标识、全局单例、禁用 .pyc
├── main.py                  # 菜单、初始化、Blender 文件监听
├── client.py                # WebSocket 客户端（二进制协议）
├── handler.py               # Maya 场景管理（创建/更新/删除 mesh）
├── operators.py             # 所有操作函数
├── ui.py                    # Qt 标签页 UI
├── preferences.py           # optionVar + JSON 持久化
├── reload.py                # 一键重载
├── rhino_apply_crease.py    # Rhino 折痕匹配脚本
├── Maya_to_blender/         # Blender 桥接插件
│   └── __init__.py
├── libs/websockets/         # 零依赖 WebSocket 库
└── README.md
```

## 故障排除

| 问题 | 解决 |
|---|---|
| ModuleNotFoundError | 确保文件夹在 Maya scripts 目录 |
| 连接失败 | 确保 Plasticity 正在运行，端口 8980 |
| 发送失败 stable_id=0 | 确保勾选"创建 Sub-D" |
| Blender 收不到模型 | 确保 Blender 运行且桥接插件已启用 |
| Blender→Maya 没反应 | 重载 Maya 确保文件监听已启动 |
| 旧代码残留 | 运行 `reload_plugin()` |
