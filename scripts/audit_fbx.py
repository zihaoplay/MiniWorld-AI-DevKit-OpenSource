"""Blender background only. Re-import temporary FBX copies, check meshes, optionally render and export rigid viewer data."""

import argparse
import base64
import hashlib
import json
import shutil
import struct
import sys
import tempfile
import zlib
from collections import defaultdict
from pathlib import Path

import bpy
from io_scene_fbx import parse_fbx
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from asset_studio import snap, studio
from surface_finish import normal_summary


def need(test, msg):
    if not test:
        raise ValueError(msg)


def coverage(meshes, spec, threshold):
    x, z, rx, rz = spec
    need(min(rx, rz) > 0, "正半径")
    surfaces = {}
    for ob in meshes:
        points = [ob.matrix_world @ v.co for v in ob.data.vertices]
        surfaces[ob.name] = BVHTree.FromPolygons(
            points, [tuple(p.vertices) for p in ob.data.polygons]
        )
    top = max((ob.matrix_world @ v.co).y for ob in meshes for v in ob.data.vertices) + 1

    def hits(u, v):
        return [
            key
            for key, tree in surfaces.items()
            if tree.ray_cast((u, top, v), (0, -1, 0))[0] is not None
        ]

    center = hits(x, z)
    need(center and "lens" not in center, "中心必须命中常显图形，并避开 lens 子网格")
    samples = [
        not hits(x + i * rx / 80, z + j * rz / 80)
        for i in range(-80, 81)
        for j in range(-80, 81)
        if i * i + j * j <= 6400
    ]
    clear = 100 * sum(samples) / len(samples)
    need(clear >= threshold, f"通透比例不足 {clear:.2f}%")
    return dict(center=center, clear_pct=round(clear, 2), samples=len(samples))


def tracks(arm, groups, actions):
    result = {}
    if arm:
        arm.animation_data_create()
        w = arm.matrix_world.copy()
        iw = w.inverted()
        for key, ac in actions.items():
            arm.animation_data.action = ac
            seq = []
            for frame in range(round(ac.frame_range[0]), round(ac.frame_range[1]) + 1):
                bpy.context.scene.frame_set(frame)
                sample = {}
                for g in groups:
                    bone = arm.pose.bones[g]
                    m = w @ bone.matrix @ bone.bone.matrix_local.inverted() @ iw
                    need(all(abs(v - 1) < 0.001 for v in m.to_scale()), "展柜不支持变形缩放")
                    q = m.to_quaternion()
                    sample[g] = [round(k, 6) for k in (*m.translation, q.x, q.y, q.z, q.w)]
                seq.append(sample)
            result[key] = seq if len(seq) > 1 else seq * 2
    result.setdefault("idle", [{k: [0, 0, 0, 0, 0, 0, 1] for k in groups}] * 2)
    return result


def inspect(source, opt):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tree, version = parse_fbx.parse(str(source))
    need(version == 7400, "需要 Binary FBX 7.4")
    nodes = next(t for t in tree.elems if t.id == b"Objects")
    images = {}
    for t in nodes.elems:
        if t.id != b"Video":
            continue
        name = t.props[1].split(b"\0")[0].decode("utf8")
        blob = next((v.props[0] for v in t.elems if v.id == b"Content" and v.props), b"")
        need(blob and name not in images, "贴图未嵌入或重名 " + name)
        if opt.textures:
            need(
                name == Path(name).name and (opt.textures / name).read_bytes() == blob,
                "内嵌图与源图不一致 " + name,
            )
        images[name] = len(blob)
    need(len(images) == opt.embedded, f"内嵌图数量 {len(images)}")
    bpy.ops.import_scene.fbx(
        filepath=str(source),
        use_anim=True,
        use_custom_normals=True,
        ignore_leaf_bones=False,
        automatic_bone_orientation=False,
        use_image_search=False,
    )
    need(
        len(bpy.data.images) >= opt.embedded
        and all(tuple(im.size) == (opt.pixels, opt.pixels) for im in bpy.data.images),
        "图像丢失或尺寸不符",
    )
    sc = bpy.context.scene
    sc.frame_set(1)
    bpy.context.view_layer.update()
    meshes = [o for o in sc.objects if o.type == "MESH"]
    arms = [o for o in sc.objects if o.type == "ARMATURE"]
    need(meshes and 1 <= len(bpy.data.materials) <= opt.materials, "材质数不符或无网格")
    if opt.lens:
        lens = bpy.data.objects.get("lens")
        need(
            lens in meshes and lens.parent in meshes and len(lens.data.materials) == 1,
            "lens 的父级、名称或材质数不符",
        )
    faces = {}
    duplicate = []
    degenerate = []
    total = 0
    buffers = defaultdict(bytearray)
    normals = defaultdict(bytearray)
    shading = []
    for ob in meshes:
        m = ob.data
        m.calc_loop_triangles()
        report = normal_summary(ob)
        shading.append(report)
        if getattr(opt, "check_smooth", False):
            need(report["custom_normals"], f"{ob.name} 导入后缺少自定义法线")
            need(report["split_normals_on_shared_curves"] == 0, f"{ob.name} 共享曲面出现断裂法线")
        normal_matrix = ob.matrix_world.to_3x3().inverted().transposed()
        normal_field = m.corner_normals
        need(m.uv_layers.active is not None, f"{ob.name} 缺少 UV")
        uv = m.uv_layers.active.data
        coords = [ob.matrix_world @ v.co for v in m.vertices]
        names = []
        for v in m.vertices:
            name = "static"
            if arms and (opt.viewer or opt.rigid):
                good = [w for w in v.groups if w.weight > 1e-5]
                need(len(good) == 1 and abs(good[0].weight - 1) < 1e-5, "需要单一刚性权重")
                name = ob.vertex_groups[good[0].group].name
            names.append(name)
        for f in m.loop_triangles:
            total += 1
            key = tuple(sorted(tuple(round(c * 1e6) for c in coords[i]) for i in f.vertices))
            ref = (ob.name, f.index)
            if key in faces:
                duplicate.append((faces[key], ref))
            faces[key] = ref
            if f.area < 1e-12:
                degenerate.append(ref)
            if opt.viewer:
                group = names[f.vertices[0]]
                need(all(names[v] == group for v in f.vertices), "展柜需要逐面刚性分组")
                for li in f.loops:
                    pos = coords[m.loops[li].vertex_index]
                    nrm = (normal_matrix @ normal_field[li].vector).normalized()
                    need(0.999 < nrm.length < 1.001, f"{ob.name} 法线向量无效")
                    normals[group] += struct.pack("<hhh", *[round(c * 32767) for c in nrm])
                    u, v = uv[li].uv
                    need(min(u, v) >= -1e-5 and max(u, v) <= 1.00001, "展柜 UV 限于 0 到 1")
                    buffers[group] += struct.pack(
                        "<hhhHH", *[round(c * 32000) for c in pos], round(u * 65535), round(v * 65535)
                    )
    if getattr(opt, "check_smooth", False):
        need(
            any(v["varying_faces"] for v in shading),
            "没有检测到具有插值法线的面，复查导入器或模型是否有意切面",
        )
    need(0 < total <= opt.max_triangles, f"三角面数量 {total}")
    need(
        not duplicate and not degenerate,
        f"重面 {len(duplicate)} {duplicate[:3]} 退化面 {len(degenerate)} {degenerate[:3]}",
    )
    actions = {}
    for a in bpy.data.actions:
        key = a.name.rsplit("|", 1)[-1].removeprefix(opt.strip_prefix)
        need(key not in actions, "动作短名重复 " + key)
        actions[key] = a
    need(not set(opt.require) - set(actions), f"缺少动作 {set(opt.require) - set(actions)}")
    rec = dict(
        file=source.name,
        sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        version=version,
        shading=shading,
        embedded=images,
        triangles=total,
        materials=len(bpy.data.materials),
        meshes=[o.name for o in meshes],
        duplicates=0,
        degenerate=0,
        actions={k: dict(name=a.name, frames=list(a.frame_range)) for k, a in actions.items()},
    )
    if opt.marker:
        rec["marker"] = coverage(meshes, opt.marker, opt.min_clear)
    if opt.views:
        scene, cam, points = studio(opt.samples)
        for tag, d in [
            ("hero", (1, -0.43, 0.29)),
            ("side", (1, 0, 0.015)),
            ("front", (0, 1, 0)),
            ("back", (0, -1, 0)),
        ]:
            snap(scene, cam, points, opt.out / f"{source.stem}_{tag}.png", d, 768, 512, 1.12)
    if opt.viewer:
        need(len(arms) <= 1 and len(bpy.data.materials) == 1, "展柜要求单材质、至多一套骨架")
        motion = tracks(arms[0] if arms else None, buffers, actions)
        payload = dict(
            parts={k: base64.b64encode(zlib.compress(v)).decode() for k, v in buffers.items()},
            normals={k: base64.b64encode(zlib.compress(v)).decode() for k, v in normals.items()},
            tracks=motion,
        )
        (opt.out / (source.stem + ".dat")).write_bytes(
            zlib.compress(json.dumps(payload, separators=(",", ":")).encode())
        )
    return rec


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("inputs", type=Path, nargs="+")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--max-triangles", type=int, default=15000)
    p.add_argument("--materials", type=int, default=4)
    p.add_argument("--embedded", type=int, default=4)
    p.add_argument("--pixels", type=int, default=1024)
    p.add_argument("--textures", type=Path)
    p.add_argument("--rigid", action="store_true")
    p.add_argument("--check-smooth", action="store_true", help="复核自定义法线和共享曲边的连续性")
    p.add_argument("--lens", action="store_true")
    p.add_argument("--marker", nargs=4, type=float, metavar=("X", "Z", "RX", "RZ"))
    p.add_argument("--min-clear", type=float, default=0)
    p.add_argument("--views", action="store_true")
    p.add_argument("--samples", type=int, default=3)
    p.add_argument("--viewer", action="store_true")
    p.add_argument("--strip-prefix", default="")
    p.add_argument("--require", nargs="+", default=[])
    opt = p.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    opt.out = opt.out.resolve()
    need(
        not any((p / "resourceList.data").exists() for p in [opt.out, *opt.out.parents]),
        "请在地图外输出",
    )
    opt.out.mkdir(exist_ok=True, parents=True)
    files = []
    for src in opt.inputs:
        if src.is_dir():
            files.extend(sorted(p for p in src.iterdir() if p.suffix.lower() == ".fbx"))
        else:
            files.append(src)
    need(files and len({p.stem.casefold() for p in files}) == len(files), "输入为空或有同名模型")
    errors = {}
    reports = []
    for src in files:
        try:
            with tempfile.TemporaryDirectory() as temp:
                model = Path(temp) / src.name
                shutil.copyfile(src, model)
                reports.append(inspect(model, opt))
                bpy.ops.wm.read_factory_settings(use_empty=True)
                print("PASS", src.name, flush=True)
        except Exception as err:
            errors[src.name] = str(err)
            print("FAIL", src.name, repr(err), flush=True)
    (opt.out / "fbx-report.json").write_text(
        json.dumps(
            dict(ok=not errors, models=reports, errors=errors, client_test="pending"),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf8",
    )
    need(not errors, errors)


if __name__ == "__main__":
    main()
