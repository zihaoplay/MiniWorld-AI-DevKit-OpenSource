"""Read the sight axis from Blender markers and check its mesh clearance."""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree


def marker(name, depsgraph):
    obj = bpy.data.objects.get(name)
    if obj is None or obj.type != "EMPTY":
        raise ValueError(f"Add an Empty marker named {name!r} to the model.")
    return obj.evaluated_get(depsgraph).matrix_world.copy()


def mesh_hit(obj, depsgraph, eye, direction, limit):
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        if not mesh or not mesh.polygons:
            return None
        vertices = [evaluated.matrix_world @ vertex.co for vertex in mesh.vertices]
        polygons = [tuple(poly.vertices) for poly in mesh.polygons]
        tree = BVHTree.FromPolygons(vertices, polygons)
        point, _, _, distance = tree.ray_cast(eye, direction, limit)
        if point is not None:
            return {"object": obj.name, "point": list(point), "distance": distance}
        return None
    finally:
        evaluated.to_mesh_clear()


def preview_correction(scene, camera, grip, rear, front, eye_relief, source_basis):
    if camera.type != "CAMERA" or camera.data.type != "PERSP":
        raise ValueError("The ADS preview must be a perspective camera.")
    rotation = camera.matrix_world.to_quaternion()
    image_center = sum(camera.data.view_frame(scene=scene), Vector((0, 0, 0))) / 4
    forward = (rotation @ image_center).normalized()
    right = forward.cross(rotation @ Vector((0, 1, 0))).normalized()
    up = right.cross(forward).normalized()
    target_basis = Matrix((right, up, -forward)).transposed()
    turn = target_basis @ source_basis.transposed()
    target_rear = camera.matrix_world.translation + forward * eye_relief
    translation = target_rear - (grip + turn @ (rear - grip))
    target_front = grip + turn @ (front - grip) + translation
    return {
        "camera": camera.name,
        "rotation_about_grip_quaternion": list(turn.to_quaternion()),
        "translation_after_rotation_world": list(translation),
        "current_angular_error_degrees": math.degrees((-source_basis.col[2]).angle(forward)),
        "current_rear_uv": list(world_to_camera_view(scene, camera, rear))[:2],
        "current_front_uv": list(world_to_camera_view(scene, camera, front))[:2],
        "solved_rear_uv": list(world_to_camera_view(scene, camera, target_rear))[:2],
        "solved_front_uv": list(world_to_camera_view(scene, camera, target_front))[:2],
    }


def inspect(collection, eye_relief, terminal_surface, ignored_surfaces, frame=None, camera=None):
    if not math.isfinite(eye_relief) or eye_relief <= 0:
        raise ValueError("Eye relief must be a positive length in Blender units.")
    scene = bpy.context.scene
    if frame is not None:
        scene.frame_set(frame)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    grip = marker("ADS_Grip", depsgraph)
    rear = marker("ADS_Rear", depsgraph).translation
    front = marker("ADS_Front", depsgraph).translation
    delta = front - rear
    if delta.length < 1e-7:
        raise ValueError("The rear and front aiming markers must be distinct.")
    direction = delta.normalized()
    eye = rear - direction * eye_relief
    front_distance = (front - eye).length
    tolerance = max(front_distance * 1e-5, 1e-7)
    meshes = {obj.name: obj for obj in collection.all_objects if obj.type == "MESH"}
    if not meshes:
        raise ValueError("The selected assembly collection contains no meshes.")
    unknown = set(ignored_surfaces) - set(meshes)
    if unknown or (terminal_surface and terminal_surface not in meshes):
        raise ValueError("Transparent and terminal surfaces must name meshes in the assembly.")
    if terminal_surface in ignored_surfaces:
        raise ValueError("A terminal surface cannot also be ignored.")

    hits = []
    for name, mesh in meshes.items():
        if name not in ignored_surfaces:
            hit = mesh_hit(mesh, depsgraph, eye, direction, front_distance + tolerance)
            if hit:
                hits.append(hit)
    first = min(hits, key=lambda hit: hit["distance"]) if hits else None
    if terminal_surface:
        clear = first is not None and first["object"] == terminal_surface
    else:
        clear = first is None or first["distance"] >= front_distance - tolerance

    grip_inverse = grip.inverted()
    grip_rotation = grip.to_quaternion()
    right = direction.cross(grip_rotation @ Vector((0, 0, 1)))
    if right.length < 1e-7:
        right = direction.cross(grip_rotation @ Vector((0, 1, 0)))
    right.normalize()
    up = right.cross(direction).normalized()
    report = {
        "calibration_frame": scene.frame_current,
        "rear_from_grip": list(grip_inverse @ rear),
        "front_from_grip": list(grip_inverse @ front),
        "axis_from_grip": list((grip_inverse.to_3x3() @ direction).normalized()),
        "eye_from_grip": list(grip_inverse @ eye),
        "sight_length": delta.length,
        "preview_eye_world": list(eye),
        "preview_right_world": list(right),
        "preview_up_world": list(up),
        "preview_forward_world": list(direction),
        "eye_to_front": front_distance,
        "first_intersection": first,
        "terminal_surface": terminal_surface,
        "clear_to_aim_point": clear,
    }
    if camera is not None:
        basis = Matrix((right, up, -direction)).transposed()
        report["preview_pose_correction"] = preview_correction(
            scene, camera, grip.translation, rear, front, eye_relief, basis
        )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collection", required=True, help="Assembly collection with all sight and gun meshes")
    parser.add_argument("--eye-relief", required=True, type=float, help="Eye-to-rear separation in Blender units")
    parser.add_argument("--terminal-surface", help="Separate mesh of the intentional front bead hit")
    parser.add_argument("--ads-transparent", action="append", default=[], help="A named mesh proven transparent in ADS")
    parser.add_argument("--frame", type=int)
    parser.add_argument("--camera", help="Optional perspective camera to solve the model pose against")
    parser.add_argument("--output", type=Path, help="Optional JSON report path")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    collection = bpy.data.collections.get(args.collection)
    if collection is None:
        raise ValueError(f"Unknown assembly collection {args.collection!r}.")
    camera = bpy.data.objects.get(args.camera) if args.camera else None
    if args.camera and camera is None:
        raise ValueError(f"Unknown preview camera {args.camera!r}.")
    report = inspect(collection, args.eye_relief, args.terminal_surface, args.ads_transparent, args.frame, camera)
    result = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False)
    if args.output:
        args.output.write_text(result, encoding="utf-8")
    print(result)
    if not report["clear_to_aim_point"]:
        raise RuntimeError("The target optical line is blocked or misses its intended front surface.")


if __name__ == "__main__":
    main()
