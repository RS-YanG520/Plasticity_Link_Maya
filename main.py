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
    # Check if our button already exists in any shelf
    all_buttons = cmds.shelfButton("plasticity_link_btn", q=True, exists=True) or []
    try:
        if cmds.shelfButton("plasticity_link_btn", exists=True):
            return "plasticity_link_btn"
    except Exception:
        pass

    # Search for existing button by scanning shelves
    gShelfTopLevel = mel.eval("$tmp = $gShelfTopLevel")
    if not gShelfTopLevel:
        print("[Plasticity Link] Could not find Maya shelf.")
        return None

    # Get all shelf tabs
    try:
        tab_names = cmds.shelfTabLayout(gShelfTopLevel, q=True, childArray=True)
    except Exception:
        tab_names = []

    # Try each tab's shelf layout
    for tab_name in (tab_names or []):
        try:
            tab_children = cmds.shelfTabLayout(tab_name, q=True, childArray=True) or []
            shelf_layout = None
            for child in tab_children:
                if cmds.objectTypeUI(child) == "shelfLayout":
                    shelf_layout = child
                    break
            if not shelf_layout:
                continue
            buttons = cmds.shelfLayout(shelf_layout, q=True, childArray=True) or []
            for btn in buttons:
                try:
                    if cmds.shelfButton(btn, q=True, annotation=True) == PLUGIN_NAME:
                        return btn
                except Exception:
                    continue
        except Exception:
            continue

    # Get the active tab's shelf layout for creating the button
    try:
        active_tab = cmds.shelfTabLayout(gShelfTopLevel, q=True, selectTab=True)
    except Exception:
        active_tab = tab_names[0] if tab_names else None

    if not active_tab:
        print("[Plasticity Link] Could not determine active shelf tab.")
        return None

    tab_children = cmds.shelfTabLayout(active_tab, q=True, childArray=True) or []
    shelf_layout = None
    for child in tab_children:
        if cmds.objectTypeUI(child) == "shelfLayout":
            shelf_layout = child
            break

    if not shelf_layout:
        print("[Plasticity Link] Could not find shelf layout.")
        return None

    btn = cmds.shelfButton(
        "plasticity_link_btn",
        annotation=PLUGIN_NAME,
        label=SHELF_LABEL,
        image="render_network.png",
        imageOverlayLabel=SHELF_LABEL[:4],
        command="from Plasticity_Link_Maya import main; main.show_ui()",
        parent=shelf_layout,
    )
    print("[Plasticity Link] Shelf button installed.")
    return btn


# ------------------------------------------------------------------
# Menu
# ------------------------------------------------------------------
def install_menu():
    """Add Plasticity Link menu to the Maya main window."""
    main_window = _maya_main_window()
    if not main_window:
        return

    # Check if menu already exists
    menu_path = "MayaWindow|{}".format(MENU_NAME)
    if cmds.menu(MENU_NAME, exists=True):
        cmds.deleteUI(menu_path)

    cmds.menu(
        MENU_NAME,
        label="Plasticity",
        parent=mel.eval("$tmp = $gMainWindow"),
        tearOff=True,
    )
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

    Creates singletons for client and handler. Called automatically
    on first import or can be called explicitly.
    """
    from . import handler as handler_mod
    from . import client as client_mod
    import Plasticity_Link_Maya as pkg

    # Create handler first, then client (client needs handler ref)
    scene_handler = handler_mod.SceneHandler()
    plasticity_client = client_mod.PlasticityClient(scene_handler)

    # Store in package globals (plasticity_client/scene_handler defined in __init__.py as None)
    pkg.scene_handler = scene_handler
    pkg.plasticity_client = plasticity_client
    pkg._ui_instance = None

    install_shelf_button()
    install_menu()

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
