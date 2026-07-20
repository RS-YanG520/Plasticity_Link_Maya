"""
Maya Link Bridge — Blender Addon

Receives FBX models sent from Maya via a file-watch trigger.

Installation:
  Blender -> Edit -> Preferences -> Add-ons -> Install
  Select this .py file, enable "Maya Link Bridge".

Once enabled, it automatically watches for files sent from Maya.
No configuration needed.
"""

bl_info = {
    "name": "Maya_to_blender Bridge",
    "author": "Plasticity Link Maya",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "location": "3D Viewport > Sidebar > Maya Link",
    "description": "Auto-import FBX models sent from Maya via Plasticity Link plugin",
    "category": "Import-Export",
}

import bpy
import os

WATCH_FILE = os.path.join(os.environ.get("TEMP", "/tmp"), "maya_blender_trigger.txt")
FBX_FILE = os.path.join(os.environ.get("TEMP", "/tmp"), "maya_to_blender.fbx")
MAYA_TRIGGER = os.path.join(os.environ.get("TEMP", "/tmp"), "blender_maya_trigger.txt")
MAYA_FBX = os.path.join(os.environ.get("TEMP", "/tmp"), "blender_to_maya.fbx")


# ------------------------------------------------------------------
# File watch timer
# ------------------------------------------------------------------
def watch_trigger():
    """Check for trigger file from Maya every second."""
    if os.path.exists(WATCH_FILE):
        try:
            with open(WATCH_FILE, 'r') as f:
                content = f.read().strip()
            os.remove(WATCH_FILE)

            if os.path.exists(FBX_FILE):
                add_subd = "subd" in content.lower()
                bpy.ops.import_scene.fbx(filepath=FBX_FILE)
                if add_subd:
                    for obj in bpy.context.selected_objects:
                        if obj.type == 'MESH':
                            mod = obj.modifiers.new(name="Subdivision", type='SUBSURF')
                            mod.levels = 2
                            mod.render_levels = 3
                bpy.ops.view3d.view_all(center=False)
                print("[Maya Link] FBX imported from Maya.")
        except Exception as e:
            print("[Maya Link] Error: {}".format(e))
    return 1.0


# ------------------------------------------------------------------
# Operator: Send to Maya
# ------------------------------------------------------------------
class MAYA_OT_send_to_maya(bpy.types.Operator):
    bl_idname = "maya.send_to_maya"
    bl_label = "Send to Maya"
    bl_description = "Export selected objects as FBX and send to Maya"
    bl_options = {'REGISTER', 'UNDO'}

    apply_modifiers: bpy.props.BoolProperty(
        name="Apply Modifiers",
        description="Bake SubSurf into the exported mesh",
        default=True,
    )

    def execute(self, context):
        sel = bpy.context.selected_objects
        if not sel:
            self.report({'WARNING'}, "Nothing selected")
            return {'CANCELLED'}

        bpy.ops.export_scene.fbx(
            filepath=MAYA_FBX,
            use_selection=True,
            use_mesh_modifiers=self.apply_modifiers,
        )
        with open(MAYA_TRIGGER, 'w') as f:
            f.write("import")
        self.report({'INFO'}, "Sent {} object(s) to Maya".format(len(sel)))
        print("[Maya Link] Sent to Maya: {} object(s){}".format(
            len(sel), " (modifiers applied)" if self.apply_modifiers else ""))
        return {'FINISHED'}

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)


class MAYA_OT_send_to_maya_quick(bpy.types.Operator):
    """Quick send without dialog — uses last used settings."""
    bl_idname = "maya.send_to_maya_quick"
    bl_label = "Send to Maya (Quick)"
    bl_description = "Send without dialog, applying modifiers"

    def execute(self, context):
        sel = bpy.context.selected_objects
        if not sel:
            self.report({'WARNING'}, "Nothing selected")
            return {'CANCELLED'}

        bpy.ops.export_scene.fbx(
            filepath=MAYA_FBX,
            use_selection=True,
            use_mesh_modifiers=True,
        )
        with open(MAYA_TRIGGER, 'w') as f:
            f.write("import")
        self.report({'INFO'}, "Sent {} object(s) to Maya".format(len(sel)))
        return {'FINISHED'}


# ------------------------------------------------------------------
# UI Panel
# ------------------------------------------------------------------
class MAYA_PT_LinkPanel(bpy.types.Panel):
    bl_label = "Maya Link"
    bl_idname = "MAYA_PT_link_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Maya Link"

    def draw(self, context):
        layout = self.layout
        layout.label(text="Bridge Active", icon='LINKED')
        layout.label(text="Watching for Maya exports...")
        layout.operator("maya.send_to_maya_quick", text="Send to Maya (应用修改器)", icon='EXPORT')
        layout.operator("maya.send_to_maya", text="Send to Maya (选项...)", icon='PREFERENCES')


# ------------------------------------------------------------------
# Register / Unregister
# ------------------------------------------------------------------
def register():
    if not bpy.app.timers.is_registered(watch_trigger):
        bpy.app.timers.register(watch_trigger, persistent=True)
    bpy.utils.register_class(MAYA_PT_LinkPanel)
    bpy.utils.register_class(MAYA_OT_send_to_maya)
    bpy.utils.register_class(MAYA_OT_send_to_maya_quick)
    print("[Maya Link] Bridge active — waiting for Maya...")


def unregister():
    if bpy.app.timers.is_registered(watch_trigger):
        bpy.app.timers.unregister(watch_trigger)
    bpy.utils.unregister_class(MAYA_PT_LinkPanel)
    bpy.utils.unregister_class(MAYA_OT_send_to_maya)
    bpy.utils.unregister_class(MAYA_OT_send_to_maya_quick)
    print("[Maya Link] Bridge stopped.")


if __name__ == "__main__":
    register()
