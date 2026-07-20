"""
Plasticity Link Maya — Entry Point.

Provides the shelf button, menu registration, and UI launch functionality.
This is the primary module users import to start using the plugin.

Usage:
    from Plasticity_Link_Maya import main
    main.show_ui()      # Launch the dockable panel
    main.install()      # Install shelf button and menu
"""

import os
import sys

import maya.cmds as cmds
import maya.mel as mel
import maya.utils
from maya import OpenMayaUI as omui
from PySide2 import QtWidgets
from shiboken2 import wrapInstance


PLUGIN_NAME = "Plasticity Link Maya"
_BLENDER_JOB = None


_watch_count = 0


def _blender_watch_tick():
    """Check for trigger file from Blender bridge addon."""
    global _watch_count
    import os, tempfile
    trigger = os.path.join(tempfile.gettempdir(), "blender_maya_trigger.txt")
    fbx_path = os.path.join(tempfile.gettempdir(), "blender_to_maya.fbx")
    _watch_count += 1
    if _watch_count == 1:
        print("[Plasticity Link] Blender watcher started (trigger: {})".format(trigger))
    try:
        if os.path.exists(trigger):
            os.remove(trigger)
            if os.path.exists(fbx_path):
                import maya.cmds as cmds
                if not cmds.pluginInfo("fbxmaya", q=True, loaded=True):
                    cmds.loadPlugin("fbxmaya")
                # Snapshot existing objects before import
                before = set(cmds.ls(type="transform", long=True))
                cmds.file(fbx_path, i=True, type="FBX", ignoreVersion=True,
                          mergeNamespacesOnClash=False)
                after = set(cmds.ls(type="transform", long=True))
                new_objs = after - before
                # Replace existing objects with same name
                for new in list(new_objs):
                    short = new.split("|")[-1]
                    for old in before:
                        old_short = old.split("|")[-1]
                        if old_short == short and old != new:
                            # Copy shape from new to old
                            new_shape = cmds.listRelatives(new, shapes=True, ni=True)
                            old_shape = cmds.listRelatives(old, shapes=True, ni=True)
                            if new_shape and old_shape:
                                try:
                                    cmds.select([new, old], r=True)
                                    # Transfer shape: delete old shape, parent new shape under old
                                    cmds.parent(new_shape[0], old, r=True, s=True)
                                    cmds.delete(old_shape[0])
                                    cmds.delete(new)
                                    new_objs.discard(new)
                                    break
                                except Exception:
                                    pass
                print("[Plasticity Link] Updated from Blender ({} objects).".format(len(new_objs)))
    except Exception as e:
        print("[Plasticity Link] Blender watcher error: {}".format(e))


def _start_blender_watcher():
    """Start an idleEvent scriptJob to watch for Blender exports."""
    global _BLENDER_JOB
    try:
        import maya.cmds as cmds
        if _BLENDER_JOB is not None:
            cmds.scriptJob(kill=_BLENDER_JOB, force=True)
        _BLENDER_JOB = cmds.scriptJob(
            idleEvent=_blender_watch_tick, killWithScene=False)
    except Exception:
        pass
PLUGIN_VERSION = "1.0.0"
SHELF_LABEL = "Plasticity"
MENU_NAME = "plasticity_link_menu"
WORKSPACE_CONTROL = "PlasticityLinkMayaWC"


# ------------------------------------------------------------------
# Maya Main Window Helper
# ------------------------------------------------------------------
def _maya_main_window():
    """Return the Maya main window as a QWidget."""
    main_window_ptr = omui.MQtUtil.mainWindow()
    if main_window_ptr is not None:
        return wrapInstance(int(main_window_ptr), QtWidgets.QWidget)
    return None


# ------------------------------------------------------------------
# Shelf Button
# ------------------------------------------------------------------
def install_shelf_button():
    """Create a shelf button to launch the Plasticity Link UI."""
    # Already exists?
    try:
        if cmds.shelfButton("plasticity_link_btn", exists=True):
            return "plasticity_link_btn"
    except Exception:
        pass

    try:
        gShelfTopLevel = mel.eval("$tmp = $gShelfTopLevel")
        if not gShelfTopLevel:
            return None

        # Get selected tab name, then build full path
        active_tab = cmds.shelfTabLayout(gShelfTopLevel, q=True, selectTab=True)
        full_tab = "{}|{}".format(gShelfTopLevel, active_tab)
        tab_children = cmds.shelfTabLayout(full_tab, q=True, childArray=True) or []

        shelf_layout = None
        for child in tab_children:
            if cmds.objectTypeUI(child) == "shelfLayout":
                shelf_layout = child
                break

        if not shelf_layout:
            return None

        cmds.shelfButton(
            "plasticity_link_btn",
            annotation=PLUGIN_NAME,
            label=SHELF_LABEL,
            image="render_network.png",
            imageOverlayLabel=SHELF_LABEL[:4],
            command="from Plasticity_Link_Maya import main; main.show_ui()",
            parent=shelf_layout,
        )
        print("[Plasticity Link] Shelf button installed.")
        return "plasticity_link_btn"
    except Exception as e:
        return None


# ------------------------------------------------------------------
# Menu
# ------------------------------------------------------------------
def install_menu():
    """Add Plasticity Link menu to the Maya main window."""
    try:
        if cmds.menu(MENU_NAME, exists=True):
            cmds.deleteUI(MENU_NAME)
    except Exception:
        pass

    try:
        cmds.menu(
            MENU_NAME,
            label="Plasticity",
            parent="MayaWindow",
            tearOff=True,
        )
    except Exception as e:
        print("[Plasticity Link] Menu creation skipped: {}".format(e))
        return
    cmds.menuItem(
        label="Open Plasticity Link Panel...",
        command="from Plasticity_Link_Maya import main; main.show_ui()",
        parent=MENU_NAME,
    )
    cmds.menuItem(divider=True, parent=MENU_NAME)
    cmds.menuItem(
        label="Connect to Plasticity",
        command="from Plasticity_Link_Maya import main; main._menu_connect()",
        parent=MENU_NAME,
    )
    cmds.menuItem(
        label="Disconnect from Plasticity",
        command="from Plasticity_Link_Maya import main; main._menu_disconnect()",
        parent=MENU_NAME,
    )
    cmds.menuItem(
        label="Refresh All",
        command="from Plasticity_Link_Maya import main; main._menu_refresh()",
        parent=MENU_NAME,
    )
    print("[Plasticity Link] Menu installed.")


def _menu_connect():
    from . import plasticity_client
    if plasticity_client and not plasticity_client.connected:
        plasticity_client.connect("localhost:8980")


def _menu_disconnect():
    from . import plasticity_client
    if plasticity_client:
        plasticity_client.disconnect()


def _menu_refresh():
    from . import plasticity_client
    if plasticity_client and plasticity_client.connected:
        plasticity_client.list_all()


# ------------------------------------------------------------------
# UI Launch
# ------------------------------------------------------------------
def show_ui():
    """Show or focus the Plasticity Link dockable panel.

    This is the main entry point called from the shelf button.
    """
    import importlib
    from . import ui as ui_mod

    # Reload for development convenience
    importlib.reload(ui_mod)

    ui_mod.show_dockable_window()
    print("[Plasticity Link] UI launched.")


# ------------------------------------------------------------------
# Initialize / Uninitialize
# ------------------------------------------------------------------
def initialize():
    """Initialize the Plasticity Link plugin.

    Creates singletons for client and handler.
    """
    from . import handler as handler_mod
    from . import client as client_mod
    import Plasticity_Link_Maya as pkg

    # Always create singletons first (critical path)
    scene_handler = handler_mod.SceneHandler()
    plasticity_client = client_mod.PlasticityClient(scene_handler)
    pkg.scene_handler = scene_handler
    pkg.plasticity_client = plasticity_client
    pkg._ui_instance = None

    # Start Blender bridge watcher (non-critical)
    _start_blender_watcher()

    # Non-critical: shelf button and menu are nice-to-have
    try:
        install_shelf_button()
    except Exception:
        pass  # Shelf button is optional

    try:
        install_menu()
    except Exception:
        pass

    print("[Plasticity Link] v{} initialized.".format(PLUGIN_VERSION))


def uninitialize():
    """Clean up the Plasticity Link plugin."""
    import Plasticity_Link_Maya as pkg

    if pkg.plasticity_client:
        try:
            pkg.plasticity_client.disconnect()
        except Exception:
            pass
        pkg.plasticity_client = None

    pkg.scene_handler = None
    pkg._ui_instance = None

    # Remove shelf button
    try:
        if cmds.shelfButton("plasticity_link_btn", exists=True):
            cmds.deleteUI("plasticity_link_btn")
    except Exception:
        pass

    # Remove menu
    if cmds.menu(MENU_NAME, exists=True):
        cmds.deleteUI(MENU_NAME)

    # Close UI
    if cmds.workspaceControl(WORKSPACE_CONTROL, exists=True):
        cmds.workspaceControl(WORKSPACE_CONTROL, e=True, close=True)

    print("[Plasticity Link] Uninitialized.")


# ------------------------------------------------------------------
# Auto-initialize on first import
# ------------------------------------------------------------------
_initialized = False


def _auto_init():
    global _initialized
    if not _initialized:
        initialize()
        _initialized = True
