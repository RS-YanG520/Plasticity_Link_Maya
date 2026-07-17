"""
Plasticity Link Maya — Preferences & Persistence.

Uses Maya optionVars for simple key-value settings and JSON files
for complex data like Refacet presets.

Module-level SettingsStore instance provides thread-safe access.
"""

import json
import os

import maya.cmds as cmds


# ------------------------------------------------------------------
# Paths
# ------------------------------------------------------------------
def _maya_user_dir():
    """Get Maya's user preferences directory."""
    return cmds.internalVar(userPrefDir=True)


def _presets_dir():
    """Get or create the presets directory for this addon."""
    path = os.path.join(_maya_user_dir(), "presets", "Plasticity_Link_Maya")
    if not os.path.exists(path):
        os.makedirs(path)
    return path


# ------------------------------------------------------------------
# SettingsStore
# ------------------------------------------------------------------
class SettingsStore:
    """Key-value storage backed by Maya optionVars.

    All keys are prefixed with 'plasticity_link_' to avoid collisions.
    """

    PREFIX = "plasticity_link_"

    def get(self, name, default=None):
        """Get a setting value, returning default if not set."""
        key = self.PREFIX + name
        try:
            if cmds.optionVar(exists=key):
                val = cmds.optionVar(q=key)
                # optionVar returns lists for some types
                if isinstance(val, list) and len(val) == 1:
                    return val[0]
                return val
        except Exception:
            pass
        return default

    def set(self, name, value):
        """Set a setting value."""
        key = self.PREFIX + name
        try:
            if isinstance(value, bool):
                cmds.optionVar(iv=(key, int(value)))
            elif isinstance(value, int):
                cmds.optionVar(iv=(key, value))
            elif isinstance(value, float):
                cmds.optionVar(fv=(key, value))
            else:
                cmds.optionVar(sv=(key, str(value)))
        except Exception as e:
            print("[Plasticity Link] Failed to save optionVar '{}': {}".format(name, e))

    def delete(self, name):
        """Remove a setting."""
        key = self.PREFIX + name
        try:
            if cmds.optionVar(exists=key):
                cmds.optionVar(remove=key)
        except Exception:
            pass

    def __getitem__(self, name):
        return self.get(name)

    def __setitem__(self, name, value):
        self.set(name, value)

    def __delitem__(self, name):
        self.delete(name)

    def __contains__(self, name):
        return cmds.optionVar(exists=self.PREFIX + name)


# ------------------------------------------------------------------
# Refacet Presets (JSON persistence)
# ------------------------------------------------------------------
PRESET_FILE_NAME = "refacet_presets.json"


def _presets_file_path():
    return os.path.join(_presets_dir(), PRESET_FILE_NAME)


def load_refacet_presets():
    """Load Refacet presets from JSON file. Returns list of dicts."""
    path = _presets_file_path()
    if not os.path.exists(path):
        return []
    try:
        with open(path, 'r') as f:
            presets = json.load(f)
        if not isinstance(presets, list):
            return []
        return presets
    except Exception:
        return []


def save_refacet_presets(presets):
    """Save Refacet presets to JSON file."""
    path = _presets_file_path()
    try:
        with open(path, 'w') as f:
            json.dump(presets, f, indent=2)
        return True
    except Exception as e:
        print("[Plasticity Link] Failed to save presets: {}".format(e))
        return False


# ------------------------------------------------------------------
# Refacet Preset Data Class
# ------------------------------------------------------------------
class RefacetPreset:
    """Represents a single Refacet parameter preset."""

    def __init__(self, name="New Preset", **kwargs):
        self.name = name
        self.density = kwargs.get("density", 0.01)
        self.tolerance = kwargs.get("tolerance", 0.01)
        self.angle = kwargs.get("angle", 0.45)
        self.facet_tri_or_ngon = kwargs.get("facet_tri_or_ngon", "TRI")
        self.min_width = kwargs.get("min_width", 0.01)
        self.min_width_enabled = kwargs.get("min_width_enabled", False)
        self.max_width = kwargs.get("max_width", 1.0)
        self.max_width_enabled = kwargs.get("max_width_enabled", False)
        self.edge_chord_tolerance = kwargs.get("edge_chord_tolerance", 0.01)
        self.edge_angle_tolerance = kwargs.get("edge_angle_tolerance", 0.45)
        self.face_plane_tolerance = kwargs.get("face_plane_tolerance", 0.01)
        self.face_angle_tolerance = kwargs.get("face_angle_tolerance", 0.45)
        self.plane_angle = kwargs.get("plane_angle", 0.1)
        self.convex_ngons_only = kwargs.get("convex_ngons_only", False)
        self.match_topology = kwargs.get("match_topology", True)
        self.relative_to_bbox = kwargs.get("relative_to_bbox", True)
        self.curve_max_length = kwargs.get("curve_max_length", 0.0)
        self.curve_max_length_enabled = kwargs.get("curve_max_length_enabled", False)

    def to_dict(self):
        return {
            "name": self.name,
            "density": self.density,
            "tolerance": self.tolerance,
            "angle": self.angle,
            "facet_tri_or_ngon": self.facet_tri_or_ngon,
            "min_width": self.min_width,
            "min_width_enabled": self.min_width_enabled,
            "max_width": self.max_width,
            "max_width_enabled": self.max_width_enabled,
            "edge_chord_tolerance": self.edge_chord_tolerance,
            "edge_angle_tolerance": self.edge_angle_tolerance,
            "face_plane_tolerance": self.face_plane_tolerance,
            "face_angle_tolerance": self.face_angle_tolerance,
            "plane_angle": self.plane_angle,
            "convex_ngons_only": self.convex_ngons_only,
            "match_topology": self.match_topology,
            "relative_to_bbox": self.relative_to_bbox,
            "curve_max_length": self.curve_max_length,
            "curve_max_length_enabled": self.curve_max_length_enabled,
        }

    @classmethod
    def from_dict(cls, d):
        return cls(**d)


# ------------------------------------------------------------------
# Module-level singleton
# ------------------------------------------------------------------
settings = SettingsStore()
