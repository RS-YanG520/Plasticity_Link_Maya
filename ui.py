"""
Plasticity Link Maya — Qt-based Dockable UI.

Provides a dockable workspace control with tabbed panels:
- Main: Connection, Live Link, Refresh, Send to Plasticity
- Refacet: Remeshing parameters, presets
- Utilities: Selection, edge marking, painting
- UV Tools: UV operations, checker texture
- Mesh Tools: Join, separate, mirror, merge, import/export
- Preferences: Global settings
- Pinned: Quick-access pinned controls

Uses PySide2 (bundled with Maya 2023+).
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
    """Return the Maya main window as a QWidget for parenting."""
    main_window_ptr = omui.MQtUtil.mainWindow()
    return wrapInstance(int(main_window_ptr), QtWidgets.QWidget)


# ------------------------------------------------------------------
# Global UI reference
# ------------------------------------------------------------------
_dock_window = None
_ui_widget = None


def get_dock_widget():
    """Return the active UI widget for workspaceControl uiScript."""
    return _ui_widget


def on_dock_closed():
    """Callback when workspace control is closed."""
    global _ui_widget
    _ui_widget = None


def show_dockable_window():
    """Create or restore the dockable Plasticity Link panel."""
    global _dock_window, _ui_widget

    workspace_control = "PlasticityLinkMayaWC"
    if cmds.workspaceControl(workspace_control, exists=True):
        cmds.workspaceControl(workspace_control, e=True, visible=True)
        return

    # Build the Qt widget BEFORE creating workspaceControl
    _ui_widget = PlasticityLinkWidget(parent=_maya_main_window())
    _ui_widget.setObjectName("plasticity_link_widget")

    # Create workspaceControl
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

    # Embed the Qt widget into the workspace control
    try:
        import maya.OpenMayaUI as omui
        from PySide2 import QtWidgets
        from shiboken2 import wrapInstance

        ws_ptr = omui.MQtUtil.findControl(workspace_control)
        if ws_ptr:
            ws_widget = wrapInstance(int(ws_ptr), QtWidgets.QWidget)
            ws_widget.setContentsMargins(0, 0, 0, 0)
            # Find or create the layout
            if ws_widget.layout() is None:
                layout = QtWidgets.QVBoxLayout(ws_widget)
                layout.setContentsMargins(0, 0, 0, 0)
                layout.setSpacing(0)
            ws_widget.layout().addWidget(_ui_widget)
    except Exception as e:
        print("[Plasticity Link] Failed to embed widget: {}".format(e))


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
    """A collapsible panel with a toggle header."""

    def __init__(self, title="", parent=None, collapsed=False):
        super(CollapsibleSection, self).__init__(parent)
        self._title = title
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header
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

        # Content area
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
# Main Tab — Connection & Live Link
# ------------------------------------------------------------------
class MainTab(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super(MainTab, self).__init__(parent)
        self._build()

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        # ----- Connection -----
        conn_section = CollapsibleSection("Connection")
        conn_grid = QtWidgets.QGridLayout()
        conn_grid.addWidget(QtWidgets.QLabel("Server:"), 0, 0)
        self._server_field = QtWidgets.QLineEdit("localhost:8980")
        conn_grid.addWidget(self._server_field, 0, 1)

        btn_row = QtWidgets.QHBoxLayout()
        self._connect_btn = QtWidgets.QPushButton("Connect")
        self._connect_btn.clicked.connect(self._on_connect)
        btn_row.addWidget(self._connect_btn)

        self._disconnect_btn = QtWidgets.QPushButton("Disconnect")
        self._disconnect_btn.clicked.connect(self._on_disconnect)
        self._disconnect_btn.setEnabled(False)
        btn_row.addWidget(self._disconnect_btn)
        conn_grid.addLayout(btn_row, 1, 0, 1, 2)

        self._status_label = QtWidgets.QLabel("Status: Disconnected")
        conn_grid.addWidget(self._status_label, 2, 0, 1, 2)

        self._filename_label = QtWidgets.QLabel("Filename: —")
        conn_grid.addWidget(self._filename_label, 3, 0, 1, 2)
        conn_section.addLayout(conn_grid)
        layout.addWidget(conn_section)

        # ----- Live Link -----
        live_section = CollapsibleSection("Live Link")
        live_grid = QtWidgets.QGridLayout()

        self._subscribe_btn = QtWidgets.QPushButton("Subscribe All")
        self._subscribe_btn.clicked.connect(self._on_subscribe)
        self._subscribe_btn.setEnabled(False)
        live_grid.addWidget(self._subscribe_btn, 0, 0)

        self._unsubscribe_btn = QtWidgets.QPushButton("Unsubscribe All")
        self._unsubscribe_btn.clicked.connect(self._on_unsubscribe)
        self._unsubscribe_btn.setEnabled(False)
        live_grid.addWidget(self._unsubscribe_btn, 0, 1)

        self._refresh_btn = QtWidgets.QPushButton("Refresh")
        self._refresh_btn.clicked.connect(self._on_refresh)
        self._refresh_btn.setEnabled(False)
        live_grid.addWidget(self._refresh_btn, 1, 0, 1, 2)

        # Filters
        self._only_visible_cb = QtWidgets.QCheckBox("Only Visible in Plasticity")
        live_grid.addWidget(self._only_visible_cb, 2, 0, 1, 2)

        self._only_selected_cb = QtWidgets.QCheckBox("Only Selected Objects")
        live_grid.addWidget(self._only_selected_cb, 3, 0, 1, 2)

        self._only_new_cb = QtWidgets.QCheckBox("Only New Objects")
        live_grid.addWidget(self._only_new_cb, 4, 0, 1, 2)

        live_section.addLayout(live_grid)
        layout.addWidget(live_section)

        # ----- Send to Plasticity -----
        send_section = CollapsibleSection("Send to Plasticity")
        send_grid = QtWidgets.QGridLayout()

        self._send_btn = QtWidgets.QPushButton("Send Selected to Plasticity")
        self._send_btn.clicked.connect(self._on_send)
        self._send_btn.setEnabled(False)
        send_grid.addWidget(self._send_btn, 0, 0, 1, 2)

        self._send_subd_cb = QtWidgets.QCheckBox("Create Sub-D")
        self._send_subd_cb.setChecked(True)
        send_grid.addWidget(self._send_subd_cb, 1, 0)

        self._send_rounded_cb = QtWidgets.QCheckBox("Rounded Corners")
        send_grid.addWidget(self._send_rounded_cb, 1, 1)

        self._send_merge_cb = QtWidgets.QCheckBox("Merge Patches")
        self._send_merge_cb.setChecked(True)
        send_grid.addWidget(self._send_merge_cb, 2, 0, 1, 2)

        self._send_interp_cb = QtWidgets.QCheckBox("Interpolate Boundary")
        send_grid.addWidget(self._send_interp_cb, 3, 0, 1, 2)

        send_section.addLayout(send_grid)
        layout.addWidget(send_section)

        # ----- Scale -----
        scale_row = QtWidgets.QHBoxLayout()
        scale_row.addWidget(QtWidgets.QLabel("Unit Scale:"))
        self._scale_spin = QtWidgets.QDoubleSpinBox()
        self._scale_spin.setRange(0.0001, 1000.0)
        self._scale_spin.setValue(1.0)
        self._scale_spin.setSingleStep(0.01)
        self._scale_spin.setDecimals(4)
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
            self._status_label.setText("Status: Connecting...")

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
            self._status_label.setText("Status: Disconnected")
            self._filename_label.setText("Filename: —")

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

    def _on_send(self):
        """Send selected objects to Plasticity."""
        from . import operators
        operators.set_send_options(
            create_subd=self._send_subd_cb.isChecked(),
            merge_patches=self._send_merge_cb.isChecked(),
            interpolate_boundary=self._send_interp_cb.isChecked(),
        )
        operators.send_to_plasticity()

    def update_status(self, connected, filename=None):
        if connected:
            self._status_label.setText("Status: Connected")
            self._connect_btn.setEnabled(False)
            self._disconnect_btn.setEnabled(True)
            self._subscribe_btn.setEnabled(True)
            self._refresh_btn.setEnabled(True)
            self._send_btn.setEnabled(True)
            if filename:
                self._filename_label.setText("Filename: {}".format(filename))
        else:
            self._status_label.setText("Status: Disconnected")
            self._connect_btn.setEnabled(True)
            self._disconnect_btn.setEnabled(False)
            self._subscribe_btn.setEnabled(False)
            self._unsubscribe_btn.setEnabled(False)
            self._refresh_btn.setEnabled(False)
            self._send_btn.setEnabled(False)


# ------------------------------------------------------------------
# Refacet Tab — Remeshing Parameters
# ------------------------------------------------------------------
class RefacetTab(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super(RefacetTab, self).__init__(parent)
        self._build()

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        # Basic settings
        basic = CollapsibleSection("Basic Settings")
        basic_grid = QtWidgets.QGridLayout()

        basic_grid.addWidget(QtWidgets.QLabel("Density:"), 0, 0)
        self._density_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self._density_slider.setRange(1, 100)
        self._density_slider.setValue(1)
        self._density_slider.valueChanged.connect(self._on_density_changed)
        basic_grid.addWidget(self._density_slider, 0, 1)
        self._density_label = QtWidgets.QLabel("0.01")
        basic_grid.addWidget(self._density_label, 0, 2)

        basic_grid.addWidget(QtWidgets.QLabel("Tolerance:"), 1, 0)
        self._tolerance_spin = QtWidgets.QDoubleSpinBox()
        self._tolerance_spin.setRange(0.0001, 0.1)
        self._tolerance_spin.setValue(0.01)
        self._tolerance_spin.setSingleStep(0.001)
        self._tolerance_spin.setDecimals(6)
        basic_grid.addWidget(self._tolerance_spin, 1, 1)

        basic_grid.addWidget(QtWidgets.QLabel("Angle:"), 2, 0)
        self._angle_spin = QtWidgets.QDoubleSpinBox()
        self._angle_spin.setRange(0.1, 1.0)
        self._angle_spin.setValue(0.45)
        basic_grid.addWidget(self._angle_spin, 2, 1)

        basic_grid.addWidget(QtWidgets.QLabel("Facet Type:"), 3, 0)
        self._facet_type_combo = QtWidgets.QComboBox()
        self._facet_type_combo.addItems(["Tri", "Quad", "Ngon"])
        basic_grid.addWidget(self._facet_type_combo, 3, 1)

        basic.addLayout(basic_grid)
        layout.addWidget(basic)

        # Advanced settings (collapsed by default)
        adv = CollapsibleSection("Advanced", collapsed=True)
        adv_grid = QtWidgets.QGridLayout()

        adv_grid.addWidget(QtWidgets.QLabel("Min Width:"), 0, 0)
        self._min_width = QtWidgets.QDoubleSpinBox()
        self._min_width.setRange(0, 10)
        self._min_width.setValue(0.01)
        adv_grid.addWidget(self._min_width, 0, 1)
        self._min_width_cb = QtWidgets.QCheckBox("Enable")
        adv_grid.addWidget(self._min_width_cb, 0, 2)

        adv_grid.addWidget(QtWidgets.QLabel("Max Width:"), 1, 0)
        self._max_width = QtWidgets.QDoubleSpinBox()
        self._max_width.setRange(0.0001, 1000)
        self._max_width.setValue(1.0)
        self._max_width.setDecimals(6)
        adv_grid.addWidget(self._max_width, 1, 1)
        self._max_width_cb = QtWidgets.QCheckBox("Enable")
        adv_grid.addWidget(self._max_width_cb, 1, 2)

        adv_grid.addWidget(QtWidgets.QLabel("Edge Chord Tolerance:"), 2, 0)
        self._edge_chord = QtWidgets.QDoubleSpinBox()
        self._edge_chord.setRange(0.0001, 1.0)
        self._edge_chord.setValue(0.01)
        self._edge_chord.setDecimals(6)
        adv_grid.addWidget(self._edge_chord, 2, 1)

        adv_grid.addWidget(QtWidgets.QLabel("Edge Angle Tolerance:"), 3, 0)
        self._edge_angle = QtWidgets.QDoubleSpinBox()
        self._edge_angle.setRange(0.1, 1.0)
        self._edge_angle.setValue(0.45)
        adv_grid.addWidget(self._edge_angle, 3, 1)

        adv_grid.addWidget(QtWidgets.QLabel("Face Plane Tolerance:"), 4, 0)
        self._face_plane = QtWidgets.QDoubleSpinBox()
        self._face_plane.setRange(0.0001, 1.0)
        self._face_plane.setValue(0.01)
        self._face_plane.setDecimals(6)
        adv_grid.addWidget(self._face_plane, 4, 1)

        adv_grid.addWidget(QtWidgets.QLabel("Face Angle Tolerance:"), 5, 0)
        self._face_angle = QtWidgets.QDoubleSpinBox()
        self._face_angle.setRange(0.1, 1.0)
        self._face_angle.setValue(0.45)
        adv_grid.addWidget(self._face_angle, 5, 1)

        self._convex_cb = QtWidgets.QCheckBox("Convex Ngons Only")
        adv_grid.addWidget(self._convex_cb, 6, 0, 1, 2)

        self._match_topology_cb = QtWidgets.QCheckBox("Match Topology")
        self._match_topology_cb.setChecked(True)
        adv_grid.addWidget(self._match_topology_cb, 7, 0, 1, 2)

        self._rel_bbox_cb = QtWidgets.QCheckBox("Relative to BBox")
        self._rel_bbox_cb.setChecked(True)
        adv_grid.addWidget(self._rel_bbox_cb, 8, 0, 1, 2)

        adv.addLayout(adv_grid)
        layout.addWidget(adv)

        # Actions
        actions = CollapsibleSection("Actions")
        actions_layout = QtWidgets.QVBoxLayout()

        self._refacet_btn = QtWidgets.QPushButton("Refacet Selected")
        self._refacet_btn.clicked.connect(self._on_refacet)
        actions_layout.addWidget(self._refacet_btn)

        self._live_refacet_cb = QtWidgets.QCheckBox("Live Refacet")
        actions_layout.addWidget(self._live_refacet_cb)

        actions.addLayout(actions_layout)
        layout.addWidget(actions)

        layout.addStretch()

    def _on_density_changed(self, value):
        density = value / 100.0
        self._density_label.setText("{:.2f}".format(density))
        # Auto-update tolerance and angle based on density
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

    def _get_params(self):
        facet_type_map = {"Tri": "TRI", "Quad": "QUAD", "Ngon": "NGON"}
        return {
            "tolerance": self._tolerance_spin.value(),
            "angle": self._angle_spin.value(),
            "facet_tri_or_ngon": facet_type_map[self._facet_type_combo.currentText()],
            "match_topology": self._match_topology_cb.isChecked(),
            "relative_to_bbox": self._rel_bbox_cb.isChecked(),
        }


# ------------------------------------------------------------------
# Utilities Tab — Selection & Marking
# ------------------------------------------------------------------
class UtilitiesTab(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super(UtilitiesTab, self).__init__(parent)
        self._build()

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        # Selection tools
        sel_section = CollapsibleSection("Selection Tools")
        sel_layout = QtWidgets.QVBoxLayout()

        btn_select_faces = QtWidgets.QPushButton("Select Plasticity Face(s)")
        btn_select_faces.clicked.connect(self._on_select_faces)
        sel_layout.addWidget(btn_select_faces)

        btn_select_edges = QtWidgets.QPushButton("Select Plasticity Edges")
        btn_select_edges.clicked.connect(self._on_select_edges)
        sel_layout.addWidget(btn_select_edges)

        btn_auto_mark = QtWidgets.QPushButton("Auto Mark Edges")
        btn_auto_mark.clicked.connect(self._on_auto_mark)
        sel_layout.addWidget(btn_auto_mark)

        self._select_fillets_cb = QtWidgets.QCheckBox("Select Adjacent Fillets")
        sel_layout.addWidget(self._select_fillets_cb)

        sel_section.addLayout(sel_layout)
        layout.addWidget(sel_section)

        # Paint tools
        paint_section = CollapsibleSection("Paint Tools")
        paint_layout = QtWidgets.QVBoxLayout()

        btn_paint = QtWidgets.QPushButton("Paint Plasticity Faces")
        btn_paint.clicked.connect(self._on_paint_faces)
        paint_layout.addWidget(btn_paint)

        paint_section.addLayout(paint_layout)
        layout.addWidget(paint_section)

        layout.addStretch()

    def _on_select_faces(self):
        from . import operators
        operators.select_by_plasticity_face_id()

    def _on_select_edges(self):
        from . import operators
        operators.select_plasticity_edge_boundaries()

    def _on_auto_mark(self):
        from . import operators
        operators.auto_mark_edges()

    def _on_paint_faces(self):
        from . import operators
        operators.paint_plasticity_faces()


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

        # Unwrap
        unwrap_section = CollapsibleSection("Unwrap")
        unwrap_layout = QtWidgets.QVBoxLayout()

        self._unwrap_btn = QtWidgets.QPushButton("Auto Unwrap")
        self._unwrap_btn.clicked.connect(self._on_unwrap)
        unwrap_layout.addWidget(self._unwrap_btn)

        self._pack_btn = QtWidgets.QPushButton("Pack UV Islands")
        self._pack_btn.clicked.connect(self._on_pack)
        unwrap_layout.addWidget(self._pack_btn)

        self._relax_btn = QtWidgets.QPushButton("Relax UVs")
        self._relax_btn.clicked.connect(self._on_relax)
        unwrap_layout.addWidget(self._relax_btn)

        unwrap_section.addLayout(unwrap_layout)
        layout.addWidget(unwrap_section)

        # Checker Texture
        checker_section = CollapsibleSection("Checker Texture")
        checker_layout = QtWidgets.QVBoxLayout()

        self._assign_checker_btn = QtWidgets.QPushButton("Assign UV Checker")
        self._assign_checker_btn.clicked.connect(self._on_assign_checker)
        checker_layout.addWidget(self._assign_checker_btn)

        self._remove_checker_btn = QtWidgets.QPushButton("Remove Checker Material")
        self._remove_checker_btn.clicked.connect(self._on_remove_checker)
        checker_layout.addWidget(self._remove_checker_btn)

        checker_section.addLayout(checker_layout)
        layout.addWidget(checker_section)

        # Management
        mgmt_section = CollapsibleSection("Management")
        mgmt_layout = QtWidgets.QVBoxLayout()

        self._sel_no_uvs_btn = QtWidgets.QPushButton("Select Objects Without UVs")
        self._sel_no_uvs_btn.clicked.connect(self._on_sel_no_uvs)
        mgmt_layout.addWidget(self._sel_no_uvs_btn)

        self._remove_uvs_btn = QtWidgets.QPushButton("Remove UVs From Selected")
        self._remove_uvs_btn.clicked.connect(self._on_remove_uvs)
        mgmt_layout.addWidget(self._remove_uvs_btn)

        self._remove_mats_btn = QtWidgets.QPushButton("Remove Materials")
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

        # Selection
        sel_section = CollapsibleSection("Selection")
        sel_layout = QtWidgets.QVBoxLayout()

        self._sel_similar_btn = QtWidgets.QPushButton("Select Similar Geometry")
        self._sel_similar_btn.clicked.connect(self._on_sel_similar)
        sel_layout.addWidget(self._sel_similar_btn)

        self._sel_ngons_btn = QtWidgets.QPushButton("Select Meshes with Ngons")
        self._sel_ngons_btn.clicked.connect(self._on_sel_ngons)
        sel_layout.addWidget(self._sel_ngons_btn)

        sel_section.addLayout(sel_layout)
        layout.addWidget(sel_section)

        # Join / Merge
        join_section = CollapsibleSection("Join / Merge")
        join_layout = QtWidgets.QVBoxLayout()

        self._join_btn = QtWidgets.QPushButton("Join Selected")
        self._join_btn.clicked.connect(self._on_join)
        join_layout.addWidget(self._join_btn)

        self._separate_btn = QtWidgets.QPushButton("Separate Selected")
        self._separate_btn.clicked.connect(self._on_separate)
        join_layout.addWidget(self._separate_btn)

        self._merge_btn = QtWidgets.QPushButton("Merge Non-overlapping Meshes")
        self._merge_btn.clicked.connect(self._on_merge)
        join_layout.addWidget(self._merge_btn)

        join_section.addLayout(join_layout)
        layout.addWidget(join_section)

        # Mirror
        mirror_section = CollapsibleSection("Mirror")
        mirror_layout = QtWidgets.QVBoxLayout()

        mirror_row = QtWidgets.QHBoxLayout()
        self._mirror_axis = QtWidgets.QComboBox()
        self._mirror_axis.addItems(["X", "Y", "Z"])
        mirror_row.addWidget(QtWidgets.QLabel("Axis:"))
        mirror_row.addWidget(self._mirror_axis)
        mirror_layout.addLayout(mirror_row)

        self._mirror_btn = QtWidgets.QPushButton("Mirror Selected")
        self._mirror_btn.clicked.connect(self._on_mirror)
        mirror_layout.addWidget(self._mirror_btn)

        mirror_section.addLayout(mirror_layout)
        layout.addWidget(mirror_section)

        # History / Cleanup
        cleanup_section = CollapsibleSection("History / Cleanup")
        cleanup_layout = QtWidgets.QVBoxLayout()

        self._del_hist_btn = QtWidgets.QPushButton("Delete History (Selected)")
        self._del_hist_btn.clicked.connect(self._on_delete_history)
        cleanup_layout.addWidget(self._del_hist_btn)

        self._bake_hist_btn = QtWidgets.QPushButton("Bake History (Selected)")
        self._bake_hist_btn.clicked.connect(self._on_bake_history)
        cleanup_layout.addWidget(self._bake_hist_btn)

        cleanup_section.addLayout(cleanup_layout)
        layout.addWidget(cleanup_section)

        # Import / Export
        io_section = CollapsibleSection("Import / Export")
        io_layout = QtWidgets.QVBoxLayout()

        io_btn_row = QtWidgets.QHBoxLayout()
        self._import_fbx_btn = QtWidgets.QPushButton("Import FBX")
        self._import_fbx_btn.clicked.connect(self._on_import_fbx)
        io_btn_row.addWidget(self._import_fbx_btn)

        self._export_fbx_btn = QtWidgets.QPushButton("Export FBX")
        self._export_fbx_btn.clicked.connect(self._on_export_fbx)
        io_btn_row.addWidget(self._export_fbx_btn)
        io_layout.addLayout(io_btn_row)

        io_btn_row2 = QtWidgets.QHBoxLayout()
        self._import_obj_btn = QtWidgets.QPushButton("Import OBJ")
        self._import_obj_btn.clicked.connect(self._on_import_obj)
        io_btn_row2.addWidget(self._import_obj_btn)

        self._export_obj_btn = QtWidgets.QPushButton("Export OBJ")
        self._export_obj_btn.clicked.connect(self._on_export_obj)
        io_btn_row2.addWidget(self._export_obj_btn)
        io_layout.addLayout(io_btn_row2)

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

        general = CollapsibleSection("General")
        general_grid = QtWidgets.QGridLayout()

        general_grid.addWidget(QtWidgets.QLabel("FBX Backend:"), 0, 0)
        self._fbx_backend = QtWidgets.QComboBox()
        self._fbx_backend.addItems(["Maya FBX", "Maya Built-in"])
        general_grid.addWidget(self._fbx_backend, 0, 1)

        general_grid.addWidget(QtWidgets.QLabel("Transform Control:"), 1, 0)
        self._transform_mode = QtWidgets.QComboBox()
        self._transform_mode.addItems(["Plasticity", "Maya"])
        general_grid.addWidget(self._transform_mode, 1, 1)

        general.addLayout(general_grid)
        layout.addWidget(general)
        layout.addStretch()


# ------------------------------------------------------------------
# Main Widget with Tabs
# ------------------------------------------------------------------
class PlasticityLinkWidget(QtWidgets.QWidget):
    """Top-level widget containing all tabbed panels."""

    def __init__(self, parent=None):
        super(PlasticityLinkWidget, self).__init__(parent)
        self.setWindowTitle("Plasticity Link Maya v1.0.0")
        self.setMinimumWidth(340)
        self.setMinimumHeight(500)

        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Tab bar
        self._tabs = QtWidgets.QTabWidget()

        # Create tab pages
        self._main_tab = MainTab()
        self._refacet_tab = RefacetTab()
        self._utilities_tab = UtilitiesTab()
        self._uv_tools_tab = UVToolsTab()
        self._mesh_tools_tab = MeshToolsTab()
        self._prefs_tab = PreferencesTab()

        # Add tabs
        self._tabs.addTab(self._main_tab, "Main")
        self._tabs.addTab(self._refacet_tab, "Refacet")
        self._tabs.addTab(self._utilities_tab, "Utilities")
        self._tabs.addTab(self._uv_tools_tab, "UV Tools")
        self._tabs.addTab(self._mesh_tools_tab, "Mesh Tools")
        self._tabs.addTab(self._prefs_tab, "Preferences")

        main_layout.addWidget(self._tabs)

        # Bottom status
        self._bottom_label = QtWidgets.QLabel("Ready")
        self._bottom_label.setStyleSheet("color: #888; padding: 4px;")
        main_layout.addWidget(self._bottom_label)

    @property
    def main_tab(self):
        return self._main_tab

    def update_status(self, message):
        self._bottom_label.setText(message)
