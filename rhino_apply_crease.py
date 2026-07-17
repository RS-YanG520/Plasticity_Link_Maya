# Rhino script: detect hard edges on imported FBX mesh and apply SubD crease.
# Usage: In Rhino, command: RunPythonScript, select this file.
# Or drag this .py file into the Rhino viewport.

import rhinoscriptsyntax as rs
import math

ANGLE_DEFAULT = 30.0


def find_hard_edge_indices(mesh_id, threshold):
    """Return list of topology edge indices where face angle > threshold."""
    # Get mesh geometry via Rhino.Geometry
    mesh = rs.coercemesh(mesh_id)
    if not mesh:
        print("Could not get mesh from object.")
        return []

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

    hard = []
    edge_count = rg_mesh.TopologyEdges.Count
    for i in range(edge_count):
        faces = rg_mesh.TopologyEdges.GetConnectedFaces(i)
        if len(faces) == 2:
            f0, f1 = faces[0], faces[1]
            n0 = rg_mesh.FaceNormals[f0]
            n1 = rg_mesh.FaceNormals[f1]
            dot = max(-1.0, min(1.0, n0 * n1))
            angle = math.degrees(math.acos(dot))
            if angle > threshold:
                hard.append(i)
    return hard


def main():
    sel = rs.GetObjects("Select mesh/polysurface objects", filter=8 + 16 + 32)
    if not sel:
        return

    angle_str = rs.GetString("Angle threshold (degrees, default 30):", str(ANGLE_DEFAULT))
    try:
        threshold = float(angle_str) if angle_str else ANGLE_DEFAULT
    except ValueError:
        threshold = ANGLE_DEFAULT

    print("Angle threshold: {} degrees".format(threshold))
    total = 0
    for obj_id in sel:
        if rs.IsMesh(obj_id):
            hard = find_hard_edge_indices(obj_id, threshold)
            if hard:
                # Select the object and its hard edges
                rs.SelectObject(obj_id)
                # Select each hard edge by its topology vertices
                mesh = rs.coercemesh(obj_id)
                import Rhino.Geometry as rg
                rg_mesh = rg.Mesh()
                for v in mesh.Vertices:
                    rg_mesh.Vertices.Add(v)
                for f in mesh.Faces:
                    if f.IsQuad:
                        rg_mesh.Faces.AddFace(f.A, f.B, f.C, f.D)
                    else:
                        rg_mesh.Faces.AddFace(f.A, f.B, f.C)

                edge_count = rg_mesh.TopologyEdges.Count
                for i in hard:
                    verts = rg_mesh.TopologyEdges.GetTopologyVertices(i)
                    if len(verts) == 2:
                        # Select edge as sub-object
                        rs.SelectSubObject(obj_id, i, 2)  # type 2 = edge in SubD/mesh context
                total += len(hard)
                print("{}: {} crease edges found".format(rs.ObjectName(obj_id), len(hard)))
            else:
                print("{}: no crease edges (all smooth)".format(rs.ObjectName(obj_id)))
        elif rs.IsPolysurface(obj_id) or rs.IsBrep(obj_id):
            # Convert to mesh first
            mp = rs.MeshPolyline(obj_id)
            if mp:
                mesh_id = rs.AddMesh(mp)
                if mesh_id:
                    hard = find_hard_edge_indices(mesh_id, threshold)
                    if hard:
                        rs.SelectObject(mesh_id)
                        print("{}: {} crease edges found (converted to mesh)".format(
                            rs.ObjectName(obj_id), len(hard)))
                        total += len(hard)
                    else:
                        print("{}: no crease edges".format(rs.ObjectName(obj_id)))
                    rs.DeleteObject(mesh_id)
        else:
            print("{}: unsupported object type".format(rs.ObjectName(obj_id)))

    if total > 0:
        print("Total: {} crease edges detected.".format(total))
        print("Selected objects have hard edges highlighted.")
        print("Use Rhino's _ToSubD command to convert, then _Crease to apply.")
    else:
        print("No crease edges found.")


if __name__ == "__main__":
    main()
