"""
Rhino script: detect hard edges on imported FBX mesh for SubD creasing.

Usage:
  1. Import FBX in Rhino
  2. Run: _RunPythonScript, select this file
  3. Select mesh(es), enter angle threshold
  4. Script reports hard edge count
  5. Use _ToSubD to convert, then manually _Crease on desired edges
"""

import rhinoscriptsyntax as rs
import math

THRESHOLD = 30.0  # degrees


def find_hard_edges(obj_id, threshold):
    """Analyze mesh and return hard edge info for display."""
    mesh = rs.coercemesh(obj_id)
    if not mesh:
        return None, []

    # Build RhinoCommon mesh for topology analysis
    import Rhino.Geometry as rg
    rg_mesh = rg.Mesh()
    for v in mesh.Vertices:
        rg_mesh.Vertices.Add(v)
    for f in mesh.Faces:
        if f.IsQuad:
            rg_mesh.Faces.AddFace(f.A, f.B, f.C, f.D)
        else:
            rg_mesh.Faces.AddFace(f.A, f.B, f.C)
    rg_mesh.FaceNormals.ComputeFaceNormals()
    rg_mesh.Normals.ComputeNormals()

    hard_edges = []
    edge_count = rg_mesh.TopologyEdges.Count
    for i in range(edge_count):
        faces = rg_mesh.TopologyEdges.GetConnectedFaces(i)
        if len(faces) == 2:
            n0 = rg_mesh.FaceNormals[faces[0]]
            n1 = rg_mesh.FaceNormals[faces[1]]
            dot = max(-1.0, min(1.0, n0 * n1))
            angle = math.degrees(math.acos(dot))
            if angle > threshold:
                hard_edges.append(i)
    return rg_mesh, hard_edges


def main():
    sel = rs.GetObjects("Select mesh/polysurface to analyze",
                         filter=8 + 16 + 32)
    if not sel:
        return

    angle_str = rs.GetString("Angle threshold (degrees, default 30):", "30")
    try:
        threshold = float(angle_str) if angle_str else THRESHOLD
    except ValueError:
        threshold = THRESHOLD

    print("--- Crease Edge Detection ---")
    print("Threshold: {} degrees".format(threshold))

    total = 0
    for obj_id in sel:
        name = rs.ObjectName(obj_id) or str(obj_id)
        mesh = rs.coercemesh(obj_id)
        if not mesh:
            # Try converting polysurface/brep
            mp = rs.MeshPolyline(obj_id)
            if mp:
                tmp_id = rs.AddMesh(mp)
                mesh = rs.coercemesh(tmp_id)
                rs.DeleteObject(tmp_id)

        if not mesh:
            print("{}: could not convert to mesh".format(name))
            continue

        rg_mesh, hard = find_hard_edges(obj_id, threshold)
        total += len(hard)

        if hard:
            edge_pct = 100.0 * len(hard) / max(1, rg_mesh.TopologyEdges.Count)
            print("{}: {} / {} edges ({:.0f}%) are crease candidates".format(
                name, len(hard), rg_mesh.TopologyEdges.Count, edge_pct))
        else:
            print("{}: 0 crease edges (mesh is all smooth)".format(name))

    print("---")
    if total > 0:
        print("{} total crease edges detected.".format(total))
        print("Next steps:")
        print("  1. Select the mesh")
        print("  2. Run _ToSubD to convert to SubD")
        print("  3. Enter SubD edit mode, select edges, run _Crease")
    else:
        print("No crease edges found. Try lowering the angle threshold.")

    rs.EnableRedraw(True)


if __name__ == "__main__":
    main()
