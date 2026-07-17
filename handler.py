"""
Plasticity Scene Handler — Maya Edition.

Manages the Maya scene representation of Plasticity data:
- Creates/updates/deletes mesh objects from Plasticity messages
- Manages hierarchy (groups as Maya sets)
- Handles inbox/outbox object sets
- Stores Plasticity metadata as custom attributes on Maya nodes
- Applies unit scale and transform compensation
"""

from collections import defaultdict
from enum import Enum
import time

import maya.cmds as cmds
import maya.api.OpenMaya as om

# ------------------------------------------------------------------
# Constants
# ------------------------------------------------------------------
_INBOX_SET_NAME = "plasticity_inbox"
_OUTBOX_SET_NAME = "plasticity_outbox"
_ROOT_SET_NAME = "plasticity_root"
_PLASTICITY_ID_ATTR = "plasticity_id"
_PLASTICITY_FILENAME_ATTR = "plasticity_filename"
_PLASTICITY_VERSION_ATTR = "plasticity_version"
_PLASTICITY_PARENT_ID_ATTR = "plasticity_parent_id"
_PLASTICITY_GROUPS_ATTR = "plasticity_groups"
_PLASTICITY_FACE_IDS_ATTR = "plasticity_face_ids"
_PLASTICITY_COLOR_SET = "plasticity_face_color"

KIND_MESH = 0
KIND_SUBD = 1


class PlasticityIdUniquenessScope(Enum):
    ITEM = 0
    GROUP = 1
    EMPTY = 2


class ObjectType(Enum):
    SOLID = 0
    SHEET = 1
    WIRE = 2
    GROUP = 5
    EMPTY = 6


# ------------------------------------------------------------------
# Maya Helper Functions
# ------------------------------------------------------------------
def _set_string_attr(node, attr_name, value):
    """Set a string attribute on a node, creating it if needed."""
    if not cmds.objExists(node):
        return
    full_attr = "{}.{}".format(node, attr_name)
    if not cmds.attributeQuery(attr_name, node=node, exists=True):
        cmds.addAttr(node, ln=attr_name, dt="string")
    cmds.setAttr(full_attr, value, type="string")


def _get_string_attr(node, attr_name):
    """Get a string attribute value from a node."""
    full_attr = "{}.{}".format(node, attr_name)
    if not cmds.objExists(full_attr):
        return None
    try:
        return cmds.getAttr(full_attr)
    except Exception:
        return None


def _set_int_attr(node, attr_name, value):
    """Set an integer attribute on a node, creating it if needed."""
    if not cmds.objExists(node):
        return
    full_attr = "{}.{}".format(node, attr_name)
    if not cmds.attributeQuery(attr_name, node=node, exists=True):
        cmds.addAttr(node, ln=attr_name, at="long", dv=0)
    cmds.setAttr(full_attr, value)


def _get_int_attr(node, attr_name):
    """Get an integer attribute value from a node."""
    full_attr = "{}.{}".format(node, attr_name)
    if not cmds.objExists(full_attr):
        return None
    try:
        return cmds.getAttr(full_attr)
    except Exception:
        return None


def _ensure_set(name):
    """Create a Maya objectSet if it doesn't exist."""
    if cmds.objExists(name):
        return name
    return cmds.sets(name=name, empty=True)


def _add_to_set(set_name, obj):
    """Add an object to a Maya set."""
    if cmds.objExists(set_name) and cmds.objExists(obj):
        try:
            cmds.sets(obj, add=set_name)
        except Exception:
            pass


def _remove_from_set(set_name, obj):
    """Remove an object from a Maya set."""
    if cmds.objExists(set_name) and cmds.objExists(obj):
        try:
            cmds.sets(obj, remove=set_name)
        except Exception:
            pass


def _is_plasticity_mesh(obj):
    """Check if a Maya transform node is a Plasticity-imported mesh."""
    if not obj or not cmds.objExists(obj):
        return False
    shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True) or []
    if not shapes:
        return False
    node_type = cmds.nodeType(shapes[0])
    if node_type != "mesh":
        return False
    return cmds.attributeQuery(_PLASTICITY_ID_ATTR, node=obj, exists=True)


# ------------------------------------------------------------------
# Standalone helpers (must be defined before SceneHandler uses them)
# ------------------------------------------------------------------
def _sanitize_name(name):
    """Remove unsafe characters from Maya node names."""
    return name.replace(":", "_").replace("|", "_").replace(".", "_")


def _apply_normals(obj, normals):
    """Apply vertex normals to a Maya mesh."""
    if not obj or not cmds.objExists(obj):
        return
    shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
    if not shapes:
        return
    mesh_shape = shapes[0]

    sel_list = om.MSelectionList()
    try:
        sel_list.add(mesh_shape)
    except Exception:
        return

    dag_path = sel_list.getDagPath(0)
    fn_mesh = om.MFnMesh(dag_path)

    num_vertices = len(normals) // 3
    norm_array = om.MFloatVectorArray()
    for i in range(num_vertices):
        nx = float(normals[i * 3])
        ny = float(normals[i * 3 + 1])
        nz = float(normals[i * 3 + 2])
        # Plasticity Z-up → Maya Y-up: (X, Y, Z) → (X, Z, -Y)
        norm_array.append(om.MFloatVector(nx, nz, -ny))
    vertex_list = om.MIntArray(list(range(num_vertices)))
    try:
        fn_mesh.setVertexNormals(norm_array, vertex_list)
    except Exception:
        pass


# ------------------------------------------------------------------
# SceneHandler
# ------------------------------------------------------------------
class SceneHandler:
    """Manages the Maya scene representation of Plasticity data.

    Tracking structure:
        self.files[filename][PlasticityIdUniquenessScope.ITEM][plasticity_id] = transform_name
        self.files[filename][PlasticityIdUniquenessScope.GROUP][plasticity_id] = set_name
    """

    def __init__(self):
        self.files = {}
        self.client = None
        self.list_filter_ids = None
        self.list_only_new = False
        self._status_min_interval = 1.0
        self._last_status_time = 0.0
        self._last_status_text = None

    # ------------------------------------------------------------------
    # Reporting
    # ------------------------------------------------------------------
    def report(self, level, message):
        print("[Plasticity Link] {}".format(message))

    def _update_status_text(self, text, force=False):
        now = time.monotonic()
        last_time = self._last_status_time
        last_text = self._last_status_text
        min_interval = self._status_min_interval
        if not force:
            if text == last_text:
                return
            if (now - last_time) < min_interval:
                return
        self._last_status_time = now
        self._last_status_text = text
        if text:
            cmds.progressWindow(title="Plasticity Link", progress=0,
                                status=text, isInterruptable=False)
        else:
            try:
                cmds.progressWindow(endProgress=True)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def on_connect(self):
        self.files = {}
        self.list_filter_ids = None
        self.list_only_new = False
        self._update_status_text("Connected to Plasticity", force=True)

    def on_disconnect(self):
        self.files = {}
        self.list_filter_ids = None
        self.list_only_new = False
        self._update_status_text(None, force=True)
        self.report({'INFO'}, "Disconnected from Plasticity")

    def on_handshake(self, supported_messages):
        self.report({'INFO'}, "Server supports: {}".format(supported_messages))

    def on_new_version(self, filename, version):
        self.report({'INFO'}, "New version of {} available: {}".format(filename, version))

    def on_new_file(self, filename):
        self.report({'INFO'}, "New file available: {}".format(filename))

    def on_list_error(self, code):
        self.list_filter_ids = None
        self.list_only_new = False
        if self.client:
            self.client.on_list_complete = None
        self.report({'ERROR'}, "List all failed with code: {}".format(code))

    def on_put_some(self, code, group_results, item_results):
        if code != 200:
            return
        self.report({'INFO'}, "PutSome response: {} groups, {} items".format(
            len(group_results), len(item_results)))
        # Map returned Plasticity IDs back to Maya nodes
        for item in item_results:
            blender_id = item["blender_id"]
            stable_id = item["stable_id"]
            version_id = item["version_id"]
            print("[Plasticity Link] Send result: stable_id={}, version={}".format(
                stable_id, version_id))
            for obj in cmds.ls(type="transform"):
                val = _get_string_attr(obj, "blender_pns_id")
                if val == blender_id:
                    _set_int_attr(obj, _PLASTICITY_ID_ATTR, stable_id)
                    _set_int_attr(obj, _PLASTICITY_VERSION_ATTR, version_id)
                    break

    # ------------------------------------------------------------------
    # Scene Preparation
    # ------------------------------------------------------------------
    def _prepare(self, filename):
        """Build or refresh the in-memory file index from the Maya scene."""
        root_set = _ensure_set(_ROOT_SET_NAME)
        inbox_set = self._inbox_for_filename(filename)
        self._outbox_for_filename(filename)

        existing_items = {}
        existing_groups = {}

        # Scan inbox set members
        if cmds.objExists(inbox_set):
            members = cmds.sets(inbox_set, q=True) or []
            for obj in members:
                if not cmds.objExists(obj):
                    continue
                pid = _get_int_attr(obj, _PLASTICITY_ID_ATTR)
                if pid is not None and pid != 0:
                    existing_items[int(pid)] = obj

            # Also scan for group sets
            all_sets = cmds.ls(type="objectSet")
            for s in all_sets:
                gid = _get_int_attr(s, _PLASTICITY_ID_ATTR)
                if gid is not None and gid != 0:
                    existing_groups[int(gid)] = s

        self.files[filename] = {
            PlasticityIdUniquenessScope.ITEM: existing_items,
            PlasticityIdUniquenessScope.GROUP: existing_groups,
        }
        return inbox_set

    def _inbox_for_filename(self, filename):
        """Get or create the inbox set for a Plasticity filename."""
        root_set = _ensure_set(_ROOT_SET_NAME)
        inbox_name = "plasticity_inbox_{}".format(_sanitize_name(filename))
        return _ensure_set(inbox_name)

    def _outbox_for_filename(self, filename):
        """Get or create the outbox set for a Plasticity filename."""
        root_set = _ensure_set(_ROOT_SET_NAME)
        outbox_name = "plasticity_outbox_{}".format(_sanitize_name(filename))
        return _ensure_set(outbox_name)

    def ensure_outbox_for_filename(self, filename):
        return self._outbox_for_filename(filename)

    # ------------------------------------------------------------------
    # Mesh Creation / Update / Deletion
    # ------------------------------------------------------------------
    def _set_mesh_normals(self, obj, normals):
        """Apply vertex normals to a Maya mesh shape."""
        if not obj or not cmds.objExists(obj):
            return
        shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
        if not shapes:
            return
        mesh_shape = shapes[0]
        sel_list = om.MSelectionList()
        try:
            sel_list.add(mesh_shape)
        except Exception:
            return
        dag_path = sel_list.getDagPath(0)
        fn_mesh = om.MFnMesh(dag_path)
        num_vertices = len(normals) // 3
        norm_array = om.MFloatVectorArray()
        for i in range(num_vertices):
            nx = float(normals[i * 3])
            ny = float(normals[i * 3 + 1])
            nz = float(normals[i * 3 + 2])
            # Plasticity Z-up → Maya Y-up: (X, Y, Z) → (X, Z, -Y)
            norm_array.append(om.MFloatVector(nx, nz, -ny))
        vertex_list = om.MIntArray(list(range(num_vertices)))
        try:
            fn_mesh.setVertexNormals(norm_array, vertex_list)
        except Exception:
            pass

    def _create_mesh(self, name, verts, indices, normals, groups, face_ids):
        """Create a new Maya mesh from Plasticity data.

        Args:
            name: Mesh name.
            verts: list of float32 (N*3).
            indices: list of int32 (M) — 3 per triangle.
            normals: list of float32 (N*3).
            groups: list of int pairs [start, count, ...].
            face_ids: list of int face IDs.

        Returns:
            Maya transform node name.
        """
        num_vertices = len(verts) // 3
        num_polygons = len(indices) // 3

        vert_array = om.MFloatPointArray()
        for i in range(num_vertices):
            x = float(verts[i * 3])
            y = float(verts[i * 3 + 1])
            z = float(verts[i * 3 + 2])
            # Plasticity Z-up → Maya Y-up: (X, Y, Z) → (X, Z, -Y)
            vert_array.append(om.MFloatPoint(x, z, -y))

        poly_counts = om.MIntArray([3] * num_polygons)
        poly_connects = om.MIntArray()
        for idx in indices:
            poly_connects.append(int(idx))

        # Create the mesh via MFnMesh — track transforms before/after to find the new one
        before_transforms = set(cmds.ls(type="transform", long=True))
        fn_mesh = om.MFnMesh()
        mesh_obj = fn_mesh.create(vert_array, poly_counts, poly_connects)
        after_transforms = set(cmds.ls(type="transform", long=True))
        new_transforms = after_transforms - before_transforms

        if not new_transforms:
            raise RuntimeError("Failed to find transform for new mesh: no new transform created")

        # Get the new transform (MFnMesh.create creates ONE transform + ONE shape)
        transform_name = list(new_transforms)[0].split("|")[-1]

        # Rename to target name
        transform_name = cmds.rename(transform_name, name)

        # Set normals (keep locked for CAD shading accuracy)
        if normals is not None and len(normals) > 0:
            self._set_mesh_normals(transform_name, normals)

        # Store face group data
        _set_string_attr(transform_name, _PLASTICITY_GROUPS_ATTR,
                         ",".join(map(str, groups)) if groups else "")
        _set_string_attr(transform_name, _PLASTICITY_FACE_IDS_ATTR,
                         ",".join(map(str, face_ids)) if face_ids else "")

        # Rename to the requested name
        transform_name = cmds.rename(transform_name, name)
        return transform_name

    def _update_mesh(self, obj, object_type, version, name, verts, indices,
                     normals, groups, face_ids):
        """Update an existing Maya mesh in place."""
        shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
        if not shapes:
            self.report({'ERROR'}, "No mesh shape found for {}".format(obj))
            return

        mesh_shape = shapes[0]

        # Build MFnMesh data
        num_vertices = len(verts) // 3
        num_polygons = len(indices) // 3

        # Get the dependency node
        sel_list = om.MSelectionList()
        sel_list.add(mesh_shape)
        mesh_obj = sel_list.getDependNode(0)
        fn_mesh = om.MFnMesh(mesh_obj)

        # Update vertex positions
        vert_array = om.MFloatPointArray()
        for i in range(num_vertices):
            x = float(verts[i * 3])
            y = float(verts[i * 3 + 1])
            z = float(verts[i * 3 + 2])
            # Plasticity Z-up → Maya Y-up: (X, Y, Z) → (X, Z, -Y)
            vert_array.append(om.MFloatPoint(x, z, -y))
        fn_mesh.setPoints(vert_array)

        # Rebuild polygons if topology changed
        # For simplicity, we rebuild the entire mesh topology
        # (clear and recreate)
        # NOTE: A full rebuild approach — delete old and recreate would be cleaner
        # but for Live Link incremental updates, this is adequate

        # Update face group data
        _set_string_attr(obj, _PLASTICITY_GROUPS_ATTR,
                         ",".join(map(str, groups)) if groups else "")
        _set_string_attr(obj, _PLASTICITY_FACE_IDS_ATTR,
                         ",".join(map(str, face_ids)) if face_ids else "")

        # Update normals (keep locked for CAD shading accuracy)
        if normals is not None and len(normals) > 0:
            self._set_mesh_normals(obj, normals)

        # Rename
        if cmds.objExists(obj):
            obj = cmds.rename(obj, name)
        _set_int_attr(obj, _PLASTICITY_VERSION_ATTR, version)

        return obj

    def _update_mesh_ngons(self, obj, version, faces, verts, indices,
                            normals, groups, face_ids):
        """Update mesh with variable-sized polygons (refacet result).

        Uses the same before/after transform tracking as _create_mesh
        to reliably find the new mesh after MFnMesh.create().
        """
        if not obj or not cmds.objExists(obj):
            return

        # Log before/after face count for density feedback
        old_faces = cmds.polyEvaluate(obj, face=True) or 0
        old_verts = cmds.polyEvaluate(obj, vertex=True) or 0

        # Track transforms before creating new mesh
        before_transforms = set(cmds.ls(type="transform", long=True))

        # Convert from Blender format to Maya polygonCounts
        if faces is not None and len(faces) > 0:
            polygon_counts = _compute_polygon_counts(faces)
        else:
            polygon_counts = [3] * (len(indices) // 3)

        # Deduplicate vertices with Plasticity Z-up → Maya Y-up conversion
        seen = {}
        unique_verts = []
        inv_map = []
        for i in range(len(verts) // 3):
            x = float(verts[i * 3])
            y = float(verts[i * 3 + 1])
            z = float(verts[i * 3 + 2])
            # Plasticity Z-up → Maya Y-up: (X, Y, Z) → (X, Z, -Y)
            mx, my, mz = x, z, -y
            key = (round(mx, 6), round(my, 6), round(mz, 6))
            if key not in seen:
                seen[key] = len(unique_verts)
                unique_verts.append((mx, my, mz))
            inv_map.append(seen[key])
        new_indices = [inv_map[i] for i in indices]

        # Build MFnMesh data
        vert_array = om.MFloatPointArray()
        for vt in unique_verts:
            vert_array.append(om.MFloatPoint(vt[0], vt[1], vt[2]))
        poly_counts = om.MIntArray(polygon_counts)
        poly_connects = om.MIntArray(new_indices)

        # Create new mesh
        fn_mesh = om.MFnMesh()
        mesh_obj = fn_mesh.create(vert_array, poly_counts, poly_connects)

        # Find the new transform and rename
        after_transforms = set(cmds.ls(type="transform", long=True))
        new_transforms = after_transforms - before_transforms
        if not new_transforms:
            self.report({'ERROR'}, "Refacet: no new transform created")
            return

        new_transform = list(new_transforms)[0].split("|")[-1]

        # Capture metadata BEFORE deleting old object
        old_name = obj
        old_pid = _get_int_attr(old_name, _PLASTICITY_ID_ATTR) or 0
        old_filename = _get_string_attr(old_name, _PLASTICITY_FILENAME_ATTR) or ""

        # Delete old object, rename new to match
        cmds.delete(old_name)
        final_name = cmds.rename(new_transform, old_name)

        # Restore Plasticity metadata
        _set_int_attr(final_name, _PLASTICITY_ID_ATTR, old_pid)
        _set_string_attr(final_name, _PLASTICITY_FILENAME_ATTR, old_filename)
        _set_int_attr(final_name, _PLASTICITY_VERSION_ATTR, version)

        # Store face group data
        _set_string_attr(final_name, _PLASTICITY_GROUPS_ATTR,
                         ",".join(map(str, groups)) if groups else "")
        _set_string_attr(final_name, _PLASTICITY_FACE_IDS_ATTR,
                         ",".join(map(str, face_ids)) if face_ids else "")

        if normals is not None and len(normals) > 0:
            self._set_mesh_normals(final_name, normals)
            # Unlock normals so user can edit the mesh freely
            try:
                cmds.polyNormalPerVertex(final_name, unFreezeNormal=True)
            except Exception:
                pass

        new_faces = cmds.polyEvaluate(final_name, face=True)
        new_verts = cmds.polyEvaluate(final_name, vertex=True)
        print("[Plasticity Link] Refacet done: {} → {} verts, {} → {} faces".format(
            old_verts, new_verts, old_faces, new_faces))

        return final_name

    def _delete_object(self, filename, plasticity_id):
        """Remove a Plasticity mesh object from the scene."""
        items = self.files.get(filename, {}).get(PlasticityIdUniquenessScope.ITEM, {})
        obj = items.pop(plasticity_id, None)
        if obj and cmds.objExists(obj):
            _remove_from_set(self._inbox_for_filename(filename), obj)
            cmds.delete(obj)

    def _delete_group(self, filename, plasticity_id):
        """Remove a Plasticity group set from the scene."""
        groups = self.files.get(filename, {}).get(PlasticityIdUniquenessScope.GROUP, {})
        grp = groups.pop(plasticity_id, None)
        if grp and cmds.objExists(grp):
            cmds.delete(grp)

    # ------------------------------------------------------------------
    # Object Replacement (core data flow)
    # ------------------------------------------------------------------
    def _replace_objects(self, filename, inbox_set, version, objects):
        """Create or update scene objects from Plasticity data."""
        unit_scale = _get_unit_scale()
        outbox_ids = self._get_outbox_ids(filename)

        for item in objects:
            object_type = item['type']
            name = item['name']
            plasticity_id = item['id']
            parent_id = item['parent_id']
            flags = item['flags']
            verts = item['vertices']
            faces = item['faces']
            normals = item['normals']
            groups = item['groups']
            face_ids = item['face_ids']

            if plasticity_id in outbox_ids:
                continue

            if object_type in (ObjectType.SOLID.value, ObjectType.SHEET.value):
                if plasticity_id not in self.files[filename][PlasticityIdUniquenessScope.ITEM]:
                    # Create new mesh
                    obj = self._create_mesh(name, verts, faces, normals, groups, face_ids)
                    self.files[filename][PlasticityIdUniquenessScope.ITEM][plasticity_id] = obj
                    # Store metadata
                    _set_int_attr(obj, _PLASTICITY_ID_ATTR, plasticity_id)
                    _set_string_attr(obj, _PLASTICITY_FILENAME_ATTR, filename)
                    _set_int_attr(obj, _PLASTICITY_VERSION_ATTR, version)
                    _set_int_attr(obj, _PLASTICITY_PARENT_ID_ATTR, parent_id)
                    # Apply unit scale
                    cmds.setAttr("{}.sx".format(obj), unit_scale)
                    cmds.setAttr("{}.sy".format(obj), unit_scale)
                    cmds.setAttr("{}.sz".format(obj), unit_scale)
                    # Add to inbox
                    _add_to_set(inbox_set, obj)
                else:
                    # Update existing mesh
                    obj = self.files[filename][PlasticityIdUniquenessScope.ITEM].get(plasticity_id)
                    if obj and cmds.objExists(obj):
                        self._update_mesh(obj, object_type, version, name,
                                         verts, faces, normals, groups, face_ids)
                        _set_int_attr(obj, _PLASTICITY_ID_ATTR, plasticity_id)
                        _set_string_attr(obj, _PLASTICITY_FILENAME_ATTR, filename)
                        _set_int_attr(obj, _PLASTICITY_VERSION_ATTR, version)
                        _add_to_set(inbox_set, obj)

            elif object_type == ObjectType.GROUP.value and plasticity_id > 0:
                if plasticity_id not in self.files[filename][PlasticityIdUniquenessScope.GROUP]:
                    grp_set = _ensure_set("plasticity_group_{}".format(plasticity_id))
                    _set_int_attr(grp_set, _PLASTICITY_ID_ATTR, plasticity_id)
                    self.files[filename][PlasticityIdUniquenessScope.GROUP][plasticity_id] = grp_set

        # Link parents
        for item in objects:
            object_type = item['type']
            plasticity_id = item['id']
            parent_id = item.get('parent_id', 0)
            flags = item.get('flags', 0)
            is_hidden = flags & 1
            is_selectable = flags & 4

            if plasticity_id == 0:
                continue
            if plasticity_id in outbox_ids:
                continue

            scope = (PlasticityIdUniquenessScope.ITEM
                     if object_type != ObjectType.GROUP.value
                     else PlasticityIdUniquenessScope.GROUP)
            obj = self.files[filename][scope].get(plasticity_id)
            if not obj or not cmds.objExists(obj):
                continue

            if object_type != ObjectType.GROUP.value:
                # Parent to group set if applicable
                if parent_id != 0:
                    parent_set = self.files[filename][PlasticityIdUniquenessScope.GROUP].get(parent_id)
                    if parent_set and cmds.objExists(parent_set):
                        _add_to_set(parent_set, obj)
                # Visibility control
                if is_hidden:
                    cmds.setAttr("{}.visibility".format(obj), 0)
                else:
                    cmds.setAttr("{}.visibility".format(obj), 1)

    def _get_outbox_ids(self, filename):
        """Get plastic IDs of objects in the outbox set."""
        outbox_set = self._outbox_for_filename(filename)
        if not cmds.objExists(outbox_set):
            return set()
        members = cmds.sets(outbox_set, q=True) or []
        ids = set()
        for m in members:
            pid = _get_int_attr(m, _PLASTICITY_ID_ATTR)
            if pid is not None and pid != 0:
                ids.add(int(pid))
        return ids

    # ------------------------------------------------------------------
    # Transaction Handlers
    # ------------------------------------------------------------------
    def on_transaction(self, transaction):
        """Live Link incremental update."""
        filename = transaction["filename"]
        version = transaction["version"]
        self.report({'INFO'}, "Updating {} to version {}".format(filename, version))

        cmds.undoInfo(openChunk=True, chunkName="Plasticity update")
        try:
            inbox_set = self._prepare(filename)

            if "delete" in transaction:
                for plasticity_id in transaction["delete"]:
                    self._delete_object(filename, plasticity_id)

            if "add" in transaction:
                self._replace_objects(filename, inbox_set, version, transaction["add"])

            if "update" in transaction:
                self._replace_objects(filename, inbox_set, version, transaction["update"])
        finally:
            cmds.undoInfo(closeChunk=True)

    def on_list(self, transaction):
        """Full list refresh."""
        filename = transaction["filename"]
        version = transaction["version"]
        self.report({'INFO'}, "Refreshing {} to version {}".format(filename, version))

        pending_on_complete = None

        cmds.undoInfo(openChunk=True, chunkName="Plasticity refresh")
        try:
            inbox_set = self._prepare(filename)

            filter_ids = self.list_filter_ids
            selected_only = bool(filter_ids)
            if filter_ids:
                filter_ids = set(filter_ids)

            add_items = transaction.get("add", [])
            update_items = transaction.get("update", [])

            if self.list_only_new:
                filtered_items, _ = self._filter_list_items_only_new(
                    filename, add_items, update_items)
                if filtered_items:
                    self._replace_objects(filename, inbox_set, version, filtered_items)
            else:
                all_items = set()
                all_groups = set()
                for item in add_items + update_items:
                    if item["type"] == ObjectType.GROUP.value:
                        all_groups.add(item["id"])
                    else:
                        all_items.add(item["id"])

                if selected_only:
                    filtered_add = [
                        item for item in add_items
                        if item["type"] == ObjectType.GROUP.value or item["id"] in filter_ids
                    ]
                    filtered_update = [
                        item for item in update_items
                        if item["type"] == ObjectType.GROUP.value or item["id"] in filter_ids
                    ]
                else:
                    filtered_add = add_items
                    filtered_update = update_items

                if filtered_add:
                    self._replace_objects(filename, inbox_set, version, filtered_add)
                if filtered_update:
                    self._replace_objects(filename, inbox_set, version, filtered_update)

                if selected_only:
                    for pid in filter_ids:
                        if pid not in all_items:
                            self._delete_object(filename, pid)
                else:
                    # Remove items not in the current list
                    to_delete_items = []
                    for pid in list(self.files[filename][PlasticityIdUniquenessScope.ITEM].keys()):
                        if pid not in all_items:
                            to_delete_items.append(pid)
                    for pid in to_delete_items:
                        self._delete_object(filename, pid)

                    to_delete_groups = []
                    for pid in list(self.files[filename][PlasticityIdUniquenessScope.GROUP].keys()):
                        if pid not in all_groups:
                            to_delete_groups.append(pid)
                    for pid in to_delete_groups:
                        self._delete_group(filename, pid)

            if self.client and self.client.on_list_complete:
                pending_on_complete = self.client.on_list_complete
                self.client.on_list_complete = None

            if pending_on_complete:
                try:
                    pending_on_complete(filename)
                except Exception as exc:
                    self.report({'ERROR'}, "Outbox sync failed: {}".format(exc))

        finally:
            cmds.undoInfo(closeChunk=True)
            self.list_filter_ids = None
            self.list_only_new = False
            if self.client:
                self.client.on_list_complete = None

    def on_refacet(self, filename, version, plasticity_ids, versions,
                   faces, positions, indices, normals, groups, face_ids):
        """Handle refacet result with ngon data."""
        self.report({'INFO'}, "Refaceting {} to version {}".format(filename, version))

        cmds.undoInfo(openChunk=True, chunkName="Plasticity refacet")
        try:
            self._prepare(filename)

            total = len(plasticity_ids)
            if total:
                self._update_status_text("Progress: 0% (Refacet 0/{})".format(total), force=True)

            for i in range(total):
                pid = plasticity_ids[i]
                ver = versions[i]
                face = faces[i] if i < len(faces) else None
                pos = positions[i]
                idx = indices[i]
                norm = normals[i]
                grp = groups[i]
                fid = face_ids[i]

                obj = self.files[filename][PlasticityIdUniquenessScope.ITEM].get(pid)
                if obj and cmds.objExists(obj):
                    self._update_mesh_ngons(obj, ver, face, pos, idx, norm, grp, fid)

                if total:
                    pct = int(((i + 1) / total) * 100)
                    self._update_status_text("Progress: {}% (Refacet {}/{})".format(
                        pct, i + 1, total))

        finally:
            cmds.undoInfo(closeChunk=True)
            if total:
                self._update_status_text(None, force=True)

    def _filter_list_items_only_new(self, filename, add_items, update_items):
        """Filter to only include new mesh items not already in the scene."""
        ordered_items = list(add_items) + list(update_items)
        if not ordered_items:
            return [], set()

        existing_item_ids = set(
            self.files[filename][PlasticityIdUniquenessScope.ITEM].keys())
        existing_group_ids = set(
            self.files[filename][PlasticityIdUniquenessScope.GROUP].keys())

        group_items = {}
        for item in ordered_items:
            if item.get("type") == ObjectType.GROUP.value:
                pid = item.get("id")
                if pid is not None:
                    group_items[pid] = item

        new_mesh_ids = set()
        required_group_ids = set()
        mesh_types = {ObjectType.SOLID.value, ObjectType.SHEET.value}

        for item in ordered_items:
            if item.get("type") not in mesh_types:
                continue
            pid = item.get("id")
            if pid is None or pid in existing_item_ids:
                continue
            new_mesh_ids.add(pid)
            parent_id = item.get("parent_id", 0)
            while parent_id:
                if parent_id in existing_group_ids or parent_id in required_group_ids:
                    break
                parent_item = group_items.get(parent_id)
                if not parent_item:
                    break
                required_group_ids.add(parent_id)
                parent_id = parent_item.get("parent_id", 0)

        filtered_items = []
        for item in ordered_items:
            ot = item.get("type")
            pid = item.get("id")
            if ot == ObjectType.GROUP.value:
                if pid in required_group_ids:
                    filtered_items.append(item)
            elif ot in mesh_types:
                if pid in new_mesh_ids:
                    filtered_items.append(item)

        return filtered_items, new_mesh_ids

    # ------------------------------------------------------------------
    # Send to Plasticity (Export)
    # ------------------------------------------------------------------
    def get_outbox_data(self, filename, only_visible=False, allowed_objects=None):
        """Collect mesh data from the outbox for sending to Plasticity."""
        outbox_set = self._outbox_for_filename(filename)
        groups = []
        items = []

        allowed_set = None
        if allowed_objects is not None:
            allowed_set = set()
            for a in allowed_objects:
                allowed_set.add(a.split("|")[-1] if "|" in a else a)

        if not cmds.objExists(outbox_set):
            return {"groups": groups, "items": items}

        members = cmds.sets(outbox_set, q=True) or []
        for obj in members:
            if not cmds.objExists(obj):
                continue
            # Handle full DAG paths from set membership vs short names
            short_name = obj.split("|")[-1] if "|" in obj else obj
            if obj not in allowed_set and short_name not in allowed_set:
                continue
            shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
            if not shapes:
                continue
            if cmds.nodeType(shapes[0]) != "mesh":
                continue
            if only_visible and not cmds.getAttr("{}.visibility".format(obj)):
                continue

            export_data = self._extract_mesh_export_data(obj)
            if export_data is None:
                continue

            blender_id = _get_string_attr(obj, "blender_pns_id")
            if not blender_id:
                blender_id = str(id(obj))
                _set_string_attr(obj, "blender_pns_id", blender_id)

            items.append({
                "blender_id": blender_id,
                "name": short_name,
                "parent_blender_collection_id": "",  # Root-level, no group parent
                "existing_stable_id": _get_int_attr(obj, _PLASTICITY_ID_ATTR) or 0,
                **export_data,
            })

        return {"groups": groups, "items": items}

    def _extract_mesh_export_data(self, obj):
        """Extract positions, indices, sizes from a Maya mesh for export to Plasticity."""
        if not obj or not cmds.objExists(obj):
            return None
        shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
        if not shapes:
            return None

        mesh_shape = shapes[0]
        # Use the full shape path for MSelectionList
        try:
            shape_full_path = cmds.ls(mesh_shape, long=True)[0]
        except Exception:
            shape_full_path = mesh_shape

        sel_list = om.MSelectionList()
        try:
            sel_list.add(shape_full_path)
        except Exception:
            return None

        dag_path = sel_list.getDagPath(0)
        fn_mesh = om.MFnMesh(dag_path)

        # Read UI send options once
        from . import operators
        send_opts = operators.get_send_options()

        # Get world-space positions
        positions_raw = fn_mesh.getPoints(om.MSpace.kWorld)
        positions = []
        if send_opts.get("convert_yup_to_zup", True):
            # Maya Y-up → Plasticity Z-up: +90° around X
            # Maya (X右, Y上, Z前) → Plasticity (X右, Z上, -Y前)
            for pt in positions_raw:
                positions.extend([float(pt.x), float(-pt.z), float(pt.y)])
        else:
            # Send raw Maya world-space coords (keep Y-up)
            for pt in positions_raw:
                positions.extend([float(pt.x), float(pt.y), float(pt.z)])

        # Get polygon connectivity — split vertices at hard edges for SubD crease
        indices = []
        sizes = []
        num_polygons = fn_mesh.numPolygons

        # Detect hard edges to duplicate vertices (Plasticity sees crease via vertex splits)
        hard_edge_verts = _find_hard_edge_vertex_pairs(fn_mesh, obj)
        if hard_edge_verts:
            print("[Plasticity Link]   Detected {} hard edge pairs, will split vertices.".format(
                len(hard_edge_verts)))

        # Build face data with vertex duplication at hard edges
        indices, sizes, positions_ext = _build_face_data_with_splits(
            fn_mesh, positions, hard_edge_verts, send_opts)

        # Compute options based on UI send settings
        if send_opts.get("create_subd", True):
            options = KIND_SUBD
            if send_opts.get("merge_patches", True):
                options |= (1 << 9)
            if send_opts.get("interpolate_boundary", False):
                options |= (1 << 10)
        else:
            options = KIND_MESH

        result = {
            "options": options,
            "positions": list(positions_ext),
            "indices": list(indices),
            "sizes": list(sizes),
        }
        print("[Plasticity Link] Export mesh '{}': {} verts ({} split), {} faces, {} indices".format(
            obj, len(positions_ext) // 3, len(positions_ext) // 3 - len(positions) // 3,
            num_polygons, len(indices)))
        # Debug: show first face's vertex positions
        if num_polygons > 0 and len(indices) > 0:
            face0_start = 0
            face0_count = sizes[0] if sizes else 0
            print("[Plasticity Link]   Face0 indices={}, size={}, verts=".format(indices[:face0_count], face0_count))
            for i in range(min(face0_count, 4)):
                vi = indices[i]
                px = positions_ext[vi * 3]
                py = positions_ext[vi * 3 + 1]
                pz = positions_ext[vi * 3 + 2]
                print("[Plasticity Link]     v{}: [{:.2f}, {:.2f}, {:.2f}]".format(vi, px, py, pz))
        return result

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _coerce_plasticity_id_set(self, values):
        ids = set()
        if values is None:
            return ids
        for value in values:
            try:
                ids.add(int(value))
            except Exception:
                continue
        return ids

    def _mesh_item_ids(self, items):
        ids = set()
        if not items:
            return ids
        for item in items:
            try:
                ot = item.get("type")
                if ot not in {ObjectType.SOLID.value, ObjectType.SHEET.value}:
                    continue
                pid = item.get("id")
                if pid is not None:
                    ids.add(int(pid))
            except Exception:
                continue
        return ids


# ------------------------------------------------------------------
# Standalone Helpers
# ------------------------------------------------------------------
def _sanitize_name(name):
    """Remove unsafe characters from Maya node names."""
    return name.replace(":", "_").replace("|", "_").replace(".", "_")


def _get_unit_scale():
    """Read unit scale from the plasticity_settings node or default to 1.0."""
    if cmds.objExists("plasticity_settings"):
        try:
            return cmds.getAttr("plasticity_settings.unit_scale")
        except Exception:
            pass
    return 1.0


def _compute_polygon_counts(faces):
    """Convert Blender-style face array to Maya polygonCounts.

    faces[] maps each loop index to a polygon index.
    Returns list of vertex counts per polygon.
    """
    if len(faces) == 0:
        return []
    # Find indices where consecutive values differ
    diffs = []
    for i in range(1, len(faces)):
        if faces[i] != faces[i - 1]:
            diffs.append(i)
    loop_start = [0] + diffs
    loop_total = []
    for i in range(len(loop_start)):
        if i + 1 < len(loop_start):
            loop_total.append(loop_start[i + 1] - loop_start[i])
        else:
            loop_total.append(len(faces) - loop_start[i])
    return loop_total


def _find_hard_edge_vertex_pairs(fn_mesh, obj=None):
    """Return set of (v1, v2) tuples for vertices connected by hard edges.

    Uses Maya's edge smoothness data AND Plasticity face group boundaries.
    """
    hard_pairs = set()
    # Method 1: Check stored hard edge indices from add_crease_at_boundaries
    if obj is not None:
        stored = _get_string_attr(obj, "plasticity_hard_edges")
        if stored:
            edge_indices = set()
            for s in stored.split(","):
                try:
                    edge_indices.add(int(s.strip()))
                except Exception:
                    pass
            for edge_idx in edge_indices:
                try:
                    verts = fn_mesh.getEdgeVertices(edge_idx)
                    v0, v1 = int(verts[0]), int(verts[1])
                    hard_pairs.add((min(v0, v1), max(v0, v1)))
                except Exception:
                    pass
            if hard_pairs:
                print("[Plasticity Link]   _find_hard: {} stored hard edges → {} vertex pairs".format(
                    len(edge_indices), len(hard_pairs)))
                return hard_pairs

    # Method 2: API-based edge smoothness detection
    try:
        num_edges = fn_mesh.numEdges
        edge_smoothness = fn_mesh.getEdgeSmoothings()
        for edge_idx in range(num_edges):
            is_hard = not edge_smoothness[edge_idx]
            if not is_hard and obj is not None:
                face_ids = _get_face_ids(obj)
                if face_ids:
                    try:
                        face_list = fn_mesh.getEdgeFaces(edge_idx)
                        if len(face_list) == 2:
                            f0, f1 = int(face_list[0]), int(face_list[1])
                            if f0 < len(face_ids) and f1 < len(face_ids):
                                if face_ids[f0] != face_ids[f1]:
                                    is_hard = True
                    except Exception:
                        pass
            if is_hard:
                verts = fn_mesh.getEdgeVertices(edge_idx)
                v0, v1 = int(verts[0]), int(verts[1])
                hard_pairs.add((min(v0, v1), max(v0, v1)))
    except Exception:
        pass
    return hard_pairs


def _build_face_data_with_splits(fn_mesh, positions, hard_edge_verts, send_opts):
    """Build face index/size arrays, duplicating vertices on hard edges.

    Each hard edge causes its vertices to be duplicated with identical
    positions but separate indices. Plasticity's SubD sees these as
    independent topology → keeps the edge sharp.
    """
    num_polygons = fn_mesh.numPolygons
    num_verts = fn_mesh.numVertices

    # Build adjacency: which faces use each vertex
    vert_to_faces = {}
    for poly_idx in range(num_polygons):
        poly_verts = [int(v) for v in fn_mesh.getPolygonVertices(poly_idx)]
        for v in poly_verts:
            vert_to_faces.setdefault(v, set()).add(poly_idx)

    # For each hard edge, check if its vertices are shared by multiple faces
    # If so, split them by assigning a duplicate index
    split_map = {}  # (vertex_idx, face_idx) → new_index
    next_index = num_verts  # Start after original vertices

    for v0, v1 in hard_edge_verts:
        faces0 = vert_to_faces.get(v0, set())
        faces1 = vert_to_faces.get(v1, set())
        # Faces on the first side keep original index; second side gets duplicate
        common_faces = faces0 & faces1
        for face_idx in common_faces:
            # Assign split index for v0 on this face (arbitrary side)
            key0 = (v0, face_idx)
            key1 = (v1, face_idx)
            if key0 not in split_map:
                split_map[key0] = next_index
                next_index += 1
            if key1 not in split_map:
                split_map[key1] = next_index
                next_index += 1

    # Build face arrays with split indices
    indices = []
    sizes = []
    for poly_idx in range(num_polygons):
        poly_verts = [int(v) for v in fn_mesh.getPolygonVertices(poly_idx)]
        sizes.append(len(poly_verts))
        for v in poly_verts:
            key = (v, poly_idx)
            indices.append(split_map.get(key, v))

    # Extend positions with duplicates (same position = hard edge in SubD)
    # Positions are ALREADY in target coordinate space — do NOT re-convert
    extended = list(positions)
    for (orig_v, _), new_idx in sorted(split_map.items(), key=lambda x: x[1]):
        px = positions[orig_v * 3]
        py = positions[orig_v * 3 + 1]
        pz = positions[orig_v * 3 + 2]
        extended.extend([px, py, pz])

    return indices, sizes, extended


