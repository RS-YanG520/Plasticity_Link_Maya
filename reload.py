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

    # 2. 删除所有 .pyc/.pyo 缓存（包括 libs 子目录 + Maya 系统缓存）
    base = os.path.dirname(os.path.abspath(__file__))
    deleted = 0
    patterns = ('.pyc', '.pyo', '.nbc')
    for root, dirs, files in os.walk(base):
        pycache = os.path.join(root, '__pycache__')
        if os.path.exists(pycache):
            shutil.rmtree(pycache)
            deleted += 1
        for f in files:
            if any(f.endswith(p) for p in patterns):
                os.remove(os.path.join(root, f))
                deleted += 1
    # Also clear Maya's user cache
    try:
        user_cache = os.path.join(os.environ.get('APPDATA', ''), '..', 'Local', 'Temp', 'maya')
        if os.path.exists(user_cache):
            for root, dirs, files in os.walk(user_cache):
                for d in dirs:
                    if d == '__pycache__':
                        dp = os.path.join(root, d)
                        try:
                            shutil.rmtree(dp)
                            deleted += 1
                        except Exception:
                            pass
    except Exception:
        pass
    if deleted:
        print("[Plasticity Link] 已清理 {} 个缓存文件/目录。".format(deleted))

    # 3. 从 sys.modules 中移除所有相关模块
    for mod in list(sys.modules.keys()):
        if 'Plasticity_Link_Maya' in mod:
            del sys.modules[mod]

    # 4. 重新加载
    from Plasticity_Link_Maya import main
    main.initialize()
    main.show_ui()

    print("[Plasticity Link] 重载完成。")
