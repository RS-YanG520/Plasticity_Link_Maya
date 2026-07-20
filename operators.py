"""
Plasticity Link Maya — Operators.

Collection of functions that perform mesh and UV operations for the
Plasticity-Maya bridge. These are called directly from the UI instead
of Blender's operator dispatch pattern.

All functions operate on the current Maya selection unless otherwise noted.
"""

import math
import os

import maya.cmds as cmds
import maya.api.OpenMaya as om


def _save_crease_data(obj, edge_names):
    """Save crease edge data as JSON for Rhino import."""
    shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
    if not shapes:
        return
    edges_out = []
    for e in edge_names:
        try:
            verts = cmds.polyListComponentConversion(e, fromEdge=True, toVertex=True)
            vert_list = cmds.ls(verts, flatten=True)
            if len(vert_list) >= 2:
                p0 = cmds.xform(vert_list[0], q=True, ws=True, translation=True)
                p1 = cmds.xform(vert_list[1], q=True, ws=True, translation=True)
                edges_out.append({"v0": [round(p0[0], 6), round(p0[1], 6), round(p0[2], 6)],
                                  "v1": [round(p1[0], 6), round(p1[1], 6), round(p1[2], 6)]})
        except Exception:
            pass
    if edges_out:
        import json, os
        # Save next to Maya scene file
        scene_path = cmds.file(q=True, sn=True) or ""
        base = os.path.splitext(scene_path)[0] if scene_path else os.path.join(
            os.path.expanduser("~"), "Desktop", "crease_data")
        json_path = base + "_crease.json"
        with open(json_path, 'w') as f:
            json.dump({"object": obj, "crease_edges": edges_out}, f, indent=2)
        print("[Plasticity Link] Crease data saved: {}".format(json_path))
        # Also store on object
        _set_string_attr(obj, "plasticity_crease_json", json_path)


def export_crease_json():
    """Export crease data of selected objects to JSON files."""
    meshes = _get_selected_meshes()
    if not meshes:
        print("[Plasticity Link] No mesh selected.")
        return
    for obj in meshes:
        path = _get_string_attr(obj, "plasticity_crease_json")
        if path:
            print("[Plasticity Link] '{}' crease data at: {}".format(obj, path))
        else:
            print("[Plasticity Link] '{}' has no crease data. Use 'Add Crease' first.".format(obj))


def _set_string_attr(node, attr_name, value):
    """Set a string attribute on a node, creating it if needed."""
    if not cmds.objExists(node):
        return
    if not cmds.attributeQuery(attr_name, node=node, exists=True):
        cmds.addAttr(node, ln=attr_name, dt="string")
    cmds.setAttr("{}.{}".format(node, attr_name), value, type="string")


def _get_string_attr(node, attr_name):
    """Get a string attribute value from a node."""
    full_attr = "{}.{}".format(node, attr_name)
    if not cmds.objExists(full_attr):
        return None
    try:
        return cmds.getAttr(full_attr)
    except Exception:
        return None


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------
def _get_plasticity_client():
    from . import plasticity_client
    return plasticity_client


def _get_plasticity_handler():
    from . import scene_handler
    return scene_handler


def _get_selected_meshes():
    """Return list of selected mesh transform names."""
    sel = cmds.ls(sl=True, type="transform")
    meshes = []
    for obj in sel:
        shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
        if shapes and cmds.nodeType(shapes[0]) == "mesh":
            meshes.append(obj)
    return meshes


def _get_active_mesh():
    """Return the active/last selected mesh transform."""
    meshes = _get_selected_meshes()
    return meshes[0] if meshes else None


def _has_plasticity_id(obj):
    """Check if a Maya object has a plasticity_id attribute."""
    try:
        return (cmds.objExists(obj) and
                cmds.attributeQuery("plasticity_id", node=obj, exists=True))
    except Exception:
        return False


def _get_plasticity_id(obj):
    """Get the plasticity_id integer from a Maya transform."""
    if not _has_plasticity_id(obj):
        return None
    try:
        return int(cmds.getAttr("{}.plasticity_id".format(obj)))
    except Exception:
        return None


def _get_face_ids(obj):
    """Get the face_ids list from a Plasticity Maya mesh."""
    try:
        data = cmds.getAttr("{}.plasticity_face_ids".format(obj))
        if data:
            return [int(x) for x in data.split(",")]
    except Exception:
        pass
    return []


def _get_groups(obj):
    """Get the groups list from a Plasticity Maya mesh."""
    try:
        data = cmds.getAttr("{}.plasticity_groups".format(obj))
        if data:
            return [int(x) for x in data.split(",")]
    except Exception:
        pass
    return []


# ------------------------------------------------------------------
# Send options (set by UI before send)
# ------------------------------------------------------------------
_send_options = {
    "create_subd": True,
    "rounded_corners": True,
    "merge_patches": True,
    "interpolate_boundary": False,
    "convert_yup_to_zup": True,
}


def set_send_options(create_subd=True, rounded_corners=True, merge_patches=True,
                     interpolate_boundary=False, convert_yup_to_zup=True):
    """Set options for the next send_to_plasticity call."""
    _send_options["create_subd"] = create_subd
    _send_options["rounded_corners"] = rounded_corners
    _send_options["merge_patches"] = merge_patches
    _send_options["interpolate_boundary"] = interpolate_boundary
    _send_options["convert_yup_to_zup"] = convert_yup_to_zup


def get_send_options():
    """Get current send options."""
    return dict(_send_options)


# ------------------------------------------------------------------
# Connection Operations
# ------------------------------------------------------------------
def connect_to_plasticity(server="localhost:8980"):
    """Connect to Plasticity CAD via WebSocket."""
    client = _get_plasticity_client()
    if client and not client.connected:
        client.connect(server)
        return True
    return False


def disconnect_from_plasticity():
    """Disconnect from Plasticity."""
    client = _get_plasticity_client()
    if client and client.connected:
        client.disconnect()
        return True
    return False


def refresh_objects(only_visible=False, only_selected=False, only_new=False):
    """Refresh the list of objects from Plasticity."""
    client = _get_plasticity_client()
    handler = _get_plasticity_handler()

    if not client or not client.connected:
        print("[Plasticity Link] Not connected.")
        return False

    handler.list_only_new = bool(only_new)
    if only_selected:
        sel = cmds.ls(sl=True, type="transform")
        ids = set()
        for obj in sel:
            pid = _get_plasticity_id(obj)
            if pid is not None:
                ids.add(pid)
        handler.list_filter_ids = ids if ids else set()
    else:
        handler.list_filter_ids = None

    if only_visible:
        client.list_visible()
    else:
        client.list_all()
    return True


def send_to_plasticity():
    """Send selected Maya mesh objects to Plasticity."""
    client = _get_plasticity_client()
    handler = _get_plasticity_handler()

    if not client or not client.connected:
        print("[Plasticity Link] Not connected.")
        return False

    filename = client.filename or "maya_export"
    selected = _get_selected_meshes()
    if not selected:
        print("[Plasticity Link] No mesh objects selected.")
        return False

    outbox_set = handler.ensure_outbox_for_filename(filename)
    for obj in selected:
        cmds.sets(obj, add=outbox_set)

    export_data = handler.get_outbox_data(
        filename, allowed_objects=selected)
    if not export_data or not export_data.get("items"):
        print("[Plasticity Link] No exportable mesh data found.")
        return False

    print("[Plasticity Link] Sending to file '{}'...".format(filename))
    # Subscribe before put_some (Blender addon always subscribes first)
    if not client.subscribed:
        print("[Plasticity Link] Auto-subscribing before send...")
        client.subscribe_all()
    client.put_some(filename, export_data["groups"], export_data["items"])
    print("[Plasticity Link] Sent {} objects to Plasticity.".format(
        len(export_data["items"])))
    # Auto-refresh to confirm — the sent model should come back from Plasticity
    client.list_all()
    return True


# ------------------------------------------------------------------
# Refacet Operations
# ------------------------------------------------------------------
def refacet_selected(params=None):
    """Send a refacet request for selected Plasticity objects.

    Args:
        params: dict of refacet parameters. If None, uses defaults.
    """
    client = _get_plasticity_client()
    if not client or not client.connected:
        print("[Plasticity Link] Not connected.")
        return False

    filename = client.filename
    if not filename:
        print("[Plasticity Link] No filename. Try Refresh first.")
        return False

    selected = _get_selected_meshes()
    ids = []
    for obj in selected:
        pid = _get_plasticity_id(obj)
        if pid is not None:
            ids.append(pid)

    if not ids:
        return False  # Live Refacet: silently skip non-Plasticity objects

    if params is None:
        params = {}

    if not ids:
        return False

    client.refacet_some(
        filename=filename,
        plasticity_ids=ids,
        relative_to_bbox=params.get("relative_to_bbox", True),
        curve_chord_tolerance=params.get("edge_chord_tolerance", params.get("tolerance", 0.01)),
        curve_chord_angle=params.get("edge_angle_tolerance", params.get("angle", 0.45)),
        surface_plane_tolerance=params.get("face_plane_tolerance", params.get("tolerance", 0.01)),
        surface_plane_angle=params.get("face_angle_tolerance", params.get("angle", 0.45)),
        match_topology=params.get("match_topology", True),
        max_sides=_facet_type_to_max_sides(params.get("facet_tri_or_ngon", "TRI")),
        plane_angle=params.get("plane_angle", 0.1),
        min_width=params.get("min_width", 0),
        max_width=params.get("max_width", 0),
        curve_chord_max=params.get("curve_chord_max", 0),
    )
    # Force Maya viewport refresh after refacet
    cmds.refresh(suspend=False)
    return True


def _facet_type_to_max_sides(facet_type):
    return {"TRI": 3, "QUAD": 4, "NGON": 12}.get(facet_type, 3)


# ------------------------------------------------------------------
# Selection Operations
# ------------------------------------------------------------------
def select_by_plasticity_face_id(select_fillets=False):
    """Select all faces belonging to the same Plasticity face group(s)
    as the currently selected faces. If select_fillets, also include adjacent faces.
    """
    meshes = _get_selected_meshes()
    if not meshes:
        return

    for obj in meshes:
        face_ids = _get_face_ids(obj)
        if not face_ids:
            continue

        selected_indices = set()
        for comp in cmds.ls(sl=True, flatten=True):
            if ".f[" not in str(comp):
                continue
            try:
                idx = int(str(comp).split(".f[")[1].split("]")[0].split(":")[0])
                selected_indices.add(idx)
            except Exception:
                continue

        if not selected_indices:
            shape = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
            if shape:
                num_faces = cmds.polyEvaluate(shape[0], face=True)
                cmds.select(["{}.f[{}]".format(obj, i) for i in range(num_faces)], r=True)
            continue

        target_group_ids = set()
        for idx in selected_indices:
            if idx < len(face_ids):
                target_group_ids.add(face_ids[idx])

        new_faces = set()
        for i, fid in enumerate(face_ids):
            if fid in target_group_ids:
                new_faces.add(i)

        # If fillets enabled, expand by one edge adjacency
        if select_fillets:
            expanded = set(new_faces)
            for fi in list(new_faces):
                edges = cmds.polyListComponentConversion(
                    "{}.f[{}]".format(obj, fi), fromFace=True, toEdge=True)
                edge_list = cmds.ls(edges, flatten=True)
                for e in edge_list:
                    adj_faces = cmds.polyListComponentConversion(e, fromEdge=True, toFace=True)
                    adj_list = cmds.ls(adj_faces, flatten=True)
                    for af in adj_list:
                        try:
                            afi = int(str(af).split(".f[")[1].split("]")[0])
                            expanded.add(afi)
                        except Exception:
                            pass
            new_faces = expanded

        new_sel = ["{}.f[{}]".format(obj, i) for i in sorted(new_faces)]
        if new_sel:
            cmds.select(new_sel, r=True)
            print("[Plasticity Link] Selected {} faces ({} groups{})".format(
                len(new_sel), len(target_group_ids),
                " + fillets" if select_fillets else ""))


def select_plasticity_edge_boundaries():
    """Select edges at the boundaries between Plasticity face groups."""
    meshes = _get_selected_meshes()
    if not meshes:
        print("[Plasticity Link] 折痕: 未选中任何网格对象。")
        return

    for obj in meshes:
        face_ids = _get_face_ids(obj)
        if not face_ids:
            print("[Plasticity Link] 折痕: '{}' 没有 Plasticity 面组数据，跳过。".format(obj))
            continue

        shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
        if not shapes:
            continue
        num_edges = cmds.polyEvaluate(shapes[0], edge=True)

        boundary_edges = []
        for edge_idx in range(num_edges):
            edge_faces = cmds.polyListComponentConversion(
                "{}.e[{}]".format(obj, edge_idx),
                fromEdge=True, toFace=True)
            face_list = cmds.ls(edge_faces, flatten=True)
            face_ids_set = set()
            for f in face_list:
                try:
                    fidx = int(str(f).split(".f[")[1].split("]")[0])
                    if fidx < len(face_ids):
                        face_ids_set.add(face_ids[fidx])
                except Exception:
                    continue
            if len(face_ids_set) > 1:
                boundary_edges.append("{}.e[{}]".format(obj, edge_idx))

        if boundary_edges:
            cmds.select(boundary_edges, r=True)
            print("[Plasticity Link] Selected {} boundary edges.".format(
                len(boundary_edges)))


def auto_mark_edges():
    """Mark edges at Plasticity group boundaries as hard edges."""
    meshes = _get_selected_meshes()
    if not meshes:
        print("[Plasticity Link] 折痕: 未选中任何网格对象。")
        return

    for obj in meshes:
        face_ids = _get_face_ids(obj)
        if not face_ids:
            print("[Plasticity Link] 折痕: '{}' 没有 Plasticity 面组数据，跳过。".format(obj))
            continue

        shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
        if not shapes:
            continue
        num_edges = cmds.polyEvaluate(shapes[0], edge=True)

        boundary_edges = []
        for edge_idx in range(num_edges):
            edge_faces = cmds.polyListComponentConversion(
                "{}.e[{}]".format(obj, edge_idx),
                fromEdge=True, toFace=True)
            face_list = cmds.ls(edge_faces, flatten=True)
            face_ids_set = set()
            for f in face_list:
                try:
                    fidx = int(str(f).split(".f[")[1].split("]")[0])
                    if fidx < len(face_ids):
                        face_ids_set.add(face_ids[fidx])
                except Exception:
                    continue
            if len(face_ids_set) > 1:
                boundary_edges.append("{}.e[{}]".format(obj, edge_idx))

        if boundary_edges:
            cmds.polySoftEdge(obj, angle=0, constructionHistory=False)
            cmds.polySoftEdge(boundary_edges, angle=180, constructionHistory=False)
            print("[Plasticity Link] Hardened {} boundary edges on {}.".format(
                len(boundary_edges), obj))


# ------------------------------------------------------------------
# Paint Faces
# ------------------------------------------------------------------
# ------------------------------------------------------------------
# Crease Operations
# ------------------------------------------------------------------
def add_crease_at_boundaries(crease_value=3.0):
    """Mark edges as hard + crease. Supports manual edge selection and
    automatic Plasticity group boundary detection.
    Also splits vertices at marked edges for FBX export compatibility.
    """
    # Priority 1: Manually selected edges
    edge_sel = cmds.ls(sl=True, flatten=True)
    edge_sel = [e for e in edge_sel if ".e[" in str(e)]
    if edge_sel:
        cmds.polySoftEdge(edge_sel, a=0, constructionHistory=False)
        cmds.polyCrease(edge_sel, value=crease_value)
        obj = edge_sel[0].split(".")[0]
        _save_crease_data(obj, edge_sel)
        print("[Plasticity Link] Marked {} edges hard + crease .".format(len(edge_sel)))
        return

    # Priority 2: Auto-detect from Plasticity face groups or angle
    meshes = _get_selected_meshes()
    if not meshes:
        print("[Plasticity Link] 折痕: 未选中任何网格对象。")
        return

    for obj in meshes:
        shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
        if not shapes:
            continue

        face_ids = _get_face_ids(obj)
        num_edges = cmds.polyEvaluate(shapes[0], edge=True)
        boundary_edges = []

        if face_ids and len(face_ids) > 0:
            # Method 1: Plasticity face group boundaries
            for edge_idx in range(num_edges):
                edge_name = "{}.e[{}]".format(obj, edge_idx)
                edge_faces = cmds.polyListComponentConversion(
                    edge_name, fromEdge=True, toFace=True)
                face_list = cmds.ls(edge_faces, flatten=True)
                face_ids_set = set()
                for f in face_list:
                    try:
                        fidx = int(str(f).split(".f[")[1].split("]")[0])
                        if fidx < len(face_ids):
                            face_ids_set.add(face_ids[fidx])
                    except Exception:
                        continue
                if len(face_ids_set) > 1:
                    boundary_edges.append(edge_name)
        else:
            # No Plasticity face data: detect crease edges by dihedral angle
            from maya.api.OpenMaya import MFnMesh as _MFnMesh, MSelectionList as _MSel, MDagPath as _MDag
            try:
                _sel = _MSel()
                _sel.add(shapes[0])
                _dag = _sel.getDagPath(0)
                _fn = _MFnMesh(_dag)
                for edge_idx in range(num_edges):
                    try:
                        verts = _fn.getEdgeVertices(edge_idx)
                        v0, v1 = int(verts[0]), int(verts[1])
                        edge_name = "{}.e[{}]".format(obj, edge_idx)
                        # Use MEL-based angle detection via polyInfo
                        result = cmds.polyInfo(edge_name, edgeToFace=True)
                        if result and len(result) >= 2:
                            # Get face normals to compute angle
                            faces = []
                            for r in result:
                                parts = r.split()
                                if len(parts) >= 3:
                                    faces.append(int(parts[2]))
                            if len(faces) == 2:
                                # Get face normals via polyInfo
                                fn0 = cmds.polyInfo("{}.f[{}]".format(obj, faces[0]), faceNormals=True)
                                fn1 = cmds.polyInfo("{}.f[{}]".format(obj, faces[1]), faceNormals=True)
                                if fn0 and fn1:
                                    # Parse normal vectors, compute angle
                                    import math
                                    n0 = [float(x) for x in fn0[0].split()[2:5]]
                                    n1 = [float(x) for x in fn1[0].split()[2:5]]
                                    dot = n0[0]*n1[0] + n0[1]*n1[1] + n0[2]*n1[2]
                                    dot = max(-1.0, min(1.0, dot))
                                    angle = math.degrees(math.acos(dot))
                                    if angle > 30.0:
                                        boundary_edges.append(edge_name)
                    except Exception:
                        pass
            except Exception:
                pass

        if boundary_edges:
            cmds.polySoftEdge(boundary_edges, a=0, constructionHistory=False)
            cmds.polyCrease(
                boundary_edges,
                value=crease_value,
            )
            _save_crease_data(obj, boundary_edges)
            print("[Plasticity Link] Marked {} edges hard + crease  on {}.".format(
                len(boundary_edges), obj))
        else:
            print("[Plasticity Link] 折痕: '{}' 没有找到需要标记的边。".format(obj))


def remove_crease_selected():
    """Remove crease from selected edges."""
    sel = cmds.ls(sl=True, flatten=True)
    edge_sel = [s for s in sel if ".e[" in str(s)]
    if not edge_sel:
        # Try selecting edges from selected objects
        meshes = _get_selected_meshes()
        for obj in meshes:
            shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
            if not shapes:
                continue
            cmds.polyCrease(obj, createHistory=False, relative=False, value=0)
        print("[Plasticity Link] Crease removed from selected objects.")
        return

    cmds.polyCrease(edge_sel, createHistory=False, relative=False, value=0)
    print("[Plasticity Link] Crease removed from {} edges.".format(len(edge_sel)))


# ------------------------------------------------------------------
# Paint Faces
# ------------------------------------------------------------------
def paint_plasticity_faces():
    """Assign deterministic colors to each Plasticity face group as a color set."""
    meshes = _get_selected_meshes()
    if not meshes:
        return

    for obj in meshes:
        face_ids = _get_face_ids(obj)
        if not face_ids:
            continue

        shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
        if not shapes:
            continue
        shape = shapes[0]

        # Create color set
        color_set_name = "plasticity_face_color"
        existing_sets = cmds.polyColorSet(shape, query=True, allColorSets=True) or []
        if color_set_name not in existing_sets:
            cmds.polyColorSet(shape, create=True, colorSet=color_set_name, clamped=False)

        cmds.polyColorSet(shape, currentColorSet=True, colorSet=color_set_name)

        # Generate a unique color for each face ID
        unique_ids = list(set(face_ids))
        id_to_color = {}
        for i, fid in enumerate(unique_ids):
            hue = (fid * 0.618033988749895) % 1.0  # Golden ratio
            # Convert HSV to RGB
            h = hue * 6.0
            c = 0.85
            x = c * (1.0 - abs(h % 2.0 - 1.0))
            if h < 1:
                r, g, b = c, x, 0.3
            elif h < 2:
                r, g, b = x, c, 0.3
            elif h < 3:
                r, g, b = 0.3, c, x
            elif h < 4:
                r, g, b = 0.3, x, c
            elif h < 5:
                r, g, b = x, 0.3, c
            else:
                r, g, b = c, 0.3, x
            id_to_color[fid] = (r, g, b)

        # Apply colors per face
        num_faces = cmds.polyEvaluate(shape, face=True)
        for face_idx in range(num_faces):
            if face_idx < len(face_ids):
                fid = face_ids[face_idx]
                if fid in id_to_color:
                    r, g, b = id_to_color[fid]
                    cmds.polyColorPerVertex(
                        "{}.f[{}]".format(obj, face_idx),
                        rgb=(r, g, b), colorDisplayOption=True)

        print("[Plasticity Link] Painted {} faces on {}.".format(num_faces, obj))


# ------------------------------------------------------------------
# UV Operations
# ------------------------------------------------------------------
def auto_unwrap_plasticity():
    """Auto-unwrap selected Plasticity meshes."""
    meshes = _get_selected_meshes()
    if not meshes:
        return

    cmds.select(meshes, r=True)

    # First mark seams at Plasticity face group boundaries
    # Then unwrap
    try:
        cmds.polyProjection(meshes, type="planar", constructionHistory=False)
        cmds.polyMapCut(meshes, constructionHistory=False)
    except Exception as e:
        print("[Plasticity Link] Unwrap failed: {}".format(e))
        return

    print("[Plasticity Link] UV unwrap complete for {} objects.".format(len(meshes)))


def pack_uv_islands():
    """Pack UV islands for selected meshes."""
    meshes = _get_selected_meshes()
    if not meshes:
        return

    try:
        cmds.u3dLayout(meshes, res=1024)
        print("[Plasticity Link] UV islands packed for {} objects.".format(len(meshes)))
    except Exception:
        # Fallback: use legacy polyMultiLayoutUV
        try:
            cmds.polyMultiLayoutUV(meshes, lm=1, sc=1, pst=2)
        except Exception as e:
            print("[Plasticity Link] Pack failed: {}".format(e))


def relax_uvs():
    """Relax UVs for selected meshes.

    Wraps Maya's unfold which is the closest equivalent.
    """
    meshes = _get_selected_meshes()
    if not meshes:
        return

    try:
        cmds.select(meshes, r=True)
        cmds.polyMapSewMove(meshes, constructionHistory=False)
        cmds.unfold(meshes, iterations=5, constructionHistory=False)
        print("[Plasticity Link] UVs relaxed for {} objects.".format(len(meshes)))
    except Exception as e:
        print("[Plasticity Link] Relax failed: {}".format(e))


# ------------------------------------------------------------------
# Checker Texture
# ------------------------------------------------------------------
def assign_uv_checker_texture():
    """Assign a UV checker material to selected meshes."""
    meshes = _get_selected_meshes()
    if not meshes:
        return

    # Create checker shader
    checker_name = "plasticity_checker_shader"
    if not cmds.objExists(checker_name):
        shader = cmds.shadingNode("lambert", asShader=True, name=checker_name)
        checker = cmds.shadingNode("checker", asTexture=True, name="plasticity_checker_texture")
        place2d = cmds.shadingNode("place2dTexture", asUtility=True, name="plasticity_place2d")
        cmds.connectAttr("{}.outColor".format(checker), "{}.color".format(shader))
        cmds.connectAttr("{}.outUV".format(place2d), "{}.uvCoord".format(checker))
        cmds.connectAttr("{}.outUvFilterSize".format(place2d), "{}.uvFilterSize".format(checker))
        sg = cmds.sets(renderable=True, noSurfaceShader=True,
                       empty=True, name="plasticity_checker_SG")
        cmds.connectAttr("{}.outColor".format(shader), "{}.surfaceShader".format(sg))
    else:
        sg = "plasticity_checker_SG"

    cmds.sets(meshes, edit=True, forceElement=sg)
    print("[Plasticity Link] Checker material assigned to {} objects.".format(len(meshes)))


def remove_uv_checker_nodes():
    """Remove the Plasticity UV checker material from the scene."""
    for node_name in ["plasticity_checker_shader", "plasticity_checker_texture",
                       "plasticity_place2d", "plasticity_checker_SG"]:
        if cmds.objExists(node_name):
            try:
                cmds.delete(node_name)
            except Exception:
                pass
    print("[Plasticity Link] Checker nodes removed.")


def select_objects_without_uvs():
    """Select all mesh objects without UV sets."""
    all_meshes = cmds.ls(type="transform")
    no_uvs = []
    for obj in all_meshes:
        shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
        if not shapes or cmds.nodeType(shapes[0]) != "mesh":
            continue
        uv_sets = cmds.polyUVSet(shapes[0], query=True, allUVSets=True) or []
        if not uv_sets:
            no_uvs.append(obj)

    if no_uvs:
        cmds.select(no_uvs, r=True)
        print("[Plasticity Link] Selected {} objects without UVs.".format(len(no_uvs)))
    else:
        print("[Plasticity Link] All meshes have UVs.")


def remove_uvs_from_selected():
    """Remove all UV sets from selected mesh objects."""
    meshes = _get_selected_meshes()
    for obj in meshes:
        shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
        if not shapes:
            continue
        uv_sets = cmds.polyUVSet(shapes[0], query=True, allUVSets=True) or []
        for uv_set in uv_sets:
            if uv_set != "map1":  # Maya requires at least one UV set
                try:
                    cmds.polyUVSet(shapes[0], delete=True, uvSet=uv_set)
                except Exception:
                    pass
    print("[Plasticity Link] Removed UVs from {} objects.".format(len(meshes)))


# ------------------------------------------------------------------
# Mesh Operations
# ------------------------------------------------------------------
def select_similar_geometry():
    """Select objects with similar vertex/poly counts and surface area."""
    meshes = _get_selected_meshes()
    if not meshes:
        return

    active = meshes[-1]  # Last selected
    shapes = cmds.listRelatives(active, shapes=True, noIntermediate=True)
    if not shapes:
        return

    shape = shapes[0]
    ref_verts = cmds.polyEvaluate(shape, vertex=True)
    ref_faces = cmds.polyEvaluate(shape, face=True)
    ref_area = cmds.polyEvaluate(shape, area=True)

    # Find similar objects
    tolerance = 0.2  # 20% tolerance
    similar = []
    all_transforms = cmds.ls(type="transform")
    for obj in all_transforms:
        obj_shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
        if not obj_shapes or cmds.nodeType(obj_shapes[0]) != "mesh":
            continue
        if obj == active:
            continue
        v = cmds.polyEvaluate(obj_shapes[0], vertex=True)
        f = cmds.polyEvaluate(obj_shapes[0], face=True)
        a = cmds.polyEvaluate(obj_shapes[0], area=True)

        vert_ratio = abs(v - ref_verts) / max(ref_verts, 1)
        face_ratio = abs(f - ref_faces) / max(ref_faces, 1)
        area_ratio = abs(a - ref_area) / max(ref_area, 0.001)

        if vert_ratio <= tolerance and face_ratio <= tolerance and area_ratio <= tolerance:
            similar.append(obj)

    if similar:
        similar.append(active)  # Include original
        cmds.select(similar, r=True)
        print("[Plasticity Link] Selected {} similar objects.".format(len(similar)))


def join_selected():
    """Combine selected mesh objects into one."""
    meshes = _get_selected_meshes()
    if len(meshes) < 2:
        print("[Plasticity Link] Select at least 2 mesh objects.")
        return
    try:
        result = cmds.polyUnite(meshes, constructionHistory=False, name="joined_mesh")
        cmds.delete(ch=True)
        print("[Plasticity Link] Joined {} objects into {}.".format(len(meshes), result[0]))
    except Exception as e:
        print("[Plasticity Link] Join failed: {}".format(e))


def separate_selected():
    """Separate selected mesh objects by loose parts."""
    meshes = _get_selected_meshes()
    if not meshes:
        return
    try:
        results = cmds.polySeparate(meshes, constructionHistory=False)
        cmds.delete(ch=True)
        print("[Plasticity Link] Separated into {} objects.".format(len(results)))
    except Exception as e:
        print("[Plasticity Link] Separate failed: {}".format(e))


def merge_non_overlapping():
    """Merge non-overlapping selected meshes."""
    meshes = _get_selected_meshes()
    if len(meshes) < 2:
        return

    # Check for overlapping bounding boxes
    merged = []
    remaining = list(meshes)
    while remaining:
        current = remaining.pop(0)
        bb = cmds.exactWorldBoundingBox(current)
        overlaps = [current]
        i = 0
        while i < len(remaining):
            other = remaining[i]
            obb = cmds.exactWorldBoundingBox(other)
            # Simple AABB intersection test
            if (bb[0] < obb[3] and bb[3] > obb[0] and
                    bb[1] < obb[4] and bb[4] > obb[1] and
                    bb[2] < obb[5] and bb[5] > obb[2]):
                i += 1  # Overlaps, keep separate
            else:
                overlaps.append(remaining.pop(i))
        if len(overlaps) > 1:
            try:
                result = cmds.polyUnite(overlaps, constructionHistory=False,
                                       name="merged_mesh")
                merged.append(result[0])
            except Exception:
                for o in overlaps:
                    merged.append(o)
        else:
            merged.append(current)

    cmds.delete(ch=True)
    print("[Plasticity Link] Merged into {} objects.".format(len(merged)))


def mirror_selected(axis="X"):
    """Duplicate and mirror selected objects around chosen axis."""
    meshes = _get_selected_meshes()
    if not meshes:
        return

    scale_map = {"X": (-1, 1, 1), "Y": (1, -1, 1), "Z": (1, 1, -1)}
    sx, sy, sz = scale_map.get(axis, (-1, 1, 1))

    for obj in meshes:
        dup = cmds.duplicate(obj, name="{}_mirror".format(obj))[0]
        cmds.setAttr("{}.sx".format(dup), sx)
        cmds.setAttr("{}.sy".format(dup), sy)
        cmds.setAttr("{}.sz".format(dup), sz)
        cmds.makeIdentity(dup, apply=True, scale=True)

    print("[Plasticity Link] Mirrored {} objects on {} axis.".format(len(meshes), axis))


def select_meshes_with_ngons():
    """Select all mesh objects that contain ngons (>4 sides)."""
    all_meshes = cmds.ls(type="transform")
    ngon_meshes = []
    for obj in all_meshes:
        shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
        if not shapes or cmds.nodeType(shapes[0]) != "mesh":
            continue
        # Check face side counts
        face_counts = cmds.polyEvaluate(shapes[0], face=True)
        triangles = cmds.polyEvaluate(shapes[0], triangle=True)
        quads = cmds.polyEvaluate(shapes[0], quad=True)
        ngons = face_counts - triangles - quads
        if ngons > 0:
            ngon_meshes.append(obj)

    if ngon_meshes:
        cmds.select(ngon_meshes, r=True)
        print("[Plasticity Link] Selected {} objects with ngons.".format(len(ngon_meshes)))


# ------------------------------------------------------------------
# History / Cleanup
# ------------------------------------------------------------------
def delete_history_selected():
    """Delete construction history on selected objects."""
    sel = cmds.ls(sl=True)
    if not sel:
        return
    cmds.delete(sel, constructionHistory=True)
    print("[Plasticity Link] History deleted on {} objects.".format(len(sel)))


def bake_history_selected():
    """Bake (delete) history — Maya equivalent of applying modifiers."""
    delete_history_selected()


def remove_materials():
    """Remove shading engines from selected objects."""
    meshes = _get_selected_meshes()
    for obj in meshes:
        shapes = cmds.listRelatives(obj, shapes=True, noIntermediate=True)
        if not shapes:
            continue
        sg_nodes = cmds.listConnections(shapes[0], type="shadingEngine")
        if sg_nodes:
            for sg in sg_nodes:
                try:
                    cmds.sets(obj, remove=sg)
                except Exception:
                    pass
    print("[Plasticity Link] Materials removed from {} objects.".format(len(meshes)))


# ------------------------------------------------------------------
# Import / Export
# ------------------------------------------------------------------
def import_fbx():
    """Import FBX file using Maya's FBX plugin."""
    fbx_file = cmds.fileDialog2(
        fileFilter="FBX (*.fbx);;All Files (*.*)",
        dialogStyle=2, fileMode=1, caption="Import FBX")
    if not fbx_file:
        return

    if not cmds.pluginInfo("fbxmaya", query=True, loaded=True):
        cmds.loadPlugin("fbxmaya")

    cmds.file(fbx_file[0], i=True, type="FBX", ignoreVersion=True,
              mergeNamespacesOnClash=False)
    print("[Plasticity Link] Imported: {}".format(fbx_file[0]))


def export_fbx():
    """Export selected objects to FBX."""
    sel = cmds.ls(sl=True)
    if not sel:
        print("[Plasticity Link] Nothing selected to export.")
        return

    fbx_file = cmds.fileDialog2(
        fileFilter="FBX (*.fbx);;All Files (*.*)",
        dialogStyle=2, fileMode=0, caption="Export FBX")
    if not fbx_file:
        return

    if not cmds.pluginInfo("fbxmaya", query=True, loaded=True):
        cmds.loadPlugin("fbxmaya")

    cmds.file(fbx_file[0], force=True, type="FBX", exportSelected=True)
    print("[Plasticity Link] Exported: {}".format(fbx_file[0]))


def import_obj():
    """Import OBJ file."""
    obj_file = cmds.fileDialog2(
        fileFilter="OBJ (*.obj);;All Files (*.*)",
        dialogStyle=2, fileMode=1, caption="Import OBJ")
    if not obj_file:
        return
    cmds.file(obj_file[0], i=True, type="OBJ", ignoreVersion=True)
    print("[Plasticity Link] Imported: {}".format(obj_file[0]))


def send_to_blender(add_subd=False):
    """Export selected as FBX, trigger existing Blender to import."""
    sel = cmds.ls(sl=True)
    if not sel:
        print("[Plasticity Link] Nothing selected.")
        return

    import tempfile, os, maya.mel
    tmp = os.path.join(tempfile.gettempdir(), "maya_to_blender.fbx")
    if not cmds.pluginInfo("fbxmaya", q=True, loaded=True):
        cmds.loadPlugin("fbxmaya")
    maya.mel.eval('FBXExport -f "{}" -s'.format(tmp.replace("\\", "/")))
    print("[Plasticity Link] Exported FBX: {}".format(tmp))

    trigger = os.path.join(tempfile.gettempdir(), "maya_blender_trigger.txt")
    with open(trigger, 'w') as f:
        f.write("subd" if add_subd else "import")
    print("[Plasticity Link] Trigger sent to Blender — import in progress.")


def install_blender_bridge():
    """Copy blender_bridge.py to Blender's addons directory and enable it."""
    import os, shutil, subprocess
    from . import preferences

    saved = preferences.settings.get("blender_path", "")
    blender_exe = saved if (saved and os.path.exists(saved)) else None

    if not blender_exe:
        for bp in [r"C:\Program Files\Blender Foundation\Blender 4.2\blender.exe",
                   r"C:\Program Files\Blender Foundation\Blender\blender.exe"]:
            if os.path.exists(bp):
                blender_exe = bp
                break
    if not blender_exe:
        print("[Plasticity Link] Blender not found — set path in Preferences first.")
        return

    # Find Blender's addons directory
    blender_root = os.path.dirname(blender_exe)
    addon_dir = None

    # Method 1: {blender_root}/X.XX/scripts/addons/ (standard layout)
    for d in os.listdir(blender_root):
        candidate = os.path.join(blender_root, d, "scripts", "addons")
        if os.path.isdir(candidate):
            addon_dir = candidate
            break

    # Method 2: {blender_root}/scripts/addons/ (alternate layout)
    if not addon_dir:
        candidate = os.path.join(blender_root, "scripts", "addons")
        if os.path.isdir(candidate):
            addon_dir = candidate

    # Method 3: %APPDATA%/Blender Foundation/Blender/X.XX/scripts/addons/
    if not addon_dir:
        appdata = os.environ.get("APPDATA", "")
        import glob
        patterns = glob.glob(os.path.join(
            appdata, "Blender Foundation", "Blender", "*", "scripts", "addons"))
        if patterns:
            addon_dir = patterns[0]

    if not addon_dir:
        print("[Plasticity Link] Could not find Blender addons directory.")
        print("[Plasticity Link] Tried: {}/*/scripts/addons/".format(blender_root))
        return

    # Copy the entire Maya_to_blender folder to Blender's addons
    src_dir = os.path.join(os.path.dirname(__file__), "Maya_to_blender")
    dst_dir = os.path.join(addon_dir, "Maya_to_blender")
    if os.path.exists(dst_dir):
        shutil.rmtree(dst_dir)
    shutil.copytree(src_dir, dst_dir)
    print("[Plasticity Link] Installed Maya_to_blender to: {}".format(dst_dir))

    # Enable via background Blender (no window)
    try:
        subprocess.Popen([blender_exe, "--background", "--python-expr",
            "import bpy; bpy.ops.preferences.addon_enable(module='Maya_to_blender'); "
            "bpy.ops.wm.save_userpref()"],
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0)
        print("[Plasticity Link] Addon auto-enabled in Blender (background).")
    except Exception as e:
        print("[Plasticity Link] Enable manually: Blender -> Preferences -> Add-ons -> Maya Link Bridge")


def open_blender():
    """Launch Blender application."""
    import os, subprocess
    from . import preferences
    saved = preferences.settings.get("blender_path", "")
    if saved and os.path.exists(saved):
        subprocess.Popen([saved])
        print("[Plasticity Link] Blender launched.")
        return
    # Fallbacks
    for bp in [r"C:\Program Files\Blender Foundation\Blender 4.2\blender.exe",
               r"C:\Program Files\Blender Foundation\Blender\blender.exe"]:
        if os.path.exists(bp):
            subprocess.Popen([bp])
            print("[Plasticity Link] Blender launched.")
            return
    print("[Plasticity Link] Blender not found — set path in Preferences.")

def export_obj():
    """Export selected objects to OBJ."""
    sel = cmds.ls(sl=True)
    if not sel:
        print("[Plasticity Link] Nothing selected to export.")
        return

    obj_file = cmds.fileDialog2(
        fileFilter="OBJ (*.obj);;All Files (*.*)",
        dialogStyle=2, fileMode=0, caption="Export OBJ")
    if not obj_file:
        return

    cmds.file(obj_file[0], force=True, type="OBJ", exportSelected=True)
    print("[Plasticity Link] Exported: {}".format(obj_file[0]))
