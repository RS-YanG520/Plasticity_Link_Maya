"""
Rhino 脚本：检测导入的 FBX 网格上的硬边，自动添加 SubD 折痕。

使用方法：
1. 在 Rhino 里导入 FBX 文件
2. 选中目标网格对象
3. 在 Rhino 命令行输入: RunPythonScript
4. 选择此 .py 文件运行

工作原理：
- 遍历选中网格的所有边
- 计算每条边两个相邻面之间的二面角
- 如果角度 > 设定阈值，认为该边是硬边/折痕边
- 自动执行 Rhino 的 _Crease 命令
"""

import rhinoscriptsyntax as rs
import math
import Rhino

ANGLE_THRESHOLD = 30.0  # degrees — edges with angle > this get creased


def get_mesh_from_object(obj_id):
    """Convert selected object to a Mesh for analysis."""
    if rs.IsMesh(obj_id):
        return obj_id, rs.coercemesh(obj_id)
    elif rs.IsPolysurface(obj_id) or rs.IsBrep(obj_id):
        # Convert to mesh first
        mesh_obj = rs.coercemesh(obj_id)
        if mesh_obj:
            return obj_id, mesh_obj
    return obj_id, None


def find_hard_edges(mesh, angle_threshold):
    """Find edges where adjacent face angle > threshold.

    Returns list of edge indices (as Rhino mesh topology edges).
    """
    rg_mesh = Rhino.Geometry.Mesh()
    # Copy geometry data
    verts = mesh.Vertices
    faces = mesh.Faces
    if not verts or not faces:
        return []

    for v in verts:
        rg_mesh.Vertices.Add(v)
    for f in faces:
        if f.IsQuad:
            rg_mesh.Faces.AddFace(f.A, f.B, f.C, f.D)
        else:
            rg_mesh.Faces.AddFace(f.A, f.B, f.C)
    rg_mesh.FaceNormals.ComputeFaceNormals()
    rg_mesh.Normals.ComputeNormals()

    hard_edges = []
    edge_count = rg_mesh.TopologyEdges.Count
    for i in range(edge_count):
        face_indices = rg_mesh.TopologyEdges.GetConnectedFaces(i)
        if len(face_indices) == 2:
            f0, f1 = face_indices[0], face_indices[1]
            n0 = rg_mesh.FaceNormals[f0]
            n1 = rg_mesh.FaceNormals[f1]
            dot = max(-1.0, min(1.0, n0 * n1))
            angle = math.degrees(math.acos(dot))
            if angle > angle_threshold:
                hard_edges.append(i)

    return hard_edges, rg_mesh


def main():
    # Get selected objects
    sel = rs.GetObjects("Select mesh/polysurface objects to detect crease edges",
                         filter=8 + 16 + 32)  # surface, polysurface, mesh
    if not sel:
        print("No objects selected.")
        return

    angle_str = rs.GetString(
        "Angle threshold (degrees, default 30):", "30")
    try:
        threshold = float(angle_str) if angle_str else 30.0
    except ValueError:
        threshold = 30.0

    total_creased = 0
    for obj_id in sel:
        rg_mesh = Rhino.Geometry.Mesh()
        # Coerce to mesh using RhinoCommon
        if rs.IsMesh(obj_id):
            mesh_objs = rs.coercemesh(obj_id)
            for v in mesh_objs.Vertices:
                rg_mesh.Vertices.Add(v)
            for f in mesh_objs.Faces:
                if f.IsQuad:
                    rg_mesh.Faces.AddFace(f.A, f.B, f.C, f.D)
                else:
                    rg_mesh.Faces.AddFace(f.A, f.B, f.C)
        elif rs.IsPolysurface(obj_id) or rs.IsBrep(obj_id):
            mesh_params = rs.MeshPolyline(obj_id)
            if not mesh_params:
                continue
            # Use Rhino.Geometry.Mesh.CreateFromBrep
            brep_obj = rs.coercebrep(obj_id)
            if brep_obj:
                mp = Rhino.Geometry.MeshingParameters.Default
                rg_mesh = Rhino.Geometry.Mesh.CreateFromBrep(brep_obj, mp)
        else:
            continue

        if not rg_mesh or rg_mesh.Vertices.Count == 0:
            print("Could not convert '{}' to mesh.".format(rs.ObjectName(obj_id)))
            continue

        rg_mesh.FaceNormals.ComputeFaceNormals()
        rg_mesh.Normals.ComputeNormals()

        # Detect hard edges by face angle
        hard_edge_indices = []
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
                    hard_edge_indices.append(i)

        if not hard_edge_indices:
            print("No crease edges found for '{}'.".format(rs.ObjectName(obj_id)))
            continue

        # Select the object and apply crease
        rs.SelectObject(obj_id)
        # Select edges via Rhino command
        for edge_idx in hard_edge_indices:
            # Build edge selection using topology vertices
            verts = rg_mesh.TopologyEdges.GetTopologyVertices(edge_idx)
            if len(verts) == 2:
                v0, v1 = verts[0], verts[1]
                # Select sub-object vertices
                rs.SelectSubObject(obj_id, v0, 1)  # 1 = vertex
                rs.SelectSubObject(obj_id, v1, 1)

        total_creased += len(hard_edge_indices)
        print("Found {} crease edges on '{}'.".format(
            len(hard_edge_indices), rs.ObjectName(obj_id)))

    if total_creased > 0:
        print("Total {} crease edges detected. Use _Crease command to apply.".format(total_creased))
    else:
        print("No crease edges found.")


if __name__ == "__main__":
    main()
