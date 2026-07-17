"""
Plasticity Link Maya — 一键重载脚本.
在 Maya Script Editor (Python) 中运行:
    from Plasticity_Link_Maya.reload import reload_plugin
    reload_plugin()
"""
import os
import shutil
import sys


def reload_plugin():
    # 1. 关闭旧面板
    try:
        import maya.cmds as cmds
        if cmds.workspaceControl("PlasticityLinkMayaWC", exists=True):
            cmds.workspaceControl("PlasticityLinkMayaWC", e=True, close=True)
    except Exception:
        pass

    # 2. 删除所有 .pyc 缓存
    base = r"D:\My Documents\maya\2023\zh_CN\scripts\Plasticity_Link_Maya"
    for root, dirs, files in os.walk(base):
        if '__pycache__' in dirs:
            shutil.rmtree(os.path.join(root, '__pycache__'))
        for f in files:
            if f.endswith('.pyc'):
                os.remove(os.path.join(root, f))

    # 3. 从 sys.modules 中移除所有相关模块
    for mod in list(sys.modules.keys()):
        if 'Plasticity_Link_Maya' in mod:
            del sys.modules[mod]

    # 4. 重新加载
    from Plasticity_Link_Maya import main
    main.initialize()
    main.show_ui()

    print("[Plasticity Link] 重载完成。")
