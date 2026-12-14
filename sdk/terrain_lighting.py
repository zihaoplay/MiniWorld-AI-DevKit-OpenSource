"""Pack sky and coloured block lighting for MiniWorld 3.0 chunks."""

import numpy as np

from .arch_codec import FBB
from .terrain_region import chunk_origin, require

LIGHT_COLOURS = {
    35: (10, 14, 15),
    416: (4, 10, 15),
    550: (15, 12, 3),
    862: (15, 15, 12),
    863: (15, 8, 2),
    865: (4, 13, 15),
    872: (13, 4, 15),
    875: (5, 15, 8),
    876: (15, 4, 5),
    1110: (13, 15, 15),
}


def attenuate(a, transparent, strength, steps):
    """Manhattan propagation using the six neighbouring voxels."""
    for _ in range(steps):
        padded = np.pad(a, 1, constant_values=0)
        adjacent = np.maximum.reduce(
            [
                padded[:-2, 1:-1, 1:-1],
                padded[2:, 1:-1, 1:-1],
                padded[1:-1, :-2, 1:-1],
                padded[1:-1, 2:, 1:-1],
                padded[1:-1, 1:-1, :-2],
                padded[1:-1, 1:-1, 2:],
            ]
        )
        np.maximum(adjacent, 2, out=adjacent)
        adjacent -= 2
        adjacent *= transparent
        np.maximum(adjacent, strength, out=a)
    return a


def compute_lighting(chunks, catalogue, *, flat_missing=False):
    chunk_xz = {key: chunk_origin(*key) for key in chunks}
    x0 = min(p[0] for p in chunk_xz.values()) - 16
    z0 = min(p[1] for p in chunk_xz.values()) - 16
    x1 = max(p[0] for p in chunk_xz.values()) + 32
    z1 = max(p[1] for p in chunk_xz.values()) + 32
    ny = 16 * (1 + max(max(s) for s in chunks.values()))
    used = sorted(
        {0} | {st[0] for subs in chunks.values() for data in subs.values() for st in data}
    )
    palette = {bid: i for i, bid in enumerate(used)}
    require(ny * (z1 - z0) * (x1 - x0) <= 64_000_000,
            "Lighting extent is too large for one pass. Stage smaller adjoining construction areas.")
    grid = np.zeros((ny, z1 - z0, x1 - x0), dtype=np.uint16)
    if flat_missing:
        grid[:7] = palette.get(104, 0)
    for key, subs in chunks.items():
        x, z = chunk_xz[key]
        grid[:, z-z0:z-z0+16, x-x0:x-x0+16] = palette[0]
        for sy, states in subs.items():
            arr = np.fromiter(
                (palette[st[0]] for st in states), dtype=np.uint16, count=4096
            )
            grid[
                16 * sy : 16 * (sy + 1), z - z0 : z - z0 + 16, x - x0 : x - x0 + 16
            ] = arr.reshape(16, 16, 16)
    transparency = np.array(
        [
            bid == 0
            or catalogue.get(bid, {}).get("type")
            in {"glass", "glasspane", "fence", "ironfence", "stair", "slab"}
            for bid in used
        ]
    )
    mask = transparency[grid]
    direct = np.logical_and.accumulate(mask[::-1], axis=0)[::-1].astype(np.uint8) * 15
    result = [attenuate(direct.copy(), mask, direct, 7)]
    del direct
    for ch in range(3):
        table = []
        for bid in used:
            raw = LIGHT_COLOURS.get(bid)
            p = max(0, min(15, catalogue.get(bid, {}).get("light") or 0))
            table.append(round(raw[ch] * p / max(raw)) if raw else p)
        strength = np.array(table, dtype=np.uint8)[grid]
        result.append(attenuate(strength.copy(), mask, strength, 7))
    return result, x0, z0


def serialize_lights(field_data, region, slot, last_sy):
    arrays, x0, z0 = field_data
    x, z = chunk_origin(region, slot)
    fb = FBB()
    offsets = {}
    for ch, data in enumerate(arrays):
        slices = []
        for layer in range(18):
            if 1 <= layer <= last_sy + 1:
                values = data[
                    (layer - 1) * 16 : layer * 16,
                    z - z0 : z - z0 + 16,
                    x - x0 : x - x0 + 16,
                ].reshape(4096)
                if np.any(values):
                    packed = (values[::2] | (values[1::2] << 4)).tobytes()
                    table = fb.create_table(
                        2, {0: ("off", fb.create_byte_vector(packed)), 1: ("u8", 1)}
                    )
                else:
                    table = fb.create_table(2, {1: ("u8", 2)})
            elif ch == 0 and layer == last_sy + 2:
                table = fb.create_table(2, {1: ("u8", 3)})
            elif layer <= last_sy + 2:
                table = fb.create_table(2, {1: ("u8", 2)})
            else:
                table = fb.create_table(2, {})
            slices.append(table)
        offsets[ch] = ("off", fb.create_offset_vector(slices))
    return fb.finish(fb.create_table(4, offsets))
