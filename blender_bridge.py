# Plasticity Link Maya - Blender Bridge Addon
# Paste this entire script into Blender's Scripting workspace and click Run.
# Or install as an addon via Edit -> Preferences -> Add-ons -> Install.
#
# Once running, it watches for files sent from Maya and auto-imports them.

bl_info = {
    "name": "Maya Link Bridge",
    "blender": (4, 2, 0),
    "category": "Import-Export",
}

import bpy
import os
import time

WATCH_FILE = os.path.join(os.environ.get("TEMP", "/tmp"), "maya_blender_trigger.txt")
FBX_FILE = os.path.join(os.environ.get("TEMP", "/tmp"), "maya_to_blender.fbx")


def watch_trigger():
    """Timer callback: check for trigger file from Maya."""
    if os.path.exists(WATCH_FILE):
        try:
            with open(WATCH_FILE, 'r') as f:
                content = f.read().strip()
            os.remove(WATCH_FILE)

            if os.path.exists(FBX_FILE):
                # Check if add SubSurf
                add_subd = "subd" in content.lower()
                bpy.ops.import_scene.fbx(filepath=FBX_FILE)
                if add_subd:
                    for obj in bpy.context.selected_objects:
                        if obj.type == 'MESH':
                            mod = obj.modifiers.new(name="Subdivision", type='SUBSURF')
                            mod.levels = 2
                            mod.render_levels = 3
                bpy.ops.view3d.view_all(center=False)
                print("[Maya Link] Imported FBX from Maya.")
        except Exception as e:
            print("[Maya Link] Error: {}".format(e))
    return 1.0  # Check again in 1 second


def register():
    if not bpy.app.timers.is_registered(watch_trigger):
        bpy.app.timers.register(watch_trigger, persistent=True)
    print("[Maya Link] Bridge active — watching for Maya exports...")


def unregister():
    if bpy.app.timers.is_registered(watch_trigger):
        bpy.app.timers.unregister(watch_trigger)


if __name__ == "__main__":
    register()
