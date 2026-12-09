# -*- coding: utf-8 -*-
"""
Shared Blender helper & 512x512 optical coated-lens PBR generator for upgrading
all 8 TacticalArsenal_Pro scopes with Mini World 3.0's official 'lens' child node.

Verified engine contract (libSandboxGame.dll + libassetimporttools_ed.dll):
  - Scope attachment has root mesh object `Att_*_Scope_*` + child mesh object named strictly `lens`.
  - `lens` has 1 material slot (slot 0) showing coated AR glass in hipfire.
  - Entering ADS with `gunVersion=1, adsXFunction=True, scopeXPic=8_s_<id>` swaps `lens` slot 0
    to `Sight.templatemat` projecting the screen-centered `scopeXPic` reticle texture at `_SetScale = adsXScale`.
  - `lens` faces point strictly along +Y (shooter eye side) with single-sided geometry so ADS
    alpha blending never doubles regardless of shader cull state.
"""
from __future__ import annotations

import math
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LENS_TEX_DIR = PROJECT_ROOT / "05_icons_2d" / "lens_tex"

COAT_STYLES = {
    "teal_sapphire":  dict(center=(16, 68, 86),  mid=(38, 165, 205), rim=(18, 92, 138),  metal=0.84, rough=0.07),
    "amber_ruby":     dict(center=(78, 22, 26),  mid=(195, 62, 48),  rim=(148, 88, 32),  metal=0.85, rough=0.07),
    "emerald_mint":   dict(center=(14, 72, 48),  mid=(42, 192, 128), rim=(24, 125, 110), metal=0.84, rough=0.07),
    "gold_champagne": dict(center=(62, 52, 20),  mid=(198, 162, 68), rim=(84, 152, 185), metal=0.88, rough=0.06),
}


def ensure_lens_textures(tex_dir: Path | str = LENS_TEX_DIR) -> Path:
    tdir = Path(tex_dir)
    tdir.mkdir(parents=True, exist_ok=True)
    needed = [
        tdir / f"Lens_{style}_{ch}.png"
        for style in COAT_STYLES
        for ch in ("albedo", "metallic", "roughness")
    ]
    if all(p.exists() for p in needed):
        return tdir

    import numpy as np
    from PIL import Image

    sz = 512
    y, x = np.mgrid[0:sz, 0:sz].astype(np.float32)
    nx = (x + 0.5) / sz - 0.5
    ny = (y + 0.5) / sz - 0.5
    r = np.clip(np.sqrt(nx * nx + ny * ny) * 2.0, 0.0, 1.0)
    # Subtle off-axis AR coating glint highlight band
    glint = np.exp(-((nx * 0.72 + ny * 0.69 + 0.12) / 0.14) ** 2) * 0.45

    for style, cfg in COAT_STYLES.items():
        albedo_p = tdir / f"Lens_{style}_albedo.png"
        metal_p = tdir / f"Lens_{style}_metallic.png"
        rough_p = tdir / f"Lens_{style}_roughness.png"
        if albedo_p.exists() and metal_p.exists() and rough_p.exists():
            continue

        c0 = np.array(cfg["center"], dtype=np.float32)
        c1 = np.array(cfg["mid"], dtype=np.float32)
        c2 = np.array(cfg["rim"], dtype=np.float32)

        w1 = np.clip(1.0 - np.abs(r - 0.45) / 0.45, 0.0, 1.0)
        w2 = np.clip((r - 0.45) / 0.55, 0.0, 1.0)
        w0 = np.clip(1.0 - w1 - w2, 0.0, 1.0)

        rgb = (
            w0[:, :, None] * c0[None, None, :]
            + w1[:, :, None] * c1[None, None, :]
            + w2[:, :, None] * c2[None, None, :]
        )
        rgb = np.clip(rgb + glint[:, :, None] * np.array([75.0, 110.0, 130.0])[None, None, :], 0, 255)
        rgba = np.dstack([rgb.astype(np.uint8), np.full((sz, sz), 255, dtype=np.uint8)])
        Image.fromarray(rgba, "RGBA").save(albedo_p, "PNG")

        met_v = int(cfg["metal"] * 255)
        rgh_v = int(cfg["rough"] * 255)
        met = np.clip(np.full((sz, sz), met_v, dtype=np.float32) - glint * 18.0, 0, 255).astype(np.uint8)
        rgh = np.clip(np.full((sz, sz), rgh_v, dtype=np.float32) - glint * 10.0, 8, 255).astype(np.uint8)
        Image.fromarray(np.dstack([met, met, met, np.full((sz, sz), 255, dtype=np.uint8)]), "RGBA").save(metal_p, "PNG")
        Image.fromarray(np.dstack([rgh, rgh, rgh, np.full((sz, sz), 255, dtype=np.uint8)]), "RGBA").save(rough_p, "PNG")
    return tdir


def make_coated_lens_material(coat_style: str):
    """Create packed Blender PBR material for the 'lens' child object (zero emission, sleek AR coating)."""
    import bpy

    tdir = ensure_lens_textures()
    mname = f"Mat_OpticalLens_{coat_style}"
    if mname in bpy.data.materials:
        return bpy.data.materials[mname]

    mat = bpy.data.materials.new(name=mname)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    def _load(ch: str, cs: str):
        p = str(tdir / f"Lens_{coat_style}_{ch}.png")
        img = bpy.data.images.load(p, check_existing=True)
        img.colorspace_settings.name = cs
        img.pack()
        tex = nodes.new("ShaderNodeTexImage")
        tex.image = img
        return tex

    links.new(_load("albedo", "sRGB").outputs["Color"], bsdf.inputs["Base Color"])
    links.new(_load("metallic", "Non-Color").outputs["Color"], bsdf.inputs["Metallic"])
    links.new(_load("roughness", "Non-Color").outputs["Color"], bsdf.inputs["Roughness"])
    if "IOR Level" in bsdf.inputs:
        bsdf.inputs["IOR Level"].default_value = 0.85
    return mat


def attach_lens_child(scope_obj, boundary_pts_xyz: list[tuple[float, float, float]], coat_style: str = "teal_sapphire"):
    """
    Create child mesh object strictly named 'lens' parented under `scope_obj`.
    Single-sided eye-facing (+Y normal) fan polygon filling the inner optical aperture.
    """
    import bpy
    import bmesh
    from mathutils import Matrix

    # Guarantee exact name 'lens' without '.001' collision if another scope stayed in scene
    old_lens = bpy.data.objects.get("lens")
    if old_lens is not None:
        bpy.data.objects.remove(old_lens, do_unlink=True)

    cx = sum(p[0] for p in boundary_pts_xyz) / len(boundary_pts_xyz)
    cy = sum(p[1] for p in boundary_pts_xyz) / len(boundary_pts_xyz)
    cz = sum(p[2] for p in boundary_pts_xyz) / len(boundary_pts_xyz)
    max_r = max(1e-5, max(math.hypot(p[0] - cx, p[2] - cz) for p in boundary_pts_xyz))

    # Determine signed winding in XZ plane: for normal along +Y, (+Z x +X = +Y),
    # cross = sum( (x0*z1 - z0*x1) ) < 0 gives +Y outward normal (clockwise in X-right Z-up view)!
    pts = list(boundary_pts_xyz)
    area2_xz = 0.0
    n = len(pts)
    for i in range(n):
        x0, _, z0 = pts[i]
        x1, _, z1 = pts[(i + 1) % n]
        area2_xz += (x0 - cx) * (z1 - cz) - (z0 - cz) * (x1 - cx)
    if area2_xz > 0.0:
        pts.reverse()

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    v_center = bm.verts.new((cx, cy, cz))
    v_ring = [bm.verts.new(p) for p in pts]
    for i in range(n):
        va = v_ring[i]
        vb = v_ring[(i + 1) % n]
        f = bm.faces.new((v_center, va, vb))
        f.smooth = False
        for loop in f.loops:
            vx, _, vz = loop.vert.co
            u = 0.5 + 0.46 * (vx - cx) / max_r
            v = 0.5 + 0.46 * (vz - cz) / max_r
            loop[uv_layer].uv = (u, v)

    bm.normal_update()
    for f in bm.faces:
        assert f.normal.y > 0.85, f"Unexpected lens normal {f.normal} (must face +Y eye side!)"

    mesh = bpy.data.meshes.new("lens_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    lens_mat = make_coated_lens_material(coat_style)
    mesh.materials.append(lens_mat)

    lens_obj = bpy.data.objects.new("lens", mesh)
    bpy.context.collection.objects.link(lens_obj)
    lens_obj.parent = scope_obj
    lens_obj.matrix_parent_inverse = Matrix.Identity(4)
    assert lens_obj.name == "lens", f"Object name collided: {lens_obj.name}"
    return lens_obj


if __name__ == "__main__":
    p = ensure_lens_textures()
    print(f"Generated 4x3 lens textures in {p}")
