"""Native block profiles used for the offline architectural previews."""

from __future__ import annotations

from collections import Counter
from math import pi

import numpy as np


def rectangle(x0=0., x1=1., y0=0., y1=1.):
    return np.array(((x0,y0),(x1,y0),(x1,y1),(x0,y1)), dtype="f4")


FULL = (rectangle(), (0.,1.), "z")
SLAB_HEIGHTS = ((0.,.5),(.5,1.),(0.,1.),(0.,.25),(.75,1.),(0.,.75),(.25,1.))
SOLID_TYPES = {"basic", "grass", "soil", "log", "glass", "liquid", "stillfluidwater", "water"}


def properties(state):
    return {key: value or 0 for key, _, value in state[1]}


def native_profile(state, catalogue):
    """Return convex prisms and whether their shape is only a cell proxy."""
    bid = state[0]
    if not bid:
        return (), False
    args = properties(state)
    kind = catalogue.get(bid, {}).get("type")
    if 0x14393352 in args:
        lo,hi = SLAB_HEIGHTS[args[0x14393352]]
        return ((rectangle(y0=lo, y1=hi), (0.,1.), "z"),), False
    if 0x37AFD538 in args or 0x84C70222 in args:
        if 0x37AFD538 in args:
            direction, part = args[0x37AFD538], (1+args.get(0x762B87DE,0))*.25
        else:
            direction, part = args[0x84C70222], 1. if args.get(0x9F622029) else .5
        a,b,c,d = ((1-part,1,0,1),(0,part,0,1),(0,1,1-part,1),(0,1,0,part))[direction]
        return ((rectangle(a,b),(c,d),"z"),), False
    if 0x62572DBA in args:
        direction, up = args[0x62572DBA], bool(args.get(0x8520F805))
        base_y, step_y = ((.5,1.),(0.,.5)) if up else ((0.,.5),(.5,1.))
        lo,hi = (0.,.5) if direction%2 else (.5,1.)
        step = rectangle(lo, hi, *step_y)
        # The engine may join steps into inside or outside corners at runtime.
        return ((rectangle(y0=base_y[0], y1=base_y[1]), (0.,1.), "z"),
                (step, (0.,1.), "z" if direction<2 else "x")), True
    if kind == "arcplate" and 0x493964F2 in args:
        code = args[0x493964F2]
        posture, direction = divmod(code, 4)
        if posture < 2:
            angles = np.linspace(pi/2, pi, 17)
            shape = np.array([(1.,0.), *zip(1+np.cos(angles), np.sin(angles))], dtype="f4")
            if direction%2:
                shape[:,0] = 1-shape[:,0]
            if posture:
                shape[:,1] = 1-shape[:,1]
            return ((shape, (0.,1.), "z" if direction<2 else "x"),), False
    if kind == "trianglewholeslab" and 0xB73D43A1 in args:
        posture, direction = args[0xB73D43A1], args.get(0xAEEC6989,0)
        if posture < 2:
            shape = np.array(((0.,0.),(1.,0.),(1.,1.)), dtype="f4")
            if direction%2:
                shape[:,0] = 1-shape[:,0]
            if posture:
                shape[:,1] = 1-shape[:,1]
            return ((shape, (0.,1.), "z" if direction<2 else "x"),), False
    entry = catalogue.get(bid, {})
    proxy = not (entry.get("fullCube") or kind in SOLID_TYPES)
    return (FULL,), proxy


def prism_ends(prism):
    polygon, depths, axis = prism
    ends = [np.column_stack((polygon, np.full(len(polygon), depth, dtype="f4"))) for depth in depths]
    return [v[:,[2,1,0]] for v in ends] if axis=="x" else ends


def prism_faces(prism):
    lo,hi = prism_ends(prism)
    for i in range(len(lo)):
        j = (i+1) % len(lo)
        yield np.array((lo[i],lo[j],hi[j],hi[i]))
    yield lo
    yield hi


def slice_prism(prism, axis, level):
    """Intersect the prism's edges with a plane in the local unit cell."""
    points = set()
    for face in prism_faces(prism):
        for a,b in zip(face, np.roll(face, -1, axis=0)):
            da,db = a[axis]-level,b[axis]-level
            if abs(da) < 1.e-6:
                points.add(tuple(np.round(a,6)))
            if da*db < 0:
                point = a + (b-a)*(-da)/(db-da)
                points.add(tuple(np.round(point,6)))
    if len(points) < 3:
        return None
    axes = {0:(2,1), 1:(0,2), 2:(0,1)}[axis]
    projected = np.array([tuple(p[i] for i in axes) for p in points])
    rel = projected - projected.mean(axis=0)
    return projected[np.argsort(np.arctan2(rel[:,1], rel[:,0]))]


def state_mesh(volume, renderer, catalogue):
    from .terrain_renderer import FACES, SOFT_BLOCKS, quad_vertices

    states = volume.palette
    block_ids = np.array([state[0] for state in states], dtype=np.int64)
    shapes, proxies = zip(*(native_profile(state, catalogue) for state in states))
    partial = np.array([bool(parts) and parts[0] is not FULL for parts in shapes], dtype=bool)
    soft = np.array([bid in SOFT_BLOCKS or catalogue.get(bid,{}).get("type") in {"glass","glasspane","stillfluidwater"}
                     for bid in block_ids], dtype=bool)
    ysize,zsize,xsize = volume.blocks.shape
    grid = np.pad(volume.blocks,1)
    placed = volume.blocks
    full = (block_ids[placed] != 0) & ~partial[placed]
    origin = np.asarray(volume.origin)
    opaque, transparent = [], []
    for normal, corners in FACES:
        x,y,z = normal
        face = grid[1+y:1+y+ysize,1+z:1+z+zsize,1+x:1+x+xsize]
        visible = full & ((block_ids[face]==0) | partial[face] | (soft[face] & (block_ids[placed]!=block_ids[face])))
        v,w,u = np.nonzero(visible)
        locations = np.column_stack((u,v,w)) + origin
        displayed = placed[v,w,u]
        for index in np.unique(displayed):
            bid = int(block_ids[index])
            material = (renderer.index[bid,y==1], (catalogue.get(bid,{}).get("light") or 0)/15,
                        .62 if soft[index] else 1.)
            faces = quad_vertices(locations[displayed==index], np.asarray(corners,"f4"), normal, material)
            (transparent if soft[index] else opaque).append(faces)
    for index in np.flatnonzero(partial):
        y,z,x = np.nonzero(placed==index)
        if not len(y):
            continue
        locations = np.column_stack((x,y,z)) + origin
        for prism in shapes[index]:
            center = np.concatenate(prism_ends(prism)).mean(axis=0)
            bid = int(block_ids[index])
            for face in prism_faces(prism):
                normal = np.cross(face[1]-face[0], face[2]-face[0])
                length = np.linalg.norm(normal)
                if length < 1.e-6:
                    continue
                normal /= length
                if normal @ (face.mean(axis=0)-center) < 0:
                    normal = -normal
                material = (renderer.index[bid,normal[1]>.8], 0., 1.)
                if len(face) == 4:
                    opaque.append(quad_vertices(locations, face, normal, material))
                else:
                    for i in range(1,len(face)-1):
                        opaque.append(quad_vertices(locations, face[[0,i,i+1,i+1]], normal, material))
    empty = np.empty((0,6,11), dtype="f4")
    unique, counts = np.unique(placed, return_counts=True)
    proxy_ids = Counter()
    for index,count in zip(unique,counts):
        if proxies[index]:
            proxy_ids[int(block_ids[index])] += int(count)
    return (np.concatenate(opaque) if opaque else empty, np.concatenate(transparent) if transparent else empty), proxy_ids
