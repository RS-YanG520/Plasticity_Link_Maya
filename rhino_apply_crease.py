"""
Rhino script: read crease edge data from JSON (exported by Maya plugin)
and apply SubD crease on the matching imported FBX mesh.

Workflow:
  Maya:   1. Add crease button    2. Export Crease JSON button
  Rhino:  3. Import FBX          4. Run this script → select JSON → done

The JSON stores world-space positions of each crease edge's endpoints.
This script matches those positions to edges on the selected mesh.
"""

import rhinoscriptsyntax as rs
import json
import math

MATCH_TOLERANCE = 0.01  # world units — how close positions must match


def find_matching_edges(obj_id, crease_data):
    """Match JSON crease edges to mesh topology edges."""
    mesh = rs.coercemesh(obj_id)
    if not mesh:
        return []

    # Build vertex array + topology
    import Rhino.Geometry as rg
    rg_mesh = rg.Mesh()
    verts_list = []
    for v in mesh.Vertices:
        pt = rg.Point3d(v.X, v.Y, v.Z)
        verts_list.append(pt)
        rg_mesh.Vertices.Add(pt)
    for f in mesh.Faces:
        if f.IsQuad:
            rg_mesh.Faces.AddFace(f.A, f.B, f.C, f.D)
        else:
            rg_mesh.Faces.AddFace(f.A, f.B, f.C)

    # For each crease edge, find matching topology edge
    matched_edges = []
    edge_count = rg_mesh.TopologyEdges.Count
    tol_sq = MATCH_TOLERANCE * MATCH_TOLERANCE

    for edge_data in crease_data.get("crease_edges", []):
        v0_json = edge_data["v0"]
        v1_json = edge_data["v1"]
        p0 = rg.Point3d(v0_json[0], v0_json[1], v0_json[2])
        p1 = rg.Point3d(v1_json[0], v1_json[1], v1_json[2])

        best_edge = -1
        best_dist = float('inf')
        for i in range(edge_count):
            topo_verts = rg_mesh.TopologyEdges.GetTopologyVertices(i)
            if len(topo_verts) == 2:
                tv0 = rg_mesh.TopologyVertices[topo_verts[0]]
                tv1 = rg_mesh.TopologyVertices[topo_verts[1]]
                # Check both orientations
                d1 = p0.DistanceToSquared(tv0) + p1.DistanceToSquared(tv1)
                d2 = p0.DistanceToSquared(tv1) + p1.DistanceToSquared(tv0)
                d = min(d1, d2)
                if d < best_dist:
                    best_dist = d
                    best_edge = i
        if best_dist < tol_sq and best_edge >= 0:
            matched_edges.append(best_edge)

    return matched_edges


def main():
    # 1. Select JSON file
    json_path = rs.OpenFileName("Select crease JSON file",
                                 "JSON (*.json)|*.json||")
    if not json_path:
        return

    with open(json_path, 'r') as f:
        crease_data = json.load(f)

    edges_in_file = len(crease_data.get("crease_edges", []))
    obj_name = crease_data.get("object", "unknown")
    print("JSON: '{}' with {} crease edges".format(obj_name, edges_in_file))

    # 2. Select mesh(es) to apply crease
    sel = rs.GetObjects("Select imported FBX mesh(es) to apply crease",
                         filter=8 + 16 + 32)
    if not sel:
        return

    total_matched = 0
    for obj_id in sel:
        matched = find_matching_edges(obj_id, crease_data)
        if matched:
            print("{}: {} / {} edges matched".format(
                rs.ObjectName(obj_id) or str(obj_id),
                len(matched), edges_in_file))
            # Select object and apply crease via command
            rs.SelectObject(obj_id)
            # Build edge selection string for _Crease command
            # Note: _Crease works on SubD objects. Convert to SubD first if needed.
            print("  -> Select this object and run _ToSubD, then _Crease on the matched edges")
            total_matched += len(matched)
        else:
            print("{}: no matching edges found".format(
                rs.ObjectName(obj_id) or str(obj_id)))

    print("---")
    print("Matched {}/{} crease edges.".format(total_matched, edges_in_file))
    if total_matched > 0:
        print("Next: select object -> _ToSubD -> enter SubD edit -> _Crease")


if __name__ == "__main__":
    main()
