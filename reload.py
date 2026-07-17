"""
Plasticity Link Maya — reload helper.
在 Maya Script Editor (Python) 中运行:
    from Plasticity_Link_Maya.reload import reload_plugin
    reload_plugin()
"""
import sys


def reload_plugin():
    import os, shutil

    # 1. 关闭旧面板
    try:
        import maya.cmds as cmds
        if cmds.workspaceControl("PlasticityLinkMayaWC", exists=True):
            cmds.workspaceControl("PlasticityLinkMayaWC", e=True, close=True)
    except Exception:
        pass

    # 2. 杀掉所有旧 scriptJob（防止 Live Refacet 等 timer 残留）
    try:
        import maya.cmds as cmds
        for job in cmds.scriptJob(listJobs=True) or []:
            cmds.scriptJob(kill=job, force=True)
    except Exception:
        pass

    # 3. 一次性清理旧 .pyc 缓存
    base = os.path.dirname(os.path.abspath(__file__))
    for root, dirs, _files in os.walk(base):
        pycache = os.path.join(root, '__pycache__')
        if os.path.exists(pycache):
            shutil.rmtree(pycache)

    # 3. 从 sys.modules 中移除所有相关模块（强制重新加载）
    for mod in list(sys.modules.keys()):
        if 'Plasticity_Link_Maya' in mod:
            del sys.modules[mod]

    # 4. 重新加载（不会生成 .pyc，因为 __init__.py 里设置了 dont_write_bytecode）
    from Plasticity_Link_Maya import main
    main.initialize()
    main.show_ui()

    print("[Plasticity Link] 重载完成。")
