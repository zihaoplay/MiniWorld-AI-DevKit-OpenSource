"""Prepare the three-way block merge and the isolated terrain copy used in map QA."""

from __future__ import annotations

import json
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import zstandard as zstd

from .arch_codec import state_basic, state_grass
from .terrain_lighting import compute_lighting, serialize_lights
from .terrain_region import (
    AIR, AIR_LAYER, MASKS, RegionStore, address, chunk_origin, compress_chunk, compression,
    decompress_chunk, detect_layout, pack_region, parse_region, read_states, region_name,
    require, with_architecture,
)
from .terrain_transaction import PLAN_NAME, digest, optional_bytes, region_path, target_map, write_stage
from .terrain_volume import shared_palette


FAMILIES = {
    0x14393352: {"slab"},
    0x37AFD538: {"varyverticalslab"},
    0x84C70222: {"verticalslab"},
    0x62572DBA: {"stair"},
    0xB73D43A1: {"trianglewholeslab", "horizontaltriangleslab", "horizontaltrianglehalfslab",
                 "verticaltriangleslab", "verticaltrianglehalfslab"},
    0x493964F2: {"arcplate", "horizontalarcplate", "horizontalarchalfplate", "verticalarcplate", "verticalarchalfplate"},
}


def validate_material(state, catalogue):
    bid, props = state
    if bid:
        require(bid in catalogue, f"Block {bid} is absent from the native catalogue")
        kind = catalogue[bid].get("type")
        for key, _, _ in props:
            family = FAMILIES.get(key)
            require(family is None or kind in family, f"Block {bid} ({kind}) cannot use 0x{key:08x}")


def flat_section():
    """Known flatgrass preset used by the test worlds, with the grass surface at Y=6."""
    rows = [state_basic(1), *[state_basic(104)]*3, *[state_basic(101)]*2, state_grass(), *[AIR]*9]
    return [state for state in rows for _ in range(256)]


def layout_for_new_region(store):
    layouts = {store.layout(key)[0] for key in store.paths} - {None}
    require(len(layouts) == 1, "Cannot infer a layout for an empty or new region. Use a map with one observed layout.")
    return next(iter(layouts))


def _merge_chunk(current, edits, foundation):
    layers = {}
    count = 0
    for sy, index, old, new in edits:
        actual = current.get(sy, AIR_LAYER)[index]
        if old is None or new is None:
            if foundation is None and new is None:
                raise ValueError("Restoring unowned terrain requires the original foundation snapshot or --flat")
            original = AIR if foundation is None else foundation.get(sy, AIR_LAYER)[index]
            old = original if old is None else old
            new = original if new is None else new
        if actual == new:
            continue
        if actual != old:
            raise ValueError(f"state differs at subchunk Y={sy}, offset={index}: live={actual}, expected={old}, planned={new}")
        if sy not in layers:
            layers[sy] = list(current.get(sy, AIR_LAYER))
        layers[sy][index] = new
        count += 1
    merged = current.copy()
    for sy, layer in layers.items():
        if any(state[0] for state in layer):
            merged[sy] = layer
        else:
            merged.pop(sy, None)
    return merged, count


def prepare_build(map_dir, before, after, stage_dir, catalogue, *, foundation=None, flat=False):
    target = target_map(map_dir)
    require(before.origin == after.origin and before.blocks.shape == after.blocks.shape,
            "Old and new design volumes must use the same bounds")
    require(before.palette[:2] == after.palette[:2] == (AIR, AIR),
            "Authoring palettes must reserve index 0 for unowned cells and index 1 for explicit air")
    ox, oy, oz = before.origin
    require(0 <= oy and oy + len(before.blocks) <= 256, "The supported native Y range is 0..255")
    require(catalogue, "Preparing building edits requires a native block catalogue for lighting and materials")
    old, new, states = shared_palette(before, after, track_ownership=True)
    edits = defaultdict(list)
    for y, z, x in np.argwhere(old != new):
        key, slot, sy, index = address(ox+int(x), oy+int(y), oz+int(z))
        edits[key, slot].append((sy, index, states[old[y,z,x]], states[new[y,z,x]]))
    del old, new
    for state in {state for patch in edits.values() for _, _, _, state in patch if state is not None}:
        validate_material(state, catalogue)

    store = RegionStore(target)
    ground_store = RegionStore(foundation) if foundation is not None else None
    standard = {0: flat_section()} if flat else None
    originals, layouts, snapshots, planned, sources = {}, {}, {}, {}, {}
    edited_cells = 0
    for (key, slot), patch in edits.items():
        if key not in snapshots:
            native = optional_bytes(region_path(store.directory, region_name(key)))
            mode, slots = detect_layout(native) if native is not None else (None, {})
            originals[key], layouts[key], snapshots[key] = native, mode, slots
        record = snapshots[key].get(slot)
        raw = decompress_chunk(record[0]) if record else None
        current = read_states(raw) if raw is not None else standard
        require(current is not None, f"Ungenerated chunk at {key}/{slot}. Use --flat only for the known flatgrass preset.")
        base = ground_store.chunk(key, slot) if ground_store is not None else None
        try:
            merged, count = _merge_chunk(current, patch, base if base is not None else standard)
        except ValueError as error:
            raise ValueError(f"Three-way merge conflict at chunk origin {chunk_origin(key, slot)}: {error}") from error
        if count:
            sources[key, slot] = raw
            planned[key, slot] = merged
            edited_cells += count
    if not planned:
        return write_stage(stage_dir, target, {}, kind="build", details={"edited_blocks": 0})

    # The light propagation reaches at most seven cells. Use one generated chunk of surrounding terrain.
    points = [chunk_origin(*pair) for pair in planned]
    light_input = {}
    for z in range(min(p[1] for p in points)-16, max(p[1] for p in points)+32, 16):
        for x in range(min(p[0] for p in points)-16, max(p[0] for p in points)+32, 16):
            region, slot, _, _ = address(x, 0, z)
            pair = region, slot
            if pair in planned:
                light_input[pair] = planned[pair] or {0: AIR_LAYER}
                continue
            if region in snapshots:
                record = snapshots[region].get(slot)
                chunk = read_states(decompress_chunk(record[0])) if record else standard
            else:
                chunk = store.chunk(region, slot)
                if chunk is None:
                    chunk = standard
            if chunk is not None:
                light_input[pair] = chunk or {0: AIR_LAYER}
    lights = compute_lighting(light_input, catalogue, flat_missing=flat)
    compressor = zstd.ZstdCompressor(level=6)
    changed_slots = defaultdict(set)
    timestamp = int(time.time())
    for (key, slot), raw in sources.items():
        merged = planned[key, slot]
        encoded = with_architecture(raw, merged, serialize_lights(lights, key, slot, max(merged, default=0)))
        require(read_states(encoded) == merged, f"Block-state readback differs in {key}/{slot}")
        snapshots[key][slot] = (compress_chunk(encoded, compressor), timestamp)
        changed_slots[key].add(slot)
    entries = {}
    for key, slots in changed_slots.items():
        mode = layouts[key] or layout_for_new_region(store)
        output = pack_region(snapshots[key], MASKS[mode])
        require(parse_region(output, MASKS[mode]) == snapshots[key], f"Region readback differs: {key}")
        entries[region_name(key)] = (originals[key], output, slots)
    return write_stage(stage_dir, target, entries, kind="build", details={"edited_blocks": edited_cells})


def _expected_source_hashes(source_dir):
    source_dir = Path(source_dir).resolve()
    current = source_dir / PLAN_NAME
    historic = source_dir / "verification.json"
    if current.is_file():
        manifest = json.loads(current.read_bytes())
        return manifest.get("target"), {name: entry["after"] for name, entry in manifest["regions"].items()}
    if historic.is_file():
        manifest = json.loads(historic.read_bytes())
        return manifest.get("map"), manifest.get("prepared", {})
    return None, {}


def prepare_fixture(source_dir, fixture_dir, stage_dir):
    fixture = target_map(fixture_dir)
    source = RegionStore(source_dir)
    target = RegionStore(fixture)
    original_map, hashes = _expected_source_hashes(source_dir)
    require(source.directory.resolve() != target.directory.resolve()
            and original_map not in {str(fixture), fixture.name[1:]}, "Choose an isolated map distinct from the source")
    require(source.paths, "Source contains no native regions")
    compressor = zstd.ZstdCompressor(level=3)
    entries = {}
    available = {path.name for path in source.paths.values()}
    require(set(hashes) <= available, "A region named in the source manifest is missing")
    for key, path in source.paths.items():
        raw = path.read_bytes()
        if path.name in hashes:
            require(digest(raw) == hashes[path.name], f"Source stage changed: {path.name}")
        _, slots = detect_layout(raw)
        if not slots:
            continue
        before = optional_bytes(region_path(target.directory, region_name(key)))
        mode = detect_layout(before)[0] if before is not None else None
        mode = mode or layout_for_new_region(target)
        normalized = {}
        for slot, (payload, timestamp) in slots.items():
            decoded = decompress_chunk(payload)
            normalized[slot] = (compress_chunk(decoded, compressor) if compression(payload) == "lzma" else payload, timestamp)
        data = pack_region(normalized, MASKS[mode])
        require(parse_region(data, MASKS[mode]) == normalized, f"Fixture region readback differs: {key}")
        if data != before:
            entries[region_name(key)] = (before, data, normalized.keys())
    return write_stage(stage_dir, fixture, entries, kind="fixture", details={"source": str(source.directory.resolve())})
