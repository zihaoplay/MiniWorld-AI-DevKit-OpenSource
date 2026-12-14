"""Local profile coordinates (along, up, relief) for sculpted game cosmetics."""

from collections import defaultdict
from math import atan2, cos, hypot, pi, sin, tau

from mathutils import Vector


def xyz(p):
    a, b, c = p
    return (c * 0.001, -a * 0.001, b * 0.001)


def xy(a, b, w, axis):
    if axis == "s":
        return a, b, w
    if axis == "f":
        return w, b, a
    return a, w, b


def reg(x, y, r, n=12, ang=0, sy=1):
    return [(x + r * cos(ang + tau * i / n), y + sy * r * sin(ang + tau * i / n)) for i in range(n)]


def star(x, y, r, n=5, k=0.49, rot=pi / 2):
    return [
        (
            x + (r if i % 2 == 0 else k * r) * cos(rot + pi * i / n),
            y + (r if i % 2 == 0 else k * r) * sin(rot + pi * i / n),
        )
        for i in range(n * 2)
    ]


def curve(p, n=10):
    if len(p) == 2:
        return p

    def q(A, t):
        return (
            tuple(A[0])
            if len(A) == 1
            else q([[(1 - t) * a + t * b for a, b in zip(u, v)] for u, v in zip(A, A[1:])], t)
        )

    return [q(p, j / n) for j in range(n + 1)]


def pill(x, y, l, h, cut):
    a, b = x - l / 2, y - h / 2
    c, d = x + l / 2, y + h / 2
    k = min(h * 0.45, l * 0.45, cut)
    return [
        (a + k, b),
        (c - k, b),
        (c, b + k),
        (c, d - k),
        (c - k, d),
        (a + k, d),
        (a, d - k),
        (a, b + k),
    ]


def inner(P, r):
    orient = 1 if sum(x * y1 - x1 * y for (x, y), (x1, y1) in zip(P, P[1:] + P[:1])) > 0 else -1
    V = []
    for i, (x, y) in enumerate(P):
        x0, y0 = P[i - 1]
        x1, y1 = P[(i + 1) % len(P)]
        a = atan2(y - y0, x - x0)
        b = atan2(y1 - y, x1 - x)
        f = (
            orient
            * min(r, 0.38 * hypot(y - y0, x - x0), 0.38 * hypot(y1 - y, x1 - x))
            / max(0.38, 1 + cos(b - a))
        )
        V.append((x - (sin(a) + sin(b)) * f, y + (cos(a) + cos(b)) * f))
    return V


class Shape:
    def __init__(self):
        self.V = []
        self.F = []
        self.mat = []
        self.weights = defaultdict(list)
        self.tags = defaultdict(int)
        self.group = "body"
        self.tag = "shell"
        self.pivot = {}
        self.parts = []

    def section(self, name, bone="body", pivot=None):
        self.group = bone
        self.tag = name
        if pivot:
            self.pivot[bone] = xyz(pivot)

    def row(self, L):
        a = len(self.V)
        self.V.extend(xyz(p) for p in L)
        idx = list(range(a, len(self.V)))
        self.weights[self.group].extend(idx)
        return idx

    def face(self, I, m):
        self.F.append(tuple(I))
        self.mat.append(m)
        self.tags[self.tag] += len(I) - 2

    def join(self, L, R, m):
        for a in range(len(L)):
            b = (a + 1) % len(L)
            self.face((L[a], L[b], R[b], R[a]), m if type(m) == int else m[a % len(m)])

    def panel(self, P, w, d, m, b=1.6, rim=None, axis="s"):
        # Side-facing milled profile with local mitered bevel and border inlay
        if P[0] == P[-1]:
            P = P[:-1]
        b = min(d * 0.44, b)
        lo = w - d / 2
        hi = w + d / 2
        Q = inner(P, b) if b else P

        def pts(p, z):
            return self.row([xy(x, y, z, axis) for x, y in p])

        A = pts(Q, lo)
        B = pts(Q, hi)
        self.face(A[::-1], m)
        self.face(B, m)
        if b:
            L = pts(P, lo + b)
            R = pts(P, hi - b)
            self.join(A, L, rim if rim != None else m)
            self.join(R, B, rim if rim != None else m)
            self.join(L, R, m)
        else:
            self.join(A, B, m)

    def box(self, x, y, l, h, w, d, m, c=3, b=1.5, rim=None, axis="s"):
        self.panel(pill(x, y, l, h, c), w, d, m, b, rim, axis)

    def pair(self, P, w, d, m, b=1.4, rim=None):
        for h in [-1, 1]:
            self.panel(P, w * h, d, m, b, rim)

    def duo(self, x, y, l, h, w, d, m, c=3, b=1.4, rim=None, axis="s"):
        for sign in [-1, 1]:
            self.box(x, y, l, h, w * sign, d, m, c, b, rim, axis)

    def turn(self, x, y, profile, materials, axis="s", N=16, ang=0, sy=1, closed=False):
        V = [self.row([xy(a, b, w, axis) for a, b in reg(x, y, r, N, ang, sy)]) for w, r in profile]
        if not closed:
            self.face(V[0][::-1], materials[0])
            self.face(V[-1], materials[-1])
        for k in range(len(V) - int(not closed)):
            self.join(V[k], V[(k + 1) % len(V)], materials[k % len(materials)])

    def disc(self, x, y, w, r, d, m, axis="s", N=12, b=0, rim=None, sy=1, ang=0):
        b = min(b, r * 0.36, d * 0.4)
        p = [(w - d / 2, r), (w + d / 2, r)]
        mats = [m]
        if b:
            p = [(w - d / 2, r - b), (w - d / 2 + b, r), (w + d / 2 - b, r), (w + d / 2, r - b)]
            mats = [m if rim is None else rim, m, m if rim is None else rim]
        self.turn(x, y, p, mats, axis, N, ang, sy)

    def ring(self, x, y, w, r, o, d, m, axis="s", N=16, sy=1, ang=0, b=0, edge=None):
        a = w - d / 2
        z = w + d / 2
        edge = m if edge == None else edge
        if b:
            b = min(b, d * 0.45, (r - o) * 0.45)
            p = [(a, o), (a, r - b), (a + b, r), (z - b, r), (z, r - b), (z, o)]
            colors = [m, edge, m, edge, m, m]
        else:
            p = [(a, o), (a, r), (z, r), (z, o)]
            colors = [m] * 4
        self.turn(x, y, p, colors, axis, N, ang, sy, True)

    def gem(self, x, y, w, rx, ry, rz, m, n=7, axis="s", hi=None):
        self.turn(
            x,
            y,
            [
                (w - rz, 0.26 * rx),
                (w - 0.32 * rz, 0.94 * rx),
                (w + 0.22 * rz, rx),
                (w + rz, 0.27 * rx),
            ],
            [m, m, hi if hi != None else m],
            axis,
            n,
            0.22,
            ry / rx,
        )

    def wire(self, P, r, m, n=6, closed=False):
        rings = []
        prev = None
        for k, p in enumerate(P):
            v = Vector(P[(k + 1) % len(P) if closed else min(k + 1, len(P) - 1)]) - Vector(
                P[k - 1 if closed else max(k - 1, 0)]
            )
            v.normalize()
            if prev is None:
                prev = Vector((0, 0, 1)) if abs(v.z) < 0.94 else Vector((1, 0, 0))
            a = (prev - prev.dot(v) * v).normalized()
            b = v.cross(a)
            prev = a
            R = r[k] if type(r) in (list, tuple) else r
            ring = self.row(
                [
                    tuple(Vector(p) + R * (a * cos(tau * j / n) + b * sin(tau * j / n)))
                    for j in range(n)
                ]
            )
            if rings:
                self.join(rings[-1], ring, m if isinstance(m, int) else m[(k - 1) % len(m)])
            rings.append(ring)
        if closed:
            self.join(rings[-1], rings[0], m)
        else:
            self.face(rings[0][::-1], m if isinstance(m, int) else m[0])
            self.face(rings[-1], m if isinstance(m, int) else m[-1])

    def line(self, P, z, r, m, n=5, steps=0):
        if steps:
            P = curve(P, steps)
        self.wire([(x, y, z) for x, y in P], r, m, n)

    def rails(self, P, z, r, m, n=5, steps=0):
        for h in (-1, 1):
            self.line(P, z * h, r, m, n, steps)

    def leaf(self, start, tip, width, bend, z, rise, m, mm=None, n=6):
        x, y = start
        u, v = tip
        l = hypot(u - x, v - y)
        a, b = -(v - y) / l, (u - x) / l
        # Three ridges, tapered ends. Faceted along the vein.
        R = []
        for j in range(n + 1):
            t = j / n
            f = sin(pi * t)
            w = (0.024 + 0.976 * (f**0.78)) * (1.2 - 0.45 * t) * width
            p = x + t * (u - x) + a * f * bend
            q = y + t * (v - y) + b * f * bend
            h = z + rise * (t + 0.23 * f)
            ridge = 0.32 * w + 1.2
            ring = self.row(
                [
                    (p + a * w, q + b * w, h),
                    (p, q, h + ridge),
                    (p - a * w, q - b * w, h),
                    (p, q, h - ridge),
                ]
            )
            if R:
                self.join(R[-1], ring, [m, mm if mm != None else m, mm if mm != None else m, m])
            R.append(ring)
        self.face(R[0][::-1], m)
        self.face(R[-1], m)

    def fins(self, start, tip, w, bend, z, rise, m, mm=None, n=6):
        for h in (-1, 1):
            self.leaf(start, tip, w, bend, h * z, h * rise, m, mm, n)

    def pin(self, x, y, w, r=4, m=8, N=8):
        for h in (-1, 1):
            self.disc(x, y, h * w, r, 2.8, m, N=N, ang=pi / N)
            self.disc(x, y, h * (w + 1.48), r * 0.46, 0.8, 9, N=6)

    def gear(self, x, y, w, r, m=4, k=12, inside=0.6):
        P = []
        Q = []
        for j in range(k):
            for a, d in [(0, 0.84), (0.2, 1), (0.61, 1), (0.76, 0.84)]:
                A = tau * (j + a) / k
                P.append((x + r * d * cos(A), y + r * d * sin(A)))
                Q.append((x + r * inside * cos(A), y + r * inside * sin(A)))
        rings = [
            self.row([(a, b, c) for a, b in p])
            for p, c in [(P, w - 2), (P, w + 2), (Q, w + 2), (Q, w - 2)]
        ]
        for A, B in zip(rings, rings[1:] + rings[:1]):
            self.join(A, B, m)


from pathlib import Path

import bmesh
import bpy


def material(k, folder):
    mat = bpy.data.materials.new(k + "_lacquer")
    mat.use_nodes = True
    nt = mat.node_tree
    bs = nt.nodes.get("Principled BSDF")
    for j, (m, which) in enumerate(
        zip(
            ["base", "metal", "rough", "glow"],
            ["Base Color", "Metallic", "Roughness", "Emission Color"],
        )
    ):
        a = nt.nodes.new("ShaderNodeTexImage")
        a.location = (-700, 450 - j * 310)
        a.image = bpy.data.images.load(str(Path(folder) / f"{k}_{m}.png"), check_existing=True)
        if j in [1, 2]:
            a.image.colorspace_settings.name = "Non-Color"
        nt.links.new(a.outputs["Color"], bs.inputs[which])
    bs.inputs["Emission Strength"].default_value = 1.15
    return mat


def geo(g, name, mat, arm=None, mask=None):
    from surface_finish import finish

    keep = [(f, m) for f, m in zip(g.F, g.mat) if mask is None or f[0] in mask]
    use = sorted(set(n for f, m in keep for n in f))
    ix = {c: i for i, c in enumerate(use)}
    me = bpy.data.meshes.new(name)
    me.from_pydata([g.V[n] for n in use], [], [tuple(ix[j] for j in f) for f, m in keep])
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    me.update()
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    uv = bm.loops.layers.uv.new("MW_Atlas")
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.normal_update()
    # Coordinates are continuous within each rounded component. Only printed labels map per face.
    spans = {}
    bounds = {}
    for v in bm.verts:
        key = getattr(g, "domains", {}).get(use[v.index], 0)
        u1 = 0.67 * v.co.x + 0.81 * v.co.y + 0.14 * v.co.z
        v1 = v.co.z + 0.38 * v.co.x - 0.26 * v.co.y
        spans[v.index] = (key, u1, v1)
        b = bounds.setdefault(key, [u1, u1, v1, v1])
        b[0] = min(b[0], u1)
        b[1] = max(b[1], u1)
        b[2] = min(b[2], v1)
        b[3] = max(b[3], v1)
    for face, (_, m) in zip(bm.faces, keep):
        n = face.normal
        if abs(n.x) >= max(abs(n.y), abs(n.z)):
            p = [(l.vert.co.y * (1 if n.x > 0 else -1), l.vert.co.z) for l in face.loops]
        elif abs(n.y) >= abs(n.z):
            p = [(-l.vert.co.x * (1 if n.y > 0 else -1), l.vert.co.z) for l in face.loops]
        else:
            p = [(l.vert.co.x, l.vert.co.y * (1 if n.z > 0 else -1)) for l in face.loops]
        u, v = zip(*p)
        x, y = min(u), min(v)
        w = max(u) - x
        h = max(v) - y
        if m in (11, 12, 13, 14) and (min(w, h) < 0.006 or len(p) < 5 and min(w, h) < 0.012):
            m = 2
        for l, (a, b) in zip(face.loops, p):
            if m in (11, 12, 13, 14) and len(p) >= 5:
                u0 = (a - x) / max(1e-7, w)
                v0 = (b - y) / max(1e-7, h)
            else:
                key, s, t = spans[l.vert.index]
                b0, b1, b2, b3 = bounds[key]
                u0 = (s - b0) / max(1e-7, b1 - b0)
                v0 = (t - b2) / max(1e-7, b3 - b2)
            l[uv].uv = ((m % 4 + 0.037 + 0.926 * u0) * 0.25, (3 - m // 4 + 0.037 + 0.926 * v0) * 0.25)
    origins = finish(
        bm, me, {n: getattr(g, "types", {}).get(v, "general") for n, v in enumerate(use)}
    )
    bm.free()
    if arm:
        ob.parent = arm
        members = {i: bone for bone, ids in g.weights.items() for i in ids}
        bybone = {}
        for n, src in enumerate(origins):
            bybone.setdefault(members[use[src]], []).append(n)
        for b, ids in bybone.items():
            ob.vertex_groups.new(name=b).add(ids, 1, "REPLACE")
        ob.modifiers.new("Windup", "ARMATURE").object = arm
    if not me.has_custom_normals:
        raise RuntimeError("custom normals missing")
    return ob


def export_fbx(path, objects, animated=False):
    dest = Path(path).resolve()
    if any((p / "resourceList.data").exists() for p in (dest, *dest.parents)):
        raise ValueError("请在地图外输出")
    dest.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for ob in objects:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.context.view_layer.update()
    bpy.ops.export_scene.fbx(
        filepath=str(dest),
        use_selection=True,
        global_scale=1.0,
        apply_unit_scale=True,
        apply_scale_options="FBX_SCALE_ALL",
        axis_forward="-Z",
        axis_up="Y",
        object_types={"ARMATURE", "MESH"},
        mesh_smooth_type="FACE",
        use_mesh_modifiers=True,
        use_triangles=True,
        add_leaf_bones=False,
        primary_bone_axis="Y",
        secondary_bone_axis="X",
        use_armature_deform_only=False,
        bake_anim=animated,
        bake_anim_use_all_bones=True,
        bake_anim_use_nla_strips=False,
        bake_anim_use_all_actions=True,
        bake_anim_force_startend_keying=True,
        bake_anim_step=1.0,
        bake_anim_simplify_factor=0.12,
        path_mode="COPY",
        embed_textures=True,
    )


def add_glyph(g, x, y, depth, tier=1, scale=1):
    """Small four-tier display motif on a front-facing panel. Draws into the current section."""
    if tier not in (1, 2, 3, 4) or scale <= 0:
        raise ValueError("tier / scale")
    for z, r, h, ink in [(0, 1.83, 0.48, 9), (-0.31, 1.38, 0.25, 10), (-0.495, 0.42, 0.19, 15)]:
        g.disc(x, y, depth + z * scale, r * scale, h * scale, ink, "f", 20)

    def stroke(a, b, u, v, width=0.69, col=5):
        dx = u - a
        dy = v - b
        length = hypot(dx, dy)
        dx /= length
        dy /= length
        for j, (r, slot) in enumerate([(width / 2 + 0.17, 9), (width / 2, col)]):
            inset = 0.18 if j == 0 else 0
            p = [
                (
                    x + scale * (cx + dx * head * inset - dy * side * r),
                    y + scale * (cy + dy * head * inset + dx * side * r),
                )
                for cx, cy, head, side in [(a, b, -1, 1), (a, b, -1, -1), (u, v, 1, -1), (u, v, 1, 1)]
            ]
            g.panel(
                p, depth - 0.205 * j * scale, (0.26 if j == 0 else 0.21) * scale, slot, 0, None, "f"
            )

    stroke(0, -4.25, 0, -7.95, 0.65)
    for h in (-1, 1):
        stroke(h * 5, 0, h * 10.1, 0)
        if tier >= 2:
            stroke(h * 10.5, 2.15, h * 14.2, 2.15, 0.65)
            stroke(h * 14.45, 2.25, h * 16.15, 4.62, 0.65)
        if tier >= 3:
            stroke(h * 4.8, -5.3, h * 7.74, -5.3, 0.64)
            stroke(h * 8, -5.26, h * 11.32, -3.3, 0.64)
            if tier == 3:
                stroke(h * 5.2, 3.05, h * 6.9, 3.05, 0.68, 15)
        if tier >= 4:
            stroke(h * 3.75, -9.5, h * 5.7, -9.5, 0.64, 15)
            stroke(h * 6.1, -9.4, h * 9.0, -7.97, 0.64, 15)
            stroke(h * 15.4, -0.1, h * 18.85, -0.1, 0.82, 4)
