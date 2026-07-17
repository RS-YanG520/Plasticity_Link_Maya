"""
Plasticity Link Maya — GameDev-focused bridge between Plasticity CAD and Maya.

Connects to Plasticity via WebSocket (localhost:8980) to enable:
- Live Link: real-time mesh synchronization
- Refacet: parametric remeshing with preset management
- Selection/UV/Mesh tools for game-ready asset preparation.

Requires: Maya 2023+, PySide2
"""

import sys
sys.dont_write_bytecode = True  # Never create .pyc files

__version__ = (1, 0, 0)
__author__ = "Plasticity Link Maya Contributors"

PLASTICITY_SERVER_DEFAULT = "localhost:8980"
ADDON_NAME = "Plasticity_Link_Maya"

# Global state — populated by main.py on startup
plasticity_client = None  # PlasticityClient instance
scene_handler = None      # SceneHandler instance
_ui_instance = None       # Active UI widget instance
