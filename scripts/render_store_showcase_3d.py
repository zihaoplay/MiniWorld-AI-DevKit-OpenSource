# -*- coding: utf-8 -*-
"""
High-precision Blender 5.2 EEVEE Studio 3D Renderer for Store Cover & Showcase Gallery
(常规枪械 · 第一期 / TacticalArsenal_Pro).

Imports the actual production Binary FBX assets (body + 4 modular attachments
including the new 'lens' child object on all 8 scopes + 7 caliber ammo FBXs)
and outputs crisp RGBA transparent studio PNGs for downstream PIL layout composition.
"""
from __future__ import annotations

import json
import math
import os
import sys
import bpy
from mathutils import Euler, Matrix, Vector

PROJECT_ROOT = os.environ.get("MINIWORLD_PROJECT_DIR", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MANIFEST_PATH = os.path.join(PROJECT_ROOT, "ASSET_MANIFEST.json")
OUT_DIR = os.path.join(PROJECT_ROOT, "05_icons_2d", "store_renders_3d")


def find_action(short_name: str):
    sl = short_name.lower()
    for a in bpy.data.actions:
        al = a.name.lower()
        if al == sl or al.endswith("|" + sl) or al.endswith("_" + sl):
            return a
    return None


def get_bbox(objs):
    mins = Vector((1e9, 1e9, 1e9))
    maxs = Vector((-1e9, -1e9, -1e9))
    has_pt = False
    for obj in objs:
        if obj.type != "MESH" or not obj.data or len(obj.data.vertices) == 0:
            continue
        has_pt = True
        for c in obj.bound_box:
            wc = obj.matrix_world @ Vector(c)
            mins.x = min(mins.x, wc.x)
            mins.y = min(mins.y, wc.y)
            mins.z = min(mins.z, wc.z)
            maxs.x = max(maxs.x, wc.x)
            maxs.y = max(maxs.y, wc.y)
            maxs.z = max(maxs.z, wc.z)
    if not has_pt:
        return Vector((0, 0, 0)), Vector((0.2, 0.2, 0.2))
    return (mins + maxs) * 0.5, maxs - mins


def clear_and_setup_studio(exposure: float = 0.22):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"

    if hasattr(scene, "eevee"):
        for attr, val in [
            ("taa_render_samples", 64),
            ("use_raytracing", True),
            ("use_shadows", True),
        ]:
            if hasattr(scene.eevee, attr):
                try:
                    setattr(scene.eevee, attr, val)
                except Exception:
                    pass

    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = exposure

    world = bpy.data.worlds.new("ArmoryStudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.16, 0.20, 0.27, 1.0)
        bg.inputs["Strength"].default_value = 1.25

    # Studio 4-point lighting designed to give dark matte steel & cerakote crisp bevel highlights
    lights = [
        ("Key_Warm",   ( 1.85, -1.65,  1.60), (0.0, -0.15, 0.05), (1.00, 0.98, 0.94), 240.0, 2.0),
        ("Fill_Cool",  (-1.90, -0.75,  0.95), (0.0, -0.15, 0.05), (0.82, 0.92, 1.00), 150.0, 2.6),
        ("Rim_Cyan",   (-0.35,  1.95,  1.25), (0.0, -0.15, 0.05), (0.62, 0.86, 1.00), 260.0, 1.8),
        ("Rim_Top",    ( 0.45, -0.25,  2.10), (0.0, -0.15, 0.05), (0.96, 0.98, 1.00), 185.0, 2.4),
        ("Under_Bounce",(0.00, -0.20, -1.55), (0.0, -0.15, 0.05), (0.85, 0.89, 0.95),  75.0, 3.0),
    ]
    for nm, loc, tgt, col, energy, sz in lights:
        ld = bpy.data.lights.new(nm, type="AREA")
        ld.color = col
        ld.energy = energy
        ld.size = sz
        lo = bpy.data.objects.new(nm, ld)
        lo.location = loc
        lo.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        bpy.context.collection.objects.link(lo)

    cam_d = bpy.data.cameras.new("StudioCam")
    cam_d.lens = 52.0
    cam_d.clip_start = 0.003
    cam_d.clip_end = 50.0
    cam_o = bpy.data.objects.new("StudioCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    return scene, cam_o


def aim_cam(cam_o, pos: Vector, target: Vector, lens: float = 52.0, roll_deg: float = 0.0):
    cam_o.data.lens = lens
    cam_o.location = pos
    rot_m = (target - pos).to_track_quat("-Z", "Y").to_matrix().to_4x4()
    if abs(roll_deg) > 1e-4:
        rot_m = rot_m @ Matrix.Rotation(math.radians(roll_deg), 4, "Z")
    cam_o.rotation_euler = rot_m.to_euler()


def import_assembled_gun(gun_def: dict, detach_offsets: dict | None = None):
    """Import Gun Body FBX + mounted attachments, returning (arm_o, all_meshes, root_group_map)."""
    assets_dir = os.path.join(PROJECT_ROOT, gun_def["dir"], "assets")
    before_body = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=os.path.join(assets_dir, gun_def["fbx_body"]))
    body_objs = [o for o in bpy.data.objects if o not in before_body]
    arms = [o for o in body_objs if o.type == "ARMATURE"]
    arm_o = arms[0]
    all_meshes = [o for o in body_objs if o.type == "MESH"]

    idle_act = find_action("idle")
    if arm_o.animation_data and idle_act:
        arm_o.animation_data.action = idle_act
    bpy.context.scene.frame_set(1)
    bpy.context.view_layer.update()

    att_map = {}
    slots = [
        ("d_sight2", gun_def.get("fbx_scope")),
        ("d_muzzle", gun_def.get("fbx_muzzle")),
        ("d_mag1",   gun_def.get("fbx_mag")),
        ("d_stock",  gun_def.get("fbx_stock")),
    ]
    for bone_name, fbx_name in slots:
        if not fbx_name or bone_name not in arm_o.data.bones:
            continue
        before = set(bpy.data.objects)
        bpy.ops.import_scene.fbx(filepath=os.path.join(assets_dir, fbx_name))
        added = [o for o in bpy.data.objects if o not in before]
        bone_len = arm_o.data.bones[bone_name].length
        top_meshes = [o for o in added if o.parent is None and o.type == "MESH"]
        off = Vector(detach_offsets.get(bone_name, (0.0, 0.0, 0.0))) if detach_offsets else Vector((0.0, 0.0, 0.0))

        for ao in top_meshes:
            ao.parent = arm_o
            ao.parent_type = "BONE"
            ao.parent_bone = bone_name
            ao.matrix_parent_inverse = Matrix.Translation(Vector((0.0, -bone_len, 0.0)))
            ao.location = Vector((0.0, 0.0, 0.0))
            ao.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
            ao.scale = Vector((1.0, 1.0, 1.0))

        # Apply world-axis exploded offset cleanly if requested
        if off.length > 0.0:
            bpy.context.view_layer.update()
            for ao in top_meshes:
                # Transform world offset into armature-bone parented space cleanly by unparenting & keeping world transform
                mw = ao.matrix_world.copy()
                ao.parent = None
                ao.matrix_world = Matrix.Translation(off) @ mw

        slot_meshes = [o for o in added if o.type == "MESH"]
        all_meshes.extend(slot_meshes)
        att_map[bone_name] = slot_meshes

    # Ensure single-sided lens doesn't vanish from oblique side renders if backface cull was enabled
    for m in bpy.data.materials:
        if "Lens" in m.name or "lens" in m.name:
            m.use_backface_culling = False

    bpy.context.view_layer.update()
    return arm_o, all_meshes, att_map


def frame_distance_for_span(sz: Vector, dir_vec: Vector, lens: float, sensor_width: float = 36.0, margin: float = 1.24):
    """Compute tight camera distance so projected 3D bbox fits resolution aspect ratio cleanly."""
    d = dir_vec.normalized()
    up = Vector((0, 0, 1))
    right = d.cross(up)
    if right.length < 1e-4:
        right = Vector((1, 0, 0))
    else:
        right.normalize()
    cam_up = right.cross(d).normalized()
    # Project box half-extents onto camera right and cam_up axes
    half_x = 0.5 * (abs(right.x) * sz.x + abs(right.y) * sz.y + abs(right.z) * sz.z)
    half_y = 0.5 * (abs(cam_up.x) * sz.x + abs(cam_up.y) * sz.y + abs(cam_up.z) * sz.z)
    res_x = bpy.context.scene.render.resolution_x
    res_y = bpy.context.scene.render.resolution_y
    fov_h_half = (sensor_width * 0.5) / lens
    fov_v_half = fov_h_half * (res_y / res_x)
    dist_w = (half_x * margin) / fov_h_half
    dist_h = (half_y * margin) / fov_v_half
    half_depth = 0.5 * (abs(d.x) * sz.x + abs(d.y) * sz.y + abs(d.z) * sz.z)
    return max(dist_w, dist_h) + half_depth * 0.65


def render_8_guns(manifest: dict):
    print("\n[1/5] Rendering 8 full assembled guns (Catalog 3/4 + Hero 3/4)...")
    for idx, g in enumerate(manifest["guns"], 1):
        key = g["key"]
        scene, cam_o = clear_and_setup_studio(exposure=0.25)
        _, all_meshes, _ = import_assembled_gun(g)
        ctr, sz = get_bbox(all_meshes)

        # Catalog clean slightly angled right-side profile (muzzle points slightly right-up)
        # Muzzle is along -Y; right side is +X. Camera at (+X, -0.30*Y, +0.16*Z) puts muzzle facing RIGHT!
        scene.render.resolution_x = 1280
        scene.render.resolution_y = 560
        dir_cat = Vector((1.0, -0.32, 0.14)).normalized()
        dist = frame_distance_for_span(sz, dir_cat, lens=55.0, margin=1.18)
        aim_cam(cam_o, ctr + dir_cat * dist, ctr, lens=55.0, roll_deg=-2.5)
        p_cat = os.path.join(OUT_DIR, f"gun_{idx:02d}_{key}_cat.png")
        scene.render.filepath = p_cat
        bpy.ops.render.render(write_still=True)

        # Dramatic Hero Front-Right 3/4 angle (strong perspective & coated glass catch)
        scene.render.resolution_x = 1280
        scene.render.resolution_y = 680
        dir_hero = Vector((0.76, -0.68, 0.24)).normalized()
        dist_h = frame_distance_for_span(sz, dir_hero, lens=44.0, margin=1.16)
        aim_cam(cam_o, ctr + dir_hero * dist_h, ctr, lens=44.0, roll_deg=-6.0)
        p_hero = os.path.join(OUT_DIR, f"gun_{idx:02d}_{key}_hero.png")
        scene.render.filepath = p_hero
        bpy.ops.render.render(write_still=True)
        print(f"  [{idx}/8] Rendered {key}")


def render_8_scopes(manifest: dict):
    print("\n[2/5] Rendering 8 bespoke coated 'lens' scopes (Rear-Right Ocular 3/4 macro)...")
    for idx, g in enumerate(manifest["guns"], 1):
        key = g["key"]
        scene, cam_o = clear_and_setup_studio(exposure=0.35)
        assets_dir = os.path.join(PROJECT_ROOT, g["dir"], "assets")
        bpy.ops.import_scene.fbx(filepath=os.path.join(assets_dir, g["fbx_scope"]))
        meshes = [o for o in bpy.data.objects if o.type == "MESH"]
        for m in bpy.data.materials:
            if "Lens" in m.name or "lens" in m.name:
                m.use_backface_culling = False
        # Put an angled soft overhead/rear-right area fill specifically to light +Y ocular AR lens coating
        ld = bpy.data.lights.new("OcularCatch", type="AREA")
        ld.color = (0.92, 0.97, 1.00)
        ld.energy = 85.0
        ld.size = 0.65
        lo = bpy.data.objects.new("OcularCatch", ld)
        lo.location = (0.35, 0.72, 0.42)
        lo.rotation_euler = (Vector((0, 0, 0.04)) - lo.location).to_track_quat("-Z", "Y").to_euler()
        bpy.context.collection.objects.link(lo)

        ctr, sz = get_bbox(meshes)
        scene.render.resolution_x = 640
        scene.render.resolution_y = 480
        # Camera at Rear-Right (+X, +Y ocular side, +Z) so coated lens +Y face glints prominently!
        dir_vec = Vector((0.68, 0.85, 0.34)).normalized()
        dist = frame_distance_for_span(sz, dir_vec, lens=65.0, margin=1.22)
        aim_cam(cam_o, ctr + dir_vec * dist, ctr, lens=65.0)
        out_p = os.path.join(OUT_DIR, f"scope_{idx:02d}_{key}.png")
        scene.render.filepath = out_p
        bpy.ops.render.render(write_still=True)
        print(f"  [{idx}/8] Rendered scope {g['fbx_scope']}")


def render_exploded_and_details(manifest: dict):
    print("\n[3/5] Rendering Exploded Modular HK416 + ADS Eye-Line + Stance Renders...")
    hk = manifest["guns"][0]     # HK416
    awm = manifest["guns"][4]    # AWM
    deagle = manifest["guns"][7] # Deagle

    # A. Exploded HK416-D showing 4 modular sockets cleanly separated
    scene, cam_o = clear_and_setup_studio(exposure=0.28)
    _, all_m, _ = import_assembled_gun(
        hk,
        detach_offsets={
            "d_sight2": (0.0, 0.00,  0.125),
            "d_muzzle": (0.0, -0.145, 0.00),
            "d_mag1":   (0.0, 0.015, -0.155),
            "d_stock":  (0.0, 0.145,  0.00),
        },
    )
    ctr, sz = get_bbox(all_m)
    scene.render.resolution_x = 1400
    scene.render.resolution_y = 840
    dir_exp = Vector((0.88, -0.44, 0.22)).normalized()
    dist = frame_distance_for_span(sz, dir_exp, lens=48.0, margin=1.20)
    aim_cam(cam_o, ctr + dir_exp * dist, ctr, lens=48.0, roll_deg=-3.0)
    scene.render.filepath = os.path.join(OUT_DIR, "detail_exploded_hk416.png")
    bpy.ops.render.render(write_still=True)

    # B. First-person ADS Eye-Line looking down HK416 EO558 (framed so rail + handguard surround optic)
    scene, cam_o = clear_and_setup_studio(exposure=0.30)
    arm_o, all_m, _ = import_assembled_gun(hk)
    sight_head = arm_o.matrix_world @ arm_o.data.bones["d_sight2"].head_local
    optic_world = sight_head + Vector((0.0, 0.005, 0.0475))
    scene.render.resolution_x = 960
    scene.render.resolution_y = 540
    aim_cam(cam_o, optic_world + Vector((0.0, 0.275, 0.001)), optic_world + Vector((0.0, -0.50, 0.0)), lens=52.0)
    scene.render.filepath = os.path.join(OUT_DIR, "detail_ads_hk416.png")
    bpy.ops.render.render(write_still=True)

    # B2. First-person Shoulder Carry Angle (two-handed rifle stance comparison)
    aim_cam(cam_o, Vector((0.18, 0.36, 0.22)), Vector((-0.02, -0.22, 0.07)), lens=42.0)
    scene.render.filepath = os.path.join(OUT_DIR, "detail_fpv_hk416.png")
    bpy.ops.render.render(write_still=True)

    # C. First-person ADS Eye-Line looking down MK14-EBR ACOG 4x
    mk14 = manifest["guns"][5]
    scene, cam_o = clear_and_setup_studio(exposure=0.30)
    arm_o, all_m, _ = import_assembled_gun(mk14)
    sight_head = arm_o.matrix_world @ arm_o.data.bones["d_sight2"].head_local
    optic_world = sight_head + Vector((0.0, 0.005, 0.0475))
    scene.render.resolution_x = 960
    scene.render.resolution_y = 540
    aim_cam(cam_o, optic_world + Vector((0.0, 0.23, 0.002)), optic_world + Vector((0.0, -0.50, 0.0)), lens=60.0)
    scene.render.filepath = os.path.join(OUT_DIR, "detail_ads_mk14.png")
    bpy.ops.render.render(write_still=True)

    # D. Compact Deagle Gold hero render for single-hand vs two-hand comparison card
    scene, cam_o = clear_and_setup_studio(exposure=0.32)
    _, deag_m, _ = import_assembled_gun(deagle)
    ctr_d, sz_d = get_bbox(deag_m)
    scene.render.resolution_x = 900
    scene.render.resolution_y = 620
    dir_d = Vector((0.68, 0.66, 0.26)).normalized() # rear-right first-person tactical angle!
    dist_d = frame_distance_for_span(sz_d, dir_d, lens=46.0, margin=1.22)
    aim_cam(cam_o, ctr_d + dir_d * dist_d, ctr_d, lens=46.0)
    scene.render.filepath = os.path.join(OUT_DIR, "detail_fpv_deagle.png")
    bpy.ops.render.render(write_still=True)


def render_7_ammos(manifest: dict):
    print("\n[4/5] Rendering 7 caliber ammo boxes & cartridges...")
    for idx, a in enumerate(manifest["ammos"], 1):
        key = a["key"]
        scene, cam_o = clear_and_setup_studio(exposure=0.32)
        fbx_p = os.path.join(PROJECT_ROOT, a["dir"], "assets", a["fbx"])
        bpy.ops.import_scene.fbx(filepath=fbx_p)
        meshes = [o for o in bpy.data.objects if o.type == "MESH"]
        ctr, sz = get_bbox(meshes)
        scene.render.resolution_x = 760
        scene.render.resolution_y = 600
        dir_a = Vector((0.78, -0.82, 0.56)).normalized()
        dist = frame_distance_for_span(sz, dir_a, lens=50.0, margin=1.24)
        aim_cam(cam_o, ctr + dir_a * dist, ctr, lens=50.0)
        out_p = os.path.join(OUT_DIR, f"ammo_{idx:02d}_{key}.png")
        scene.render.filepath = out_p
        bpy.ops.render.render(write_still=True)
        print(f"  [{idx}/7] Rendered ammo {key}")


def render_cover_hero_armory(manifest: dict):
    print("\n[5/5] Rendering multi-gun 3D Armory Hero Cluster for Cover...")
    scene, cam_o = clear_and_setup_studio(exposure=0.28)
    # Place 5 iconic multi-class guns at clean, non-intersecting 3D staggered rack transforms!
    # In our Blender coords: gun length runs roughly along Y (-Y muzzle, +Y stock).
    # Rotate each gun around world Z (+90deg so -Y muzzle points toward +X!).
    # Wait: after +90deg Z rotation: local -Y -> world +X (muzzle faces RIGHT!), local +X -> world +Y (right gun side faces +Y -> camera at -Y sees LEFT? Let's check!).
    # Better: Euler((0, 0, math.radians(-90))) maps local -Y -> world -X (muzzle LEFT), local +X -> world -Y (right side faces camera!).
    # Wait we want muzzle pointing RIGHT-UP cleanly so Left half is free for typography!
    # Euler((0, 0, math.radians(90))) maps local (0,-1,0) -> (1, 0, 0) (+X RIGHT!), local (1,0,0) -> (0, 1, 0) (+Y BACK).
    # Then camera sits on -Y looking toward +Y, which sees gun LEFT side (-X local -> -Y world)!
    # OR rotate each gun by +90 + tilt pitch/roll slightly toward camera! Even cleaner: use a parent Empty per gun!
    placements = [
        # Non-overlapping dynamic hero cascade framed for right ~60% of 2:1 Store Cover
        (4, "AWM",    Vector(( 0.24,  0.38,  0.41)), (-6.0,  -12.0,  78.0), 1.00),
        (0, "HK416",  Vector(( 0.14,  0.06,  0.14)), (-8.0,  -10.0,  72.0), 1.05),
        (1, "AKM",    Vector((-0.06,  0.22, -0.11)), (-7.0,  -10.0,  82.0), 0.96),
        (2, "VECTOR", Vector(( 0.50, -0.04, -0.14)), (-10.0, -14.0,  66.0), 1.02),
        (7, "DEAGLE", Vector((-0.06, -0.26, -0.37)), (-11.0, -18.0,  60.0), 1.24),
    ]
    all_scene_meshes = []
    for gidx, tag, loc, rdeg, sc in placements:
        g = manifest["guns"][gidx]
        arm_o, meshes, _ = import_assembled_gun(g)
        root_emp = bpy.data.objects.new(f"HeroMount_{tag}", None)
        bpy.context.collection.objects.link(root_emp)
        root_emp.location = loc
        # Note: Base orientation +90deg Z maps -Y muzzle -> +X (screen right)
        root_emp.rotation_euler = Euler(
            (math.radians(rdeg[0]), math.radians(rdeg[1]), math.radians(rdeg[2])),
            "XYZ",
        )
        root_emp.scale = Vector((sc, sc, sc))
        arm_o.parent = root_emp
        all_scene_meshes.extend(meshes)

    # Also place 2 glossy ammo boxes (.338 Magnum & .50AE) in foreground right-bottom corner
    for aidx, aname, aloc, arot, asc in [
        (3, "A338",  Vector((0.54, -0.28, -0.45)), (6.0, -8.0, -35.0), 0.72),
        (6, "A50AE", Vector((0.36, -0.34, -0.48)), (8.0, -6.0, -20.0), 0.78),
    ]:
        a = manifest["ammos"][aidx]
        before = set(bpy.data.objects)
        bpy.ops.import_scene.fbx(filepath=os.path.join(PROJECT_ROOT, a["dir"], "assets", a["fbx"]))
        for o in bpy.data.objects:
            if o not in before and o.parent is None and o.type == "MESH":
                o.location = aloc
                o.rotation_euler = Euler([math.radians(v) for v in arot], "XYZ")
                o.scale = Vector((asc, asc, asc))
                all_scene_meshes.append(o)

    # Add an extra icy-cyan rim kicker behind the armory cluster
    kicker = bpy.data.lights.new("HeroRim", type="AREA")
    kicker.color = (0.35, 0.78, 1.00)
    kicker.energy = 320.0
    kicker.size = 2.4
    ko = bpy.data.objects.new("HeroRim", kicker)
    ko.location = (0.25, 1.85, 0.65)
    ko.rotation_euler = (Vector((0.20, 0.0, 0.0)) - ko.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(ko)

    bpy.context.view_layer.update()
    ctr, sz = get_bbox(all_scene_meshes)
    scene.render.resolution_x = 1440
    scene.render.resolution_y = 960
    # Frame slightly generous so zero muzzles/stocks clip off the canvas edges!
    aim_cam(cam_o, Vector((ctr.x - 0.10, -2.55, ctr.z + 0.12)), Vector((ctr.x, 0.05, ctr.z)), lens=46.0)
    scene.render.filepath = os.path.join(OUT_DIR, "hero_cover_cluster.png")
    bpy.ops.render.render(write_still=True)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    if "--polish" in sys.argv:
        render_exploded_and_details(manifest)
        render_cover_hero_armory(manifest)
    else:
        render_8_guns(manifest)
        render_8_scopes(manifest)
        render_exploded_and_details(manifest)
        render_7_ammos(manifest)
        render_cover_hero_armory(manifest)
    print(f"\n[DONE] All 3D store studio renders saved to {OUT_DIR}")


if __name__ == "__main__":
    main()
