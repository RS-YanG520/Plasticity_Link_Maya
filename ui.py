"""
Plasticity Link Maya — Qt-based Dockable UI.

使用 PySide2 的标签页式可停靠面板：
- 主要: 连接 / 实时同步 / 刷新 / 发送到 Plasticity
- 重构网格: 重构网格参数 / 预设
- 实用工具: 选择 / 边标记 / 着色
- UV 工具: UV 操作 / 棋盘格纹理
- 网格工具: 合并 / 分离 / 镜像 / 合并非重叠 / 导入导出
- 首选项: 全局设置

Requires: Maya 2023+, PySide2
"""

import os
import math

from PySide2 import QtCore, QtWidgets, QtGui
from maya import OpenMayaUI as omui
from shiboken2 import wrapInstance
import maya.cmds as cmds


# ------------------------------------------------------------------
# Maya Main Window Helper
# ------------------------------------------------------------------
def _maya_main_window():
    """获取 Maya 主窗口作为 Qt widget 父级。"""
    main_window_ptr = omui.MQtUtil.mainWindow()
    return wrapInstance(int(main_window_ptr), QtWidgets.QWidget)


# ------------------------------------------------------------------
# Global UI reference
# ------------------------------------------------------------------
_dock_window = None
_ui_widget = None


def get_dock_widget():
    """返回当前 UI widget（workspaceControl uiScript 回调）。"""
    return _ui_widget


def on_dock_closed():
    """workspaceControl 关闭回调。"""
    global _ui_widget
    _ui_widget = None


def show_dockable_window():
    """创建或恢复可停靠的 Plasticity Link 面板。"""
    global _dock_window, _ui_widget

    workspace_control = "PlasticityLinkMayaWC"
    if cmds.workspaceControl(workspace_control, exists=True):
        cmds.workspaceControl(workspace_control, e=True, visible=True)
        return

    _ui_widget = PlasticityLinkWidget(parent=_maya_main_window())
    _ui_widget.setObjectName("plasticity_link_widget")

    cmds.workspaceControl(
        workspace_control,
        label="Plasticity Link Maya",
        retain=False,
        floating=True,
        initialWidth=370,
        initialHeight=680,
        widthProperty="free",
    )
    _dock_window = workspace_control

    try:
        import maya.OpenMayaUI as omui
        from PySide2 import QtWidgets
        from shiboken2 import wrapInstance

        ws_ptr = omui.MQtUtil.findControl(workspace_control)
        if ws_ptr:
            ws_widget = wrapInstance(int(ws_ptr), QtWidgets.QWidget)
            ws_widget.setContentsMargins(0, 0, 0, 0)
            if ws_widget.layout() is None:
                layout = QtWidgets.QVBoxLayout(ws_widget)
                layout.setContentsMargins(0, 0, 0, 0)
                layout.setSpacing(0)
            ws_widget.layout().addWidget(_ui_widget)
    except Exception as e:
        print("[Plasticity Link] 嵌入 widget 失败: {}".format(e))


# ------------------------------------------------------------------
# Lazy imports for client/handler singletons
# ------------------------------------------------------------------
def _get_client():
    from . import plasticity_client
    return plasticity_client


def _get_handler():
    from . import scene_handler
    return scene_handler


# ------------------------------------------------------------------
# Collapsible Section Widget
# ------------------------------------------------------------------
class CollapsibleSection(QtWidgets.QWidget):
    """可折叠面板，带标题栏切换按钮。"""

    def __init__(self, title="", parent=None, collapsed=False):
        super(CollapsibleSection, self).__init__(parent)
        self._title = title
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._header_btn = QtWidgets.QPushButton(title)
        self._header_btn.setCheckable(True)
        self._header_btn.setChecked(not collapsed)
        self._header_btn.setStyleSheet("""
            QPushButton {
                text-align: left;
                font-weight: bold;
                padding: 4px 8px;
                border: none;
                border-bottom: 1px solid #555;
                background: #3a3a3a;
            }
            QPushButton:checked {
                background: #4a4a4a;
            }
        """)
        self._header_btn.toggled.connect(self._on_toggled)
        layout.addWidget(self._header_btn)

        self._content = QtWidgets.QWidget()
        self._content_layout = QtWidgets.QVBoxLayout(self._content)
        self._content_layout.setContentsMargins(4, 4, 4, 4)
        self._content_layout.setSpacing(2)
        self._content.setVisible(not collapsed)
        layout.addWidget(self._content)

    def addWidget(self, widget):
        self._content_layout.addWidget(widget)

    def addLayout(self, child_layout):
        self._content_layout.addLayout(child_layout)

    def _on_toggled(self, checked):
        self._content.setVisible(checked)


# ------------------------------------------------------------------
# Main Tab — 连接 & 实时同步
# ------------------------------------------------------------------
class MainTab(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super(MainTab, self).__init__(parent)
        self._build()

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        # ----- 连接 -----
        conn_section = CollapsibleSection("连接")
        conn_grid = QtWidgets.QGridLayout()
        conn_grid.addWidget(QtWidgets.QLabel("服务器:"), 0, 0)
        self._server_field = QtWidgets.QLineEdit("localhost:8980")
        conn_grid.addWidget(self._server_field, 0, 1)

        btn_row = QtWidgets.QHBoxLayout()
        self._connect_btn = QtWidgets.QPushButton("连接")
        self._connect_btn.clicked.connect(self._on_connect)
        btn_row.addWidget(self._connect_btn)

        self._disconnect_btn = QtWidgets.QPushButton("断开")
        self._disconnect_btn.clicked.connect(self._on_disconnect)
        self._disconnect_btn.setEnabled(False)
        btn_row.addWidget(self._disconnect_btn)
        conn_grid.addLayout(btn_row, 1, 0, 1, 2)

        self._status_label = QtWidgets.QLabel("状态: 未连接")
        conn_grid.addWidget(self._status_label, 2, 0, 1, 2)

        self._filename_label = QtWidgets.QLabel("文件: —")
        conn_grid.addWidget(self._filename_label, 3, 0, 1, 2)
        conn_section.addLayout(conn_grid)
        layout.addWidget(conn_section)

        # ----- 实时同步 -----
        live_section = CollapsibleSection("实时同步")
        live_grid = QtWidgets.QGridLayout()

        self._subscribe_btn = QtWidgets.QPushButton("订阅全部")
        self._subscribe_btn.clicked.connect(self._on_subscribe)
        self._subscribe_btn.setEnabled(False)
        live_grid.addWidget(self._subscribe_btn, 0, 0)

        self._unsubscribe_btn = QtWidgets.QPushButton("取消订阅")
        self._unsubscribe_btn.clicked.connect(self._on_unsubscribe)
        self._unsubscribe_btn.setEnabled(False)
        live_grid.addWidget(self._unsubscribe_btn, 0, 1)

        self._refresh_btn = QtWidgets.QPushButton("刷新")
        self._refresh_btn.clicked.connect(self._on_refresh)
        self._refresh_btn.setEnabled(False)
        live_grid.addWidget(self._refresh_btn, 1, 0, 1, 2)

        self._only_visible_cb = QtWidgets.QCheckBox("仅 Plasticity 中可见")
        live_grid.addWidget(self._only_visible_cb, 2, 0, 1, 2)

        self._only_selected_cb = QtWidgets.QCheckBox("仅选中对象")
        live_grid.addWidget(self._only_selected_cb, 3, 0, 1, 2)

        self._only_new_cb = QtWidgets.QCheckBox("仅新对象")
        live_grid.addWidget(self._only_new_cb, 4, 0, 1, 2)

        live_section.addLayout(live_grid)
        layout.addWidget(live_section)

        # ----- 发送到 Plasticity -----
        send_section = CollapsibleSection("发送到 Plasticity")
        send_grid = QtWidgets.QGridLayout()

        self._send_btn = QtWidgets.QPushButton("发送选中到 Plasticity")
        self._send_btn.clicked.connect(self._on_send)
        self._send_btn.setEnabled(False)
        send_grid.addWidget(self._send_btn, 0, 0, 1, 2)

        self._send_subd_cb = QtWidgets.QCheckBox("创建 Sub-D")
        self._send_subd_cb.setChecked(True)
        send_grid.addWidget(self._send_subd_cb, 1, 0)

        self._send_rounded_cb = QtWidgets.QCheckBox("圆角")
        send_grid.addWidget(self._send_rounded_cb, 1, 1)

        self._send_merge_cb = QtWidgets.QCheckBox("合并面片")
        self._send_merge_cb.setChecked(True)
        send_grid.addWidget(self._send_merge_cb, 2, 0, 1, 2)

        self._send_interp_cb = QtWidgets.QCheckBox("精确插值边界")
        send_grid.addWidget(self._send_interp_cb, 3, 0, 1, 2)

        self._convert_yup_cb = QtWidgets.QCheckBox("Y轴朝上转Z轴朝上 (Maya → Plasticity)")
        self._convert_yup_cb.setChecked(True)
        send_grid.addWidget(self._convert_yup_cb, 4, 0, 1, 2)

        send_section.addLayout(send_grid)
        layout.addWidget(send_section)

        # ----- 缩放 -----
        scale_row = QtWidgets.QHBoxLayout()
        scale_row.addWidget(QtWidgets.QLabel("单位缩放:"))
        self._scale_spin = QtWidgets.QDoubleSpinBox()
        self._scale_spin.setRange(0.0001, 1000.0)
        self._scale_spin.setValue(1.0)
        self._scale_spin.setSingleStep(0.01)
        self._scale_spin.setDecimals(4)
        self._scale_spin.valueChanged.connect(self._on_scale_changed)
        scale_row.addWidget(self._scale_spin)
        layout.addLayout(scale_row)

        layout.addStretch()

    def _on_connect(self):
        client = _get_client()
        if client and not client.connected:
            server = self._server_field.text().strip()
            client.connect(server)
            self._connect_btn.setEnabled(False)
            self._disconnect_btn.setEnabled(True)
            self._subscribe_btn.setEnabled(True)
            self._refresh_btn.setEnabled(True)
            self._send_btn.setEnabled(True)
            self._status_label.setText("状态: 正在连接...")

    def _on_disconnect(self):
        client = _get_client()
        if client:
            client.disconnect()
            self._connect_btn.setEnabled(True)
            self._disconnect_btn.setEnabled(False)
            self._subscribe_btn.setEnabled(False)
            self._unsubscribe_btn.setEnabled(False)
            self._refresh_btn.setEnabled(False)
            self._send_btn.setEnabled(False)
            self._status_label.setText("状态: 已断开")
            self._filename_label.setText("文件: —")

    def _on_subscribe(self):
        client = _get_client()
        if client and client.connected:
            client.subscribe_all()
            self._unsubscribe_btn.setEnabled(True)

    def _on_unsubscribe(self):
        client = _get_client()
        if client and client.connected:
            client.unsubscribe_all()
            self._unsubscribe_btn.setEnabled(False)

    def _on_refresh(self):
        client = _get_client()
        handler = _get_handler()
        if not client or not client.connected:
            return
        only_visible = self._only_visible_cb.isChecked()
        only_new = self._only_new_cb.isChecked()
        only_selected = self._only_selected_cb.isChecked()

        handler.list_only_new = bool(only_new)
        if only_new:
            handler.list_filter_ids = None
        elif only_selected:
            sel = cmds.ls(sl=True, type="transform")
            selected_ids = set()
            for obj in sel:
                if cmds.attributeQuery("plasticity_id", node=obj, exists=True):
                    pid = cmds.getAttr("{}.plasticity_id".format(obj))
                    if pid:
                        selected_ids.add(int(pid))
            handler.list_filter_ids = selected_ids if selected_ids else set()
        else:
            handler.list_filter_ids = None

        if only_visible:
            client.list_visible()
        else:
            client.list_all()

    def _on_scale_changed(self, value):
        from . import handler
        handler.set_unit_scale(value)

    def _on_send(self):
        """发送选中对象到 Plasticity。"""
        from . import operators
        operators.set_send_options(
            create_subd=self._send_subd_cb.isChecked(),
            rounded_corners=self._send_rounded_cb.isChecked(),
            merge_patches=self._send_merge_cb.isChecked(),
            interpolate_boundary=self._send_interp_cb.isChecked(),
            convert_yup_to_zup=self._convert_yup_cb.isChecked(),
        )
        operators.send_to_plasticity()

    def update_status(self, connected, filename=None):
        if connected:
            self._status_label.setText("状态: 已连接")
            self._connect_btn.setEnabled(False)
            self._disconnect_btn.setEnabled(True)
            self._subscribe_btn.setEnabled(True)
            self._refresh_btn.setEnabled(True)
            self._send_btn.setEnabled(True)
            if filename:
                self._filename_label.setText("文件: {}".format(filename))
        else:
            self._status_label.setText("状态: 已断开")
            self._connect_btn.setEnabled(True)
            self._disconnect_btn.setEnabled(False)
            self._subscribe_btn.setEnabled(False)
            self._unsubscribe_btn.setEnabled(False)
            self._refresh_btn.setEnabled(False)
            self._send_btn.setEnabled(False)


# ------------------------------------------------------------------
# Refacet Tab — 重构网格参数
# ------------------------------------------------------------------
class RefacetTab(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super(RefacetTab, self).__init__(parent)
        self._build()

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        # Preset management
        preset_section = CollapsibleSection("预设管理")
        preset_layout = QtWidgets.QHBoxLayout()
        self._preset_combo = QtWidgets.QComboBox()
        self._preset_combo.setEditable(True)
        self._refresh_presets()
        preset_layout.addWidget(self._preset_combo)

        btn_load = QtWidgets.QPushButton("加载")
        btn_load.clicked.connect(self._on_load_preset)
        preset_layout.addWidget(btn_load)

        btn_save = QtWidgets.QPushButton("保存")
        btn_save.clicked.connect(self._on_save_preset)
        preset_layout.addWidget(btn_save)

        btn_del = QtWidgets.QPushButton("删除")
        btn_del.clicked.connect(self._on_delete_preset)
        preset_layout.addWidget(btn_del)
        preset_section.addLayout(preset_layout)
        layout.addWidget(preset_section)

        basic = CollapsibleSection("基本设置")
        basic_grid = QtWidgets.QGridLayout()

        basic_grid.addWidget(QtWidgets.QLabel("密度:"), 0, 0)
        self._density_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self._density_slider.setRange(1, 100)
        self._density_slider.setValue(1)
        self._density_slider.valueChanged.connect(self._on_density_changed)
        basic_grid.addWidget(self._density_slider, 0, 1)
        self._density_label = QtWidgets.QLabel("0.01")
        basic_grid.addWidget(self._density_label, 0, 2)

        basic_grid.addWidget(QtWidgets.QLabel("容差:"), 1, 0)
        self._tolerance_spin = QtWidgets.QDoubleSpinBox()
        self._tolerance_spin.setRange(0.0001, 0.1)
        self._tolerance_spin.setValue(0.01)
        self._tolerance_spin.setSingleStep(0.001)
        self._tolerance_spin.setDecimals(6)
        basic_grid.addWidget(self._tolerance_spin, 1, 1)

        basic_grid.addWidget(QtWidgets.QLabel("角度:"), 2, 0)
        self._angle_spin = QtWidgets.QDoubleSpinBox()
        self._angle_spin.setRange(0.1, 1.0)
        self._angle_spin.setValue(0.45)
        basic_grid.addWidget(self._angle_spin, 2, 1)

        basic_grid.addWidget(QtWidgets.QLabel("面片类型:"), 3, 0)
        self._facet_type_combo = QtWidgets.QComboBox()
        self._facet_type_combo.addItems(["三角面", "四边面", "多边形"])
        basic_grid.addWidget(self._facet_type_combo, 3, 1)

        basic.addLayout(basic_grid)
        layout.addWidget(basic)

        adv = CollapsibleSection("高级设置", collapsed=True)
        adv_grid = QtWidgets.QGridLayout()

        adv_grid.addWidget(QtWidgets.QLabel("最小宽度:"), 0, 0)
        self._min_width = QtWidgets.QDoubleSpinBox()
        self._min_width.setRange(0, 10)
        self._min_width.setValue(0.01)
        adv_grid.addWidget(self._min_width, 0, 1)
        self._min_width_cb = QtWidgets.QCheckBox("启用")
        adv_grid.addWidget(self._min_width_cb, 0, 2)

        adv_grid.addWidget(QtWidgets.QLabel("最大宽度:"), 1, 0)
        self._max_width = QtWidgets.QDoubleSpinBox()
        self._max_width.setRange(0.0001, 1000)
        self._max_width.setValue(1.0)
        self._max_width.setDecimals(6)
        adv_grid.addWidget(self._max_width, 1, 1)
        self._max_width_cb = QtWidgets.QCheckBox("启用")
        adv_grid.addWidget(self._max_width_cb, 1, 2)

        adv_grid.addWidget(QtWidgets.QLabel("边弦容差:"), 2, 0)
        self._edge_chord = QtWidgets.QDoubleSpinBox()
        self._edge_chord.setRange(0.0001, 1.0)
        self._edge_chord.setValue(0.01)
        self._edge_chord.setDecimals(6)
        adv_grid.addWidget(self._edge_chord, 2, 1)

        adv_grid.addWidget(QtWidgets.QLabel("边角度容差:"), 3, 0)
        self._edge_angle = QtWidgets.QDoubleSpinBox()
        self._edge_angle.setRange(0.1, 1.0)
        self._edge_angle.setValue(0.45)
        adv_grid.addWidget(self._edge_angle, 3, 1)

        adv_grid.addWidget(QtWidgets.QLabel("面平面容差:"), 4, 0)
        self._face_plane = QtWidgets.QDoubleSpinBox()
        self._face_plane.setRange(0.0001, 1.0)
        self._face_plane.setValue(0.01)
        self._face_plane.setDecimals(6)
        adv_grid.addWidget(self._face_plane, 4, 1)

        adv_grid.addWidget(QtWidgets.QLabel("面角度容差:"), 5, 0)
        self._face_angle = QtWidgets.QDoubleSpinBox()
        self._face_angle.setRange(0.1, 1.0)
        self._face_angle.setValue(0.45)
        adv_grid.addWidget(self._face_angle, 5, 1)

        self._convex_cb = QtWidgets.QCheckBox("仅凸多边形")
        adv_grid.addWidget(self._convex_cb, 6, 0, 1, 2)

        self._match_topology_cb = QtWidgets.QCheckBox("匹配拓扑")
        self._match_topology_cb.setChecked(True)
        adv_grid.addWidget(self._match_topology_cb, 7, 0, 1, 2)

        self._rel_bbox_cb = QtWidgets.QCheckBox("相对包围盒")
        self._rel_bbox_cb.setChecked(True)
        adv_grid.addWidget(self._rel_bbox_cb, 8, 0, 1, 2)

        adv.addLayout(adv_grid)
        layout.addWidget(adv)

        actions = CollapsibleSection("操作")
        actions_layout = QtWidgets.QVBoxLayout()

        self._refacet_btn = QtWidgets.QPushButton("重构网格选中对象")
        self._refacet_btn.clicked.connect(self._on_refacet)
        actions_layout.addWidget(self._refacet_btn)

        actions.addLayout(actions_layout)
        layout.addWidget(actions)

        layout.addStretch()

    def _on_density_changed(self, value):
        density = value / 100.0
        self._density_label.setText("{:.2f}".format(density))
        plane_tol = max(0.0001, 0.01 * (1.0 - density))
        angle_tol = max(0.10, 0.45 - 0.35 * density)
        self._tolerance_spin.setValue(plane_tol)
        self._angle_spin.setValue(angle_tol)
        self._edge_chord.setValue(plane_tol)
        self._face_plane.setValue(plane_tol)
        self._edge_angle.setValue(angle_tol)
        self._face_angle.setValue(angle_tol)

    def _on_refacet(self):
        from . import operators
        operators.refacet_selected(self._get_params())

    def _refresh_presets(self):
        from . import preferences
        presets = preferences.load_refacet_presets()
        self._preset_combo.clear()
        for p in presets:
            self._preset_combo.addItem(p.get("name", "Unnamed"))

    def _on_load_preset(self):
        name = self._preset_combo.currentText()
        from . import preferences
        presets = preferences.load_refacet_presets()
        for p in presets:
            if p.get("name") == name:
                self._tolerance_spin.setValue(p.get("tolerance", 0.01))
                self._angle_spin.setValue(p.get("angle", 0.45))
                self._match_topology_cb.setChecked(p.get("match_topology", True))
                self._rel_bbox_cb.setChecked(p.get("relative_to_bbox", True))
                self._convex_cb.setChecked(p.get("convex_ngons_only", False))
                if p.get("min_width_enabled"):
                    self._min_width_cb.setChecked(True)
                    self._min_width.setValue(p.get("min_width", 0))
                if p.get("max_width_enabled"):
                    self._max_width_cb.setChecked(True)
                    self._max_width.setValue(p.get("max_width", 1))
                print("[Plasticity Link] Loaded preset: {}".format(name))
                return
        print("[Plasticity Link] Preset not found: {}".format(name))

    def _on_save_preset(self):
        name = self._preset_combo.currentText().strip()
        if not name:
            print("[Plasticity Link] Enter a preset name.")
            return
        from . import preferences
        presets = preferences.load_refacet_presets()
        new_preset = {
            "name": name,
            "tolerance": self._tolerance_spin.value(),
            "angle": self._angle_spin.value(),
            "match_topology": self._match_topology_cb.isChecked(),
            "relative_to_bbox": self._rel_bbox_cb.isChecked(),
            "convex_ngons_only": self._convex_cb.isChecked(),
            "min_width": self._min_width.value(),
            "min_width_enabled": self._min_width_cb.isChecked(),
            "max_width": self._max_width.value(),
            "max_width_enabled": self._max_width_cb.isChecked(),
        }
        # Replace existing or append
        replaced = False
        for i, p in enumerate(presets):
            if p.get("name") == name:
                presets[i] = new_preset
                replaced = True
                break
        if not replaced:
            presets.append(new_preset)
        preferences.save_refacet_presets(presets)
        self._refresh_presets()
        self._preset_combo.setCurrentText(name)
        print("[Plasticity Link] Saved preset: {}".format(name))

    def _on_delete_preset(self):
        name = self._preset_combo.currentText()
        from . import preferences
        presets = preferences.load_refacet_presets()
        presets = [p for p in presets if p.get("name") != name]
        preferences.save_refacet_presets(presets)
        self._refresh_presets()
        print("[Plasticity Link] Deleted preset: {}".format(name))

    def _get_params(self):
        facet_type_map = {"三角面": "TRI", "四边面": "QUAD", "多边形": "NGON"}
        return {
            "tolerance": self._tolerance_spin.value(),
            "angle": self._angle_spin.value(),
            "facet_tri_or_ngon": facet_type_map[self._facet_type_combo.currentText()],
            "match_topology": self._match_topology_cb.isChecked(),
            "relative_to_bbox": self._rel_bbox_cb.isChecked(),
            # Advanced
            "min_width": self._min_width.value() if self._min_width_cb.isChecked() else 0,
            "max_width": self._max_width.value() if self._max_width_cb.isChecked() else 0,
            "edge_chord_tolerance": self._edge_chord.value(),
            "edge_angle_tolerance": self._edge_angle.value(),
            "face_plane_tolerance": self._face_plane.value(),
            "face_angle_tolerance": self._face_angle.value(),
            "plane_angle": 0.1,
            "convex_ngons_only": self._convex_cb.isChecked(),
            "curve_chord_max": 0,
        }


# ------------------------------------------------------------------
# Utilities Tab — 选择 & 标记
# ------------------------------------------------------------------
class UtilitiesTab(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super(UtilitiesTab, self).__init__(parent)
        self._build()

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        sel_section = CollapsibleSection("选择工具")
        sel_layout = QtWidgets.QVBoxLayout()

        btn_select_faces = QtWidgets.QPushButton("选择 Plasticity 面组")
        btn_select_faces.clicked.connect(self._on_select_faces)
        sel_layout.addWidget(btn_select_faces)

        btn_select_edges = QtWidgets.QPushButton("选择 Plasticity 边界边")
        btn_select_edges.clicked.connect(self._on_select_edges)
        sel_layout.addWidget(btn_select_edges)

        btn_auto_mark = QtWidgets.QPushButton("自动标记边界边")
        btn_auto_mark.clicked.connect(self._on_auto_mark)
        sel_layout.addWidget(btn_auto_mark)

        self._select_fillets_cb = QtWidgets.QCheckBox("选择相邻倒角")
        sel_layout.addWidget(self._select_fillets_cb)

        sel_section.addLayout(sel_layout)
        layout.addWidget(sel_section)

        paint_section = CollapsibleSection("着色工具")
        paint_layout = QtWidgets.QVBoxLayout()

        btn_paint = QtWidgets.QPushButton("按面组着色")
        btn_paint.clicked.connect(self._on_paint_faces)
        paint_layout.addWidget(btn_paint)

        paint_section.addLayout(paint_layout)
        layout.addWidget(paint_section)

        crease_section = CollapsibleSection("折痕工具")
        crease_layout = QtWidgets.QGridLayout()

        crease_layout.addWidget(QtWidgets.QLabel("折痕值:"), 0, 0)
        self._crease_value = QtWidgets.QDoubleSpinBox()
        self._crease_value.setRange(0.0, 10.0)
        self._crease_value.setValue(3.0)
        self._crease_value.setSingleStep(0.5)
        crease_layout.addWidget(self._crease_value, 0, 1)

        btn_add_crease = QtWidgets.QPushButton("在 Plasticity 边界添加折痕")
        btn_add_crease.clicked.connect(self._on_add_crease)
        crease_layout.addWidget(btn_add_crease, 1, 0, 1, 2)

        btn_remove_crease = QtWidgets.QPushButton("移除选中折痕 / 硬边")
        btn_remove_crease.clicked.connect(self._on_remove_crease)
        crease_layout.addWidget(btn_remove_crease, 2, 0, 1, 2)

        btn_export_crease = QtWidgets.QPushButton("导出折痕数据 (JSON → Rhino)")
        btn_export_crease.clicked.connect(self._on_export_crease)
        crease_layout.addWidget(btn_export_crease, 3, 0, 1, 2)

        crease_section.addLayout(crease_layout)
        layout.addWidget(crease_section)

        layout.addStretch()

    def _on_select_faces(self):
        from . import operators
        operators.select_by_plasticity_face_id(
            select_fillets=self._select_fillets_cb.isChecked())

    def _on_select_edges(self):
        from . import operators
        operators.select_plasticity_edge_boundaries()

    def _on_auto_mark(self):
        from . import operators
        operators.auto_mark_edges()

    def _on_paint_faces(self):
        from . import operators
        operators.paint_plasticity_faces()

    def _on_add_crease(self):
        from . import operators
        operators.add_crease_at_boundaries(self._crease_value.value())

    def _on_remove_crease(self):
        from . import operators
        operators.remove_crease_selected()

    def _on_export_crease(self):
        from . import operators
        operators.export_crease_json()


# ------------------------------------------------------------------
# UV Tools Tab
# ------------------------------------------------------------------
class UVToolsTab(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super(UVToolsTab, self).__init__(parent)
        self._build()

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        unwrap_section = CollapsibleSection("UV 展开")
        unwrap_layout = QtWidgets.QVBoxLayout()

        self._unwrap_btn = QtWidgets.QPushButton("自动展开 UV")
        self._unwrap_btn.clicked.connect(self._on_unwrap)
        unwrap_layout.addWidget(self._unwrap_btn)

        self._pack_btn = QtWidgets.QPushButton("打包 UV 岛")
        self._pack_btn.clicked.connect(self._on_pack)
        unwrap_layout.addWidget(self._pack_btn)

        self._relax_btn = QtWidgets.QPushButton("松弛 UV")
        self._relax_btn.clicked.connect(self._on_relax)
        unwrap_layout.addWidget(self._relax_btn)

        unwrap_section.addLayout(unwrap_layout)
        layout.addWidget(unwrap_section)

        checker_section = CollapsibleSection("棋盘格纹理")
        checker_layout = QtWidgets.QVBoxLayout()

        self._assign_checker_btn = QtWidgets.QPushButton("赋予棋盘格纹理")
        self._assign_checker_btn.clicked.connect(self._on_assign_checker)
        checker_layout.addWidget(self._assign_checker_btn)

        self._remove_checker_btn = QtWidgets.QPushButton("移除棋盘格材质")
        self._remove_checker_btn.clicked.connect(self._on_remove_checker)
        checker_layout.addWidget(self._remove_checker_btn)

        checker_section.addLayout(checker_layout)
        layout.addWidget(checker_section)

        mgmt_section = CollapsibleSection("管理")
        mgmt_layout = QtWidgets.QVBoxLayout()

        self._sel_no_uvs_btn = QtWidgets.QPushButton("选择无 UV 的对象")
        self._sel_no_uvs_btn.clicked.connect(self._on_sel_no_uvs)
        mgmt_layout.addWidget(self._sel_no_uvs_btn)

        self._remove_uvs_btn = QtWidgets.QPushButton("移除选中对象 UV")
        self._remove_uvs_btn.clicked.connect(self._on_remove_uvs)
        mgmt_layout.addWidget(self._remove_uvs_btn)

        self._remove_mats_btn = QtWidgets.QPushButton("移除材质")
        self._remove_mats_btn.clicked.connect(self._on_remove_mats)
        mgmt_layout.addWidget(self._remove_mats_btn)

        mgmt_section.addLayout(mgmt_layout)
        layout.addWidget(mgmt_section)

        layout.addStretch()

    def _on_unwrap(self):
        from . import operators
        operators.auto_unwrap_plasticity()

    def _on_pack(self):
        from . import operators
        operators.pack_uv_islands()

    def _on_relax(self):
        from . import operators
        operators.relax_uvs()

    def _on_assign_checker(self):
        from . import operators
        operators.assign_uv_checker_texture()

    def _on_remove_checker(self):
        from . import operators
        operators.remove_uv_checker_nodes()

    def _on_sel_no_uvs(self):
        from . import operators
        operators.select_objects_without_uvs()

    def _on_remove_uvs(self):
        from . import operators
        operators.remove_uvs_from_selected()

    def _on_remove_mats(self):
        from . import operators
        operators.remove_materials()


# ------------------------------------------------------------------
# Mesh Tools Tab
# ------------------------------------------------------------------
class MeshToolsTab(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super(MeshToolsTab, self).__init__(parent)
        self._build()

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        sel_section = CollapsibleSection("选择")
        sel_layout = QtWidgets.QVBoxLayout()

        self._sel_similar_btn = QtWidgets.QPushButton("选择相似几何体")
        self._sel_similar_btn.clicked.connect(self._on_sel_similar)
        sel_layout.addWidget(self._sel_similar_btn)

        self._sel_ngons_btn = QtWidgets.QPushButton("选择含多边形的网格")
        self._sel_ngons_btn.clicked.connect(self._on_sel_ngons)
        sel_layout.addWidget(self._sel_ngons_btn)

        sel_section.addLayout(sel_layout)
        layout.addWidget(sel_section)

        join_section = CollapsibleSection("合并 / 分离")
        join_layout = QtWidgets.QVBoxLayout()

        self._join_btn = QtWidgets.QPushButton("合并选中对象")
        self._join_btn.clicked.connect(self._on_join)
        join_layout.addWidget(self._join_btn)

        self._separate_btn = QtWidgets.QPushButton("分离选中对象")
        self._separate_btn.clicked.connect(self._on_separate)
        join_layout.addWidget(self._separate_btn)

        self._merge_btn = QtWidgets.QPushButton("合并非重叠网格")
        self._merge_btn.clicked.connect(self._on_merge)
        join_layout.addWidget(self._merge_btn)

        join_section.addLayout(join_layout)
        layout.addWidget(join_section)

        mirror_section = CollapsibleSection("镜像")
        mirror_layout = QtWidgets.QVBoxLayout()

        mirror_row = QtWidgets.QHBoxLayout()
        self._mirror_axis = QtWidgets.QComboBox()
        self._mirror_axis.addItems(["X", "Y", "Z"])
        mirror_row.addWidget(QtWidgets.QLabel("轴向:"))
        mirror_row.addWidget(self._mirror_axis)
        mirror_layout.addLayout(mirror_row)

        self._mirror_btn = QtWidgets.QPushButton("镜像选中对象")
        self._mirror_btn.clicked.connect(self._on_mirror)
        mirror_layout.addWidget(self._mirror_btn)

        mirror_section.addLayout(mirror_layout)
        layout.addWidget(mirror_section)

        cleanup_section = CollapsibleSection("历史 / 清理")
        cleanup_layout = QtWidgets.QVBoxLayout()

        self._del_hist_btn = QtWidgets.QPushButton("删除历史 (选中)")
        self._del_hist_btn.clicked.connect(self._on_delete_history)
        cleanup_layout.addWidget(self._del_hist_btn)

        self._bake_hist_btn = QtWidgets.QPushButton("烘焙历史 (选中)")
        self._bake_hist_btn.clicked.connect(self._on_bake_history)
        cleanup_layout.addWidget(self._bake_hist_btn)

        cleanup_section.addLayout(cleanup_layout)
        layout.addWidget(cleanup_section)

        io_section = CollapsibleSection("导入 / 导出")
        io_layout = QtWidgets.QVBoxLayout()

        io_btn_row = QtWidgets.QHBoxLayout()
        self._import_fbx_btn = QtWidgets.QPushButton("导入 FBX")
        self._import_fbx_btn.clicked.connect(self._on_import_fbx)
        io_btn_row.addWidget(self._import_fbx_btn)

        self._export_fbx_btn = QtWidgets.QPushButton("导出 FBX")
        self._export_fbx_btn.clicked.connect(self._on_export_fbx)
        io_btn_row.addWidget(self._export_fbx_btn)
        io_layout.addLayout(io_btn_row)

        io_btn_row2 = QtWidgets.QHBoxLayout()
        self._import_obj_btn = QtWidgets.QPushButton("导入 OBJ")
        self._import_obj_btn.clicked.connect(self._on_import_obj)
        io_btn_row2.addWidget(self._import_obj_btn)

        self._export_obj_btn = QtWidgets.QPushButton("导出 OBJ")
        self._export_obj_btn.clicked.connect(self._on_export_obj)
        io_btn_row2.addWidget(self._export_obj_btn)
        io_layout.addLayout(io_btn_row2)

        blender_row1 = QtWidgets.QHBoxLayout()
        self._send_blender_btn = QtWidgets.QPushButton("发送到 Blender")
        self._send_blender_btn.clicked.connect(self._on_send_blender)
        blender_row1.addWidget(self._send_blender_btn)
        self._send_blender_subd_cb = QtWidgets.QCheckBox("加 SubSurf")
        blender_row1.addWidget(self._send_blender_subd_cb)
        io_layout.addLayout(blender_row1)

        self._open_blender_btn = QtWidgets.QPushButton("打开 Blender")
        self._open_blender_btn.clicked.connect(self._on_open_blender)
        io_layout.addWidget(self._open_blender_btn)

        io_section.addLayout(io_layout)
        layout.addWidget(io_section)

        layout.addStretch()

    def _on_sel_similar(self):
        from . import operators
        operators.select_similar_geometry()

    def _on_sel_ngons(self):
        from . import operators
        operators.select_meshes_with_ngons()

    def _on_join(self):
        from . import operators
        operators.join_selected()

    def _on_separate(self):
        from . import operators
        operators.separate_selected()

    def _on_merge(self):
        from . import operators
        operators.merge_non_overlapping()

    def _on_mirror(self):
        from . import operators
        operators.mirror_selected(self._mirror_axis.currentText())

    def _on_delete_history(self):
        from . import operators
        operators.delete_history_selected()

    def _on_bake_history(self):
        from . import operators
        operators.bake_history_selected()

    def _on_import_fbx(self):
        from . import operators
        operators.import_fbx()

    def _on_export_fbx(self):
        from . import operators
        operators.export_fbx()

    def _on_import_obj(self):
        from . import operators
        operators.import_obj()

    def _on_export_obj(self):
        from . import operators
        operators.export_obj()

    def _on_send_blender(self):
        from . import operators
        operators.send_to_blender(add_subd=self._send_blender_subd_cb.isChecked())

    def _on_open_blender(self):
        from . import operators
        operators.open_blender()


# ------------------------------------------------------------------
# Preferences Tab
# ------------------------------------------------------------------
class PreferencesTab(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super(PreferencesTab, self).__init__(parent)
        self._build()

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        general = CollapsibleSection("通用")
        general_grid = QtWidgets.QGridLayout()

        general_grid.addWidget(QtWidgets.QLabel("变换控制:"), 0, 0)
        self._transform_mode = QtWidgets.QComboBox()
        self._transform_mode.addItems(["Plasticity", "Maya"])
        self._transform_mode.currentTextChanged.connect(self._on_transform_mode)
        general_grid.addWidget(self._transform_mode, 0, 1)

        general_grid.addWidget(QtWidgets.QLabel("Blender 路径:"), 1, 0)
        blender_row = QtWidgets.QHBoxLayout()
        self._blender_path = QtWidgets.QLineEdit()
        self._blender_path.setPlaceholderText("C:/Program Files/.../blender.exe")
        from . import preferences
        saved = preferences.settings.get("blender_path", "")
        if saved:
            self._blender_path.setText(saved)
        self._blender_path.textChanged.connect(self._on_blender_path)
        blender_row.addWidget(self._blender_path)
        btn_browse = QtWidgets.QPushButton("浏览")
        btn_browse.clicked.connect(self._on_browse_blender)
        blender_row.addWidget(btn_browse)
        general_grid.addLayout(blender_row, 1, 1)

        general_grid.addWidget(QtWidgets.QLabel("Blender 插件路径:"), 2, 0)
        addon_row = QtWidgets.QHBoxLayout()
        self._addon_path = QtWidgets.QLineEdit()
        self._addon_path.setPlaceholderText(".../Blender 4.2/4.2/scripts/addons")
        saved_addon = preferences.settings.get("blender_addon_path", "")
        if saved_addon:
            self._addon_path.setText(saved_addon)
        self._addon_path.textChanged.connect(self._on_addon_path)
        addon_row.addWidget(self._addon_path)
        btn_browse_addon = QtWidgets.QPushButton("浏览")
        btn_browse_addon.clicked.connect(self._on_browse_addon)
        addon_row.addWidget(btn_browse_addon)
        general_grid.addLayout(addon_row, 2, 1)

        self._install_bridge_btn = QtWidgets.QPushButton("安装 Blender 桥接插件")
        self._install_bridge_btn.clicked.connect(self._on_install_bridge)
        general_grid.addWidget(self._install_bridge_btn, 3, 0, 1, 2)

        general.addLayout(general_grid)
        layout.addWidget(general)
        layout.addStretch()

    def _on_transform_mode(self, mode):
        from . import handler
        handler.set_transform_mode(mode)

    def _on_blender_path(self, text):
        from . import preferences
        preferences.settings.set("blender_path", text)

    def _on_browse_blender(self):
        import maya.cmds as cmds
        path = cmds.fileDialog2(
            fileFilter="blender.exe;;All Files (*.*)",
            dialogStyle=2, fileMode=1, caption="Select blender.exe")
        if path:
            self._blender_path.setText(path[0])

    def _on_addon_path(self, text):
        from . import preferences
        preferences.settings.set("blender_addon_path", text)

    def _on_browse_addon(self):
        import maya.cmds as cmds
        path = cmds.fileDialog2(
            dialogStyle=2, fileMode=3, caption="Select Blender addons folder")
        if path:
            self._addon_path.setText(path[0])

    def _on_install_bridge(self):
        from . import operators
        operators.install_blender_bridge()


# ------------------------------------------------------------------
# Main Widget with Tabs
# ------------------------------------------------------------------
class PlasticityLinkWidget(QtWidgets.QWidget):
    """包含所有标签页的顶层 widget。"""

    def __init__(self, parent=None):
        super(PlasticityLinkWidget, self).__init__(parent)
        self.setWindowTitle("Plasticity Link Maya v1.0.0")
        self.setMinimumWidth(340)
        self.setMinimumHeight(500)

        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self._tabs = QtWidgets.QTabWidget()

        self._main_tab = MainTab()
        self._refacet_tab = RefacetTab()
        self._utilities_tab = UtilitiesTab()
        self._uv_tools_tab = UVToolsTab()
        self._mesh_tools_tab = MeshToolsTab()
        self._prefs_tab = PreferencesTab()

        self._tabs.addTab(self._main_tab, "主要")
        self._tabs.addTab(self._refacet_tab, "重构网格")
        self._tabs.addTab(self._utilities_tab, "实用工具")
        self._tabs.addTab(self._uv_tools_tab, "UV 工具")
        self._tabs.addTab(self._mesh_tools_tab, "网格工具")
        self._tabs.addTab(self._prefs_tab, "首选项")

        main_layout.addWidget(self._tabs)

        self._bottom_label = QtWidgets.QLabel("就绪")
        self._bottom_label.setStyleSheet("color: #888; padding: 4px;")
        main_layout.addWidget(self._bottom_label)

    @property
    def main_tab(self):
        return self._main_tab

    def update_status(self, message):
        self._bottom_label.setText(message)
