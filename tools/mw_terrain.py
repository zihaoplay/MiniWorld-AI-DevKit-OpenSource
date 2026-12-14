"""Inspect, compare, stage and install Mini World native m0 terrain."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import struct
import sys

import numpy as np
import zstandard as zstd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mw_cli import find_launcher_dir, resolve_map_dir
from sdk.terrain_build import prepare_build, prepare_fixture
from sdk.terrain_region import (
    AIR_LAYER, REGION_NAME, RegionStore, chunk_origin, compression, decompress_chunk,
    detect_layout, read_states,
)
from sdk.terrain_transaction import install, read_stage, recover
from sdk.terrain_volume import crop_native, load_catalog, load_volume, shared_palette


def source_path(value):
    directory = Path(value)
    return directory if directory.is_dir() else resolve_map_dir(value)


def log_path(value):
    if value is not None:
        return Path(value)
    launcher = find_launcher_dir()
    if launcher is None:
        raise FileNotFoundError("Cannot find GameApp.log. Supply --log or MINIWORLD_LAUNCHER_DIR.")
    return launcher / "GameApp.log"


def inspect(store, bounds=None, catalogue=None):
    if bounds is None:
        regions = []
        for key, path in store.paths.items():
            layout, slots = store.layout(key)
            counts = Counter(compression(payload) for payload, _ in slots.values())
            regions.append({"region": path.name, "layout": layout, "chunks": len(slots), "compression": counts})
        return {"directory": str(store.directory.resolve()), "regions": regions,
                "chunks": sum(region["chunks"] for region in regions)}
    volume, missing = crop_native(store, bounds)
    counts = np.bincount(volume.blocks.ravel(), minlength=len(volume.palette))
    rows = []
    for i, (bid, props) in enumerate(volume.palette):
        if counts[i]:
            rows.append({"id": bid, "name": (catalogue or {}).get(bid, {}).get("name"),
                         "properties": props, "cells": int(counts[i])})
    return {"bounds": bounds, "missing_chunks_xz": missing,
            "states": sorted(rows, key=lambda row: (-row["cells"], row["id"]))}


def compare(reference, actual, bounds):
    expected, missing_reference = crop_native(reference, bounds)
    observed, missing_actual = crop_native(actual, bounds)
    first, second, palette = shared_palette(expected, observed)
    changed = first != second
    examples = []
    flat = changed.ravel()
    for offset in range(0, len(flat), 65536):
        indices = np.flatnonzero(flat[offset:offset+65536])[:20-len(examples)] + offset
        for y,z,x in zip(*np.unravel_index(indices, changed.shape)):
            pos = [int(x)+bounds[0], int(y)+bounds[1], int(z)+bounds[2]]
            examples.append({"xyz": pos, "expected": palette[first[y,z,x]], "actual": palette[second[y,z,x]]})
        if len(examples)==20:
            break
    return {"bounds": bounds, "cells_in_box": first.size, "different_cells": int(changed.sum()),
            "missing_reference_chunks_xz": missing_reference, "missing_actual_chunks_xz": missing_actual,
            "examples": examples}


def verify(store, directory):
    plan, payloads = read_stage(directory)
    count = checked = mismatches = 0
    examples = []
    for name, record in plan["regions"].items():
        region = tuple(map(int, REGION_NAME.fullmatch(name).groups()))
        _, expected_slots = detect_layout(payloads[name])
        for slot in record["slots"]:
            count += 1
            observed = store.chunk(region, slot)
            x, z = chunk_origin(region, slot)
            if observed is None:
                mismatches += 1
                if len(examples) < 20:
                    examples.append({"chunk_origin_xz": [x,z], "missing": True})
                continue
            expected = read_states(decompress_chunk(expected_slots[slot][0]))
            for sy in expected.keys() | observed.keys():
                first = expected.get(sy, AIR_LAYER)
                second = observed.get(sy, AIR_LAYER)
                checked += 4096
                if first == second:
                    continue
                for i, (a,b) in enumerate(zip(first, second)):
                    if a != b:
                        mismatches += 1
                        if len(examples) < 20:
                            examples.append({"xyz": [x+i%16, 16*sy+i//256, z+i//16%16], "expected": a, "actual": b})
    return {"chunks": count, "checked_cells": checked, "mismatches": mismatches, "examples": examples}


def stage_summary(plan):
    return {"target": plan["target"], "kind": plan["kind"], "edited_blocks": plan.get("edited_blocks"),
            "regions": {name: len(row["slots"]) for name, row in plan["regions"].items()}}


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    sub = root.add_subparsers(dest="action", required=True)
    view = sub.add_parser("inspect", help="List native regions or sample a block-state box")
    view.add_argument("--map", required=True)
    view.add_argument("--bounds", type=int, nargs=6, metavar=("X0", "Y0", "Z0", "X1", "Y1", "Z1"))
    view.add_argument("--catalog", type=Path)

    diff = sub.add_parser("compare", help="Compare block states in the same world-space box")
    diff.add_argument("--reference", required=True)
    diff.add_argument("--map", required=True)
    diff.add_argument("--bounds", type=int, nargs=6, required=True, metavar=("X0", "Y0", "Z0", "X1", "Y1", "Z1"))

    build = sub.add_parser("stage-build", help="Merge two authored NPZ volumes against the current save")
    build.add_argument("--map", required=True)
    build.add_argument("--before", required=True, type=Path)
    build.add_argument("--after", required=True, type=Path)
    build.add_argument("--origin", type=int, nargs=3, metavar=("X", "Y", "Z"))
    build.add_argument("--foundation", help="Original terrain snapshot for cells returning to pre-build state")
    build.add_argument("--flat", action="store_true", help="Use the known flatgrass preset for missing terrain")
    build.add_argument("--catalog", type=Path, required=True)
    build.add_argument("--stage", type=Path, required=True)

    test = sub.add_parser("stage-fixture", help="Prepare native regions for a distinct local test map")
    test.add_argument("--source", required=True)
    test.add_argument("--fixture", required=True)
    test.add_argument("--stage", type=Path, required=True)

    check = sub.add_parser("verify", help="Read back the staged chunk scope by block state")
    check.add_argument("--map", required=True)
    check.add_argument("--stage", type=Path, required=True)

    commit = sub.add_parser("install", help="Install a hashed stage after checking the game is closed")
    commit.add_argument("--map", required=True)
    commit.add_argument("--stage", type=Path, required=True)
    commit.add_argument("--log", type=Path)
    commit.add_argument("--backup-dir", type=Path)

    undo = sub.add_parser("recover", help="Recover an interrupted transaction from its external journal")
    undo.add_argument("--map", required=True)
    undo.add_argument("--log", type=Path)
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        outcome = 0
        if args.action == "inspect":
            result = inspect(RegionStore(source_path(args.map)), args.bounds, load_catalog(args.catalog))
            outcome = int(bool(result.get("missing_chunks_xz")))
        elif args.action == "compare":
            result = compare(RegionStore(source_path(args.reference)), RegionStore(source_path(args.map)), args.bounds)
            outcome = int(bool(result["different_cells"] or result["missing_reference_chunks_xz"] or result["missing_actual_chunks_xz"]))
        elif args.action == "stage-build":
            old, new = (load_volume(path, args.origin) for path in (args.before, args.after))
            foundation = source_path(args.foundation) if args.foundation else None
            result = stage_summary(prepare_build(source_path(args.map), old, new, args.stage,
                                                  load_catalog(args.catalog), foundation=foundation, flat=args.flat))
        elif args.action == "stage-fixture":
            result = stage_summary(prepare_fixture(source_path(args.source), source_path(args.fixture), args.stage))
        elif args.action == "verify":
            result = verify(RegionStore(source_path(args.map)), args.stage)
            outcome = int(bool(result["mismatches"]))
        elif args.action == "install":
            result = install(source_path(args.map), args.stage, log_path(args.log), args.backup_dir)
        else:
            result = {"recovered_backup": recover(source_path(args.map), log_path(args.log))}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return outcome
    except (OSError, ValueError, RuntimeError, KeyError, IndexError, struct.error, zstd.ZstdError) as error:
        print(f"[ERR] {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
