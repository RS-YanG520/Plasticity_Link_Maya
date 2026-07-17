"""
Plasticity Link Maya — reload helper.
在 Maya Script Editor (Python) 中运行:
    from Plasticity_Link_Maya.reload import reload_plugin
    reload_plugin()
"""
import sys


def reload_plugin():
    # 1. 关闭旧面板
    try:
        import maya.cmds as cmds
        if cmds.workspaceControl("PlasticityLinkMayaWC", exists=True):
            cmds.workspaceControl("PlasticityLinkMayaWC", e=True, close=True)
    except Exception:
        pass

    # 2. 从 sys.modules 中移除所有相关模块（强制重新加载）
    for mod in list(sys.modules.keys()):
        if 'Plasticity_Link_Maya' in mod:
            del sys.modules[mod]

    # 3. 重新加载
    from Plasticity_Link_Maya import main
    main.initialize()
    main.show_ui()

    print("[Plasticity Link] 重载完成。")
