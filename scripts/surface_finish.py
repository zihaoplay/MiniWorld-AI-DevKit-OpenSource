"""Blender: continuous rounded surfaces, separate hard borders and preserve corner normals across FBX.
Run before triangulation on the base mesh. This routine does not assign materials or move pivot points.
"""

from math import acos, ceil, cos, pi, radians, sin

import bmesh
from mathutils import Vector


def circle_segments(radius, chord_error, minimum=8, maximum=80, step=2):
    """Number of sides with a bounded sagitta. Radius and error use the same units."""
    if radius <= 0 or chord_error <= 0 or step <= 0 or maximum < minimum:
        raise ValueError("circle bounds")
    n = ceil(pi / acos(max(0, 1 - min(chord_error / radius, 1))))
    return min(maximum, max(minimum, step * ceil(n / step)))


def corner_profile(x, y, width, height, radius, slices=3, inset=0):
    """Rounded rectangle with matching loops on every inset for a clean bevel."""
    hx = width * 0.5
    hy = height * 0.5
    rr = min(radius, hx * 0.999, hy * 0.999)
    if rr <= 0 or inset < 0 or inset >= rr or slices < 1:
        raise ValueError("corner radius or inset")
    return [
        (
            x + sx * (hx - rr) + (rr - inset) * cos((q + i / slices) * pi * 0.5),
            y + sy * (hy - rr) + (rr - inset) * sin((q + i / slices) * pi * 0.5),
        )
        for q, (sx, sy) in enumerate([(1, 1), (-1, 1), (-1, -1), (1, -1)])
        for i in range(slices + 1)
    ]


def finish(bm, me, groups=None, crease=54, protect_caps=True):
    """Split only at hard turns. Weight corners before triangulation to avoid triangle fan bias.
    Return source vertex indices after splitting so rigid/nonrigid groups can follow the duplicates.
    groups, if supplied, maps input vertex indices to surface kinds: round, tube, plate, facet or general.
    """
    bm.verts.ensure_lookup_table()
    bm.verts.index_update()
    orig = bm.verts.layers.int.new("source_index")
    for v in bm.verts:
        v[orig] = v.index
    bm.normal_update()

    def mode(v):
        return groups.get(v[orig], "general") if groups else "general"

    limits = {"round": radians(86), "tube": radians(68), "plate": radians(53), "facet": radians(22)}
    hard = []
    for e in bm.edges:
        angle = limits.get(mode(e.verts[0]), radians(crease))
        if e.is_manifold and (not e.smooth or e.calc_face_angle(0) > angle):
            hard.append(e)
    if hard:
        bmesh.ops.split_edges(bm, edges=hard)
    bm.normal_update()
    bm.verts.index_update()
    normals = {}
    origins = {}
    for f in bm.faces:
        f.smooth = True
    for v in bm.verts:
        kind = mode(v)
        vec = Vector((0, 0, 0))
        largest = 0
        primary = None
        for loop in v.link_loops:
            f = loop.face
            area = f.calc_area()
            weight = loop.calc_angle()
            if kind == "plate":
                # Large, flat enamel panels should stay planar even along curved bevels.
                weight *= max(1e-20, area) ** 0.40
                if protect_caps and len(f.verts) > 4:
                    weight *= 14
            elif kind == "tube" and protect_caps and len(f.verts) > 5:
                weight *= 3.2
            vec += weight * f.normal
            if area > largest:
                largest = area
                primary = f.normal.copy()
        if vec.length < 1e-9:
            vec = primary if primary is not None else Vector((0, 0, 1))
        normals[v.index] = vec.normalized()[:]
        origins[v.index] = v[orig]
    bmesh.ops.triangulate(bm, faces=list(bm.faces), quad_method="BEAUTY", ngon_method="BEAUTY")
    bm.verts.index_update()
    # Triangulation has no vertex creation. Retain one normal per sharp-boundary island vertex.
    bm.verts.layers.int.remove(orig)
    bm.to_mesh(me)
    me.update()
    if len(normals) != len(me.vertices):
        raise RuntimeError("vertex map changed")
    me.normals_split_custom_set_from_vertices([normals[n] for n in range(len(normals))])
    me.update()
    return [origins[n] for n in range(len(origins))]


def shade_object(ob, groups=None, crease=54):
    """For simple source meshes. Preserves existing UVs, material slots and deform weights."""
    if ob.type != "MESH" or ob.data.shape_keys or ob.data.users > 1:
        raise ValueError("use a single-user mesh without shape keys")
    bm = bmesh.new()
    try:
        bm.from_mesh(ob.data)
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        return finish(bm, ob.data, groups, crease)
    finally:
        bm.free()


def normal_summary(obj):
    """Count continuity after actual reimport. No fixed ratio is right for all art styles."""
    mesh = obj.data
    ns = mesh.corner_normals
    sites = {}
    smooth = broken = creases = flat = 0
    worst = 1.0
    for poly in mesh.polygons:
        corners = list(poly.loop_indices)
        for i, j in zip(corners, corners[1:] + corners[:1]):
            a, b = mesh.loops[i].vertex_index, mesh.loops[j].vertex_index
            p, q = ns[i].vector.copy(), ns[j].vector.copy()
            if a > b:
                a, b, p, q = b, a, q, p
            key = (a, b)
            if key not in sites:
                sites[key] = (poly.normal.copy(), p, q)
                continue
            n, pa, pb = sites.pop(key)
            cosine = n.dot(poly.normal)
            if cosine > 0.99999:
                flat += 1
            elif cosine < 0.61566:
                creases += 1
            else:
                agree = min(pa.dot(p), pb.dot(q))
                worst = min(worst, agree)
                if agree > 0.999:
                    smooth += 1
                else:
                    broken += 1
    variable_faces = sum(
        1
        for poly in mesh.polygons
        if any(ns[li].vector.dot(ns[poly.loop_start].vector) < 0.99998 for li in poly.loop_indices)
    )
    return dict(
        varying_faces=variable_faces,
        mesh=obj.name,
        custom_normals=bool(mesh.has_custom_normals),
        smooth_polygons=sum(p.use_smooth for p in mesh.polygons),
        polygons=len(mesh.polygons),
        continuous_curved_edges=smooth,
        split_normals_on_shared_curves=broken,
        sharp_turns=creases,
        planar_edges=flat,
        min_dot=round(worst, 7),
    )
