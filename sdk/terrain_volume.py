"""Read authored volumes and crop native blocks in world coordinates."""

from __future__ import annotations

import json
from dataclasses import dataclass
from math import prod
from pathlib import Path

import numpy as np

from .terrain_region import AIR, address, require


@dataclass(frozen=True)
class Volume:
    blocks: np.ndarray  # Y, Z, X
    palette: tuple
    origin: tuple[int, int, int]  # X, Y, Z


def load_catalog(path):
    if path is None:
        return {}
    entries = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    return {int(entry["id"]): entry for entry in entries}


def load_volume(path, origin):
    """Read the same blocks/palette NPZ used by the architecture generators."""
    with np.load(path, allow_pickle=False) as archive:
        blocks = archive["blocks"]
        raw_palette = json.loads(str(archive["palette"].item()))
        palette = tuple((bid, tuple(map(tuple, props))) for bid, props in raw_palette)
        embedded = tuple(map(int, archive["origin"])) if "origin" in archive else None
    require(blocks.ndim == 3 and all(blocks.shape) and np.issubdtype(blocks.dtype, np.integer),
            "NPZ blocks must be a nonempty integer array in (Y, Z, X) order")
    require(palette and blocks.min() >= 0 and blocks.max() < len(palette), "NPZ palette index is out of range")
    origin = tuple(origin) if origin is not None else embedded
    require(origin is not None and len(origin) == 3, "Supply --origin X Y Z for an NPZ without origin")
    require(embedded is None or origin == embedded, "The supplied origin disagrees with the NPZ")
    return Volume(blocks, palette, origin)


def bounds_axes(bounds):
    """Convert X0 Y0 Z0 X1 Y1 Z1 inclusive bounds to Y, Z, X pairs."""
    x0, y0, z0, x1, y1, z1 = bounds
    require(x0 <= x1 and y0 <= y1 and z0 <= z1, "Bounds must be ordered and inclusive")
    require(0 <= y0 <= y1 <= 255, "The supported native Y range is 0..255")
    return (y0, y1), (z0, z1), (x0, x1)


def crop_volume(volume, bounds):
    indices = bounds_axes(bounds)
    x, y, z = volume.origin
    slices = []
    for (first, last), start, length in zip(indices, (y, z, x), volume.blocks.shape):
        require(start <= first <= last < start + length, "Requested crop falls outside the authored volume")
        slices.append(slice(first-start, last-start+1))
    return Volume(volume.blocks[tuple(slices)], volume.palette, tuple(bounds[:3]))


def crop_native(store, bounds):
    (y0, y1), (z0, z1), (x0, x1) = bounds_axes(bounds)
    shape = y1-y0+1, z1-z0+1, x1-x0+1
    require(prod(shape) <= 48_000_000, "Crop is too large. Select a smaller area.")
    volume = np.zeros(shape, dtype=np.uint32)
    indices = {AIR: 0}
    missing = []
    for cz in range(z0//16, z1//16+1):
        zs, ze = max(z0, cz*16), min(z1+1, cz*16+16)
        for cx in range(x0//16, x1//16+1):
            xs, xe = max(x0, cx*16), min(x1+1, cx*16+16)
            region, slot, _, _ = address(cx*16, 0, cz*16)
            chunk = store.chunk(region, slot)
            if chunk is None:
                missing.append((cx, cz))
                continue
            for sy in range(y0//16, y1//16+1):
                layer = chunk.get(sy)
                if layer is None:
                    continue
                ys, ye = max(y0, sy*16), min(y1+1, sy*16+16)
                coded = np.fromiter((indices.setdefault(state, len(indices)) for state in layer),
                                    dtype=np.uint32, count=4096).reshape(16, 16, 16)
                volume[ys-y0:ye-y0, zs-z0:ze-z0, xs-x0:xe-x0] = coded[
                    ys-sy*16:ye-sy*16, zs-cz*16:ze-cz*16, xs-cx*16:xe-cx*16]
    return Volume(volume, tuple(indices), (x0, y0, z0)), missing


def shared_palette(old, new, *, track_ownership=False):
    """Align palettes by state rather than by the generators' numeric palette slots."""
    states = {}
    grids = []
    for volume in (old, new):
        codes = []
        for i, state in enumerate(volume.palette):
            key = None if track_ownership and i == 0 else state
            codes.append(states.setdefault(key, len(states)))
        grids.append(np.asarray(codes, dtype=np.min_scalar_type(max(codes)))[volume.blocks])
    return grids[0], grids[1], tuple(states)
