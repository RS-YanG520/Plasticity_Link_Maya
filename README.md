# Plasticity Link Maya v1.0

Maya 2023+ 的 Plasticity CAD 桥接插件。通过 WebSocket 与 Plasticity 实时通信，支持模型双向传输、重构网格、UV、网格工具，以及 Maya → Rhino 折痕管线。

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
| 仅 Plasticity 中可见 | 刷新时只拉可见对象 |
| 仅选中对象 | 刷新时只拉选中的 Plasticity 对象 |
| 仅新对象 | 刷新时只拉新创建的对象 |
| 发送选中到 Plasticity | 将 Maya 选中的 mesh 推送到 Plasticity |
| 创建 Sub-D | 发送 cage 网格，Plasticity 自动细分 |
| 圆角 | SubD 边界圆滑处理 (options bit 8) |
| 合并面片 | SubD 时合并共面面片 (bit 9) |
| 精确插值边界 | SubD 时保持边界精确 (bit 10) |
| Y轴朝上转Z轴朝上 | Maya Y-up → Plasticity Z-up 坐标转换 |
| 单位缩放 | Refresh 时对导入模型应用的缩放比例 |

### 重构网格
| 功能 | 说明 |
|---|---|
| 预设管理 | 保存/加载/删除重构网格参数预设 (JSON) |
| 密度 | 滑块 0.01~1.0，控制网格精度，自动联动容差和角度 |
| 容差 / 角度 | 曲线和弦容差参数 |
| 面片类型 | 三角面 / 四边面 / 多边形 |
| 高级设置 | 最小/最大宽度、边弦容差、边角度容差、面平面容差、面角度容差、仅凸多边形、匹配拓扑、相对包围盒 |
| 重构网格选中对象 | 发送 Refacet 请求到 Plasticity |

### 实用工具
| 功能 | 说明 |
|---|---|
| 选择 Plasticity 面组 | 选中与当前选择同一面组的所有面 |
| 选择 Plasticity 边界边 | 选中面组之间的分界边 |
| 自动标记边界边 | 在面组分界处标记硬边 |
| 选择相邻倒角 | 勾选后面组选择自动扩展到相邻面 (边相邻) |
| 按面组着色 | 按 Plasticity 面组分配颜色 |
| 折痕工具 — 在 Plasticity 边界添加折痕 | 标记硬边 + crease，自动保存 JSON（支持手动选边） |
| 折痕工具 — 移除选中折痕 / 硬边 | 清除 crease 数据 |
| 折痕工具 — 导出折痕数据 (JSON → Rhino) | 导出世界空间边位置供 Rhino 读取 |

### UV 工具
| 功能 | 说明 |
|---|---|
| 自动展开 UV | 投影 + map cut 展开 |
| 打包 UV 岛 | 使用 u3dLayout 打包 |
| 松弛 UV | unfold + map sew 松弛 |
| 赋予棋盘格纹理 | 分配 checker 材质 |
| 移除棋盘格材质 | 删除 checker shader |
| 选择无 UV 的对象 | 查找缺少 UV 的 mesh |
| 移除选中对象 UV | 删除额外 UV 集 |
| 移除材质 | 移除 shading engine |

### 网格工具
| 功能 | 说明 |
|---|---|
| 选择相似几何体 | 按顶点数/面数/面积找相似对象 |
| 选择含多边形的网格 | 查找有 n-gon 的 mesh |
| 合并选中对象 | polyUnite |
| 分离选中对象 | polySeparate |
| 合并非重叠网格 | 用 AABB 检测合并不相交对象 |
| 镜像选中对象 | 沿 X/Y/Z 轴镜像 |
| 删除历史 / 烘焙历史 | 清理 construction history |
| 导入/导出 FBX | 使用 fbxmaya 插件 |
| 导入/导出 OBJ | 标准 OBJ 格式 |

### 首选项
| 功能 | 说明 |
|---|---|
| 变换控制 | Plasticity 模式（对象变换由 Plasticity 控制）/ Maya 模式（对象变换由 Maya 控制） |

---

## 折痕工作流 (Maya → Rhino)

支持将 Maya 中标记的折痕边信息传递给 Rhino。

### Maya 侧
```
1. 选中 mesh → 实用工具 → 在 Plasticity 边界添加折痕
   （支持手动选边：进入边模式 F10 → 选边 → 点按钮）
2. 实用工具 → 导出折痕数据 → 查看 JSON 保存路径
3. 网格工具 → 导出 FBX → 保存 FBX 文件
```

### Rhino 侧
```
4. 导入 FBX
5. 命令行: _RunPythonScript → 选择 rhino_apply_crease.py
6. 先选 JSON 文件 → 再选 mesh → 查看匹配结果
7. _ToSubD 转 SubD → 进入 SubD 编辑 → _Crease 应用折痕
```

---

## 故障排除

| 问题 | 解决 |
|---|---|
| ModuleNotFoundError | 确保文件夹在 Maya scripts 目录 |
| 连接失败 | 确保 Plasticity 正在运行，端口 8980 |
| 发送失败 stable_id=0 | 确保勾选"创建 Sub-D" |
| 旧代码残留 | 运行 `reload_plugin()` 自动清缓存 |
| 面板空白 | 点 Connect 后点 Refresh |

## 文件结构

```
Plasticity_Link_Maya/
├── __init__.py            # 包标识、全局单例、禁用 .pyc
├── main.py                # 菜单、Shelf 按钮、初始化
├── client.py              # WebSocket 客户端（二进制协议）
├── handler.py             # Maya 场景管理（创建/更新/删除 mesh）
├── operators.py           # 所有操作函数
├── ui.py                  # Qt 标签页 UI
├── preferences.py         # optionVar + JSON 持久化
├── reload.py              # 一键重载（清缓存 + 重新加载）
├── rhino_apply_crease.py  # Rhino 折痕匹配脚本
├── libs/websockets/       # 零依赖 WebSocket 库
└── README.md
```

## 兼容性

| Maya 版本 | 状态 |
|---|---|
| 2017 ~ 2022 | 理论兼容 (PySide2 路径一致，未测试) |
| 2023 ~ 2024 | ✅ 测试通过 |
| 2025+ | 需修改: `PySide2` → `PySide6`、`shiboken2` → `shiboken6` |

## 依赖

- Maya 2017+ (Maya 2023+ 测试通过)
- PySide2 (Maya 内置)
- Plasticity CAD (WebSocket 服务器)
- 无需 pip 安装任何第三方库
