# -*- coding: utf-8 -*-
# Rhino script: read crease JSON (from Maya plugin) and match edges for SubD crease.
# 1. Import FBX in Rhino, 2. Run this script, 3. Select JSON file, 4. Select mesh

import rhinoscriptsyntax as rs
import json

MATCH_TOLERANCE = 0.01


def find_matching_edges(obj_id, crease_data):
    mesh = rs.coercemesh(obj_id)
    if not mesh:
        return []

    import Rhino.Geometry as rg
    rg_mesh = rg.Mesh()
    for v in mesh.Vertices:
        rg_mesh.Vertices.Add(rg.Point3d(v.X, v.Y, v.Z))
    for f in mesh.Faces:
        if f.IsQuad:
            rg_mesh.Faces.AddFace(f.A, f.B, f.C, f.D)
        else:
            rg_mesh.Faces.AddFace(f.A, f.B, f.C)

    matched = []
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
                d1 = p0.DistanceToSquared(tv0) + p1.DistanceToSquared(tv1)
                d2 = p0.DistanceToSquared(tv1) + p1.DistanceToSquared(tv0)
                d = min(d1, d2)
                if d < best_dist:
                    best_dist = d
                    best_edge = i
        if best_dist < tol_sq and best_edge >= 0:
            matched.append(best_edge)
    return matched


def main():
    json_path = rs.OpenFileName("Select crease JSON file",
                                 "JSON (*.json)|*.json||")
    if not json_path:
        return
    with open(json_path, 'r') as f:
        crease_data = json.load(f)
    edges_in_file = len(crease_data.get("crease_edges", []))
    obj_name = crease_data.get("object", "unknown")
    print("JSON: '{}' with {} crease edges".format(obj_name, edges_in_file))

    sel = rs.GetObjects("Select imported FBX mesh(es) to apply crease",
                         filter=8 + 16 + 32)
    if not sel:
        return
    total = 0
    for obj_id in sel:
        matched = find_matching_edges(obj_id, crease_data)
        if matched:
            print("{}: {}/{} matched".format(
                rs.ObjectName(obj_id) or str(obj_id), len(matched), edges_in_file))
            rs.SelectObject(obj_id)
            total += len(matched)
        else:
            print("{}: no match".format(rs.ObjectName(obj_id) or str(obj_id)))
    print("---")
    print("Matched {}/{} edges".format(total, edges_in_file))
    if total > 0:
        print("Next: select object -> _ToSubD -> SubD edit mode -> _Crease")


if __name__ == "__main__":
    main()
