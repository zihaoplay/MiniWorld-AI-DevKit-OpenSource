"""Native terrain sectors and stateful chunks used by the building tools."""

from __future__ import annotations

import lzma
import re
import struct
from functools import lru_cache
from pathlib import Path

import zstandard as zstd

from .arch_codec import MASK16, build_stateful_chunk_fb, read_stateful_chunk_fb


SECTOR = 4096
AIR = (0, ())
AIR_LAYER = (AIR,) * 4096
REGION_NAME = re.compile(r"x(-?\d+)z(-?\d+)\.r")
MASKS = {
    "v8": (0x894217, 0xB62593, 0xC35D37, 0x9A49E2, 0xEC9700, 0xB85F62,
           0xC98342, 0xBE02D3, 0xA70762, 0x83CD46, 0x93412E, 0x928B21,
           0x957E6B, 0xBAD146, 0x9AD8AD, 0xD33D2B),
    "legacy": tuple(MASK16),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def region_name(region):
    return f"x{region[0]}z{region[1]}.r"


def address(x, y, z):
    cx, cz = x // 16, z // 16
    return (cx // 32, cz // 32), (cz % 32) * 32 + cx % 32, y // 16, (y % 16) * 256 + (z % 16) * 16 + x % 16


def chunk_origin(region, slot):
    return (region[0] * 32 + slot % 32) * 16, (region[1] * 32 + slot // 32) * 16


def u32(buf, offset):
    return struct.unpack_from("<I", buf, offset)[0]


def parse_region(raw, mask):
    require(len(raw) >= 2 * SECTOR and len(raw) % SECTOR == 0, "Invalid region length")
    slots, used = {}, {0, 1}
    for slot in range(1024):
        header = u32(raw, slot * 4)
        if not header:
            continue
        size = header >> 24
        sector = (header & 0xFFFFFF) ^ mask[slot % 16]
        span = range(sector, sector + size)
        require(size and sector >= 2 and (sector + size) * SECTOR <= len(raw)
                and used.isdisjoint(span), f"Invalid sector allocation in slot {slot}")
        used.update(span)
        offset = sector * SECTOR
        length = u32(raw, offset)
        require(0 < length <= size * SECTOR - 8, f"Invalid payload length in slot {slot}")
        slots[slot] = (raw[offset:offset + length + 8], u32(raw, SECTOR + slot * 4))
    return slots


def pack_region(slots, mask):
    headers = bytearray(2 * SECTOR)
    sectors = [headers]
    location = 2
    for slot, (payload, timestamp) in sorted(slots.items()):
        size = (len(payload) + SECTOR - 1) // SECTOR
        require(0 <= slot < 1024 and 1 <= size <= 255 and location <= 0xFFFFFF,
                f"Slot {slot} exceeds region limits")
        struct.pack_into("<I", headers, slot * 4, (size << 24) | (location ^ mask[slot % 16]))
        struct.pack_into("<I", headers, SECTOR + slot * 4, timestamp)
        sectors.append(payload.ljust(size * SECTOR, b"\0"))
        location += size
    return b"".join(sectors)


def compression(payload):
    length, tag = struct.unpack_from("<II", payload)
    require(length == len(payload) - 8 and tag & 0xFFFFFF, "Invalid chunk wrapper")
    kind = tag >> 24
    if kind == 0x30 and payload[8:12] == b"\x28\xb5\x2f\xfd":
        return "zstd"
    if kind == 0x20 and len(payload) > 13 and payload[8] < 225:
        return "lzma"
    raise ValueError(f"Unsupported Mini World chunk compression tag 0x{kind:02x}")


def decompress_chunk(payload):
    kind = compression(payload)
    size = u32(payload, 4) & 0xFFFFFF
    if kind == "zstd":
        raw = zstd.ZstdDecompressor().decompress(payload[8:], max_output_size=size)
    else:
        prop = payload[8]
        filters = [{"id": lzma.FILTER_LZMA1, "dict_size": u32(payload, 9),
                    "lc": prop % 9, "lp": (prop // 9) % 5, "pb": prop // 45}]
        # Native legacy chunks carry their output length and omit the end marker.
        raw = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=filters).decompress(
            payload[13:], max_length=size)
    require(len(raw) == size, "Chunk size disagrees with its native wrapper")
    return raw


def compress_chunk(raw, compressor):
    require(0 < len(raw) < 1 << 24, "Chunk exceeds Mini World size limit")
    payload = compressor.compress(raw)
    return struct.pack("<II", len(payload), (0x30 << 24) | len(raw)) + payload


def detect_layout(raw):
    if len(raw) >= 2 * SECTOR and not any(raw[:SECTOR]):
        return None, parse_region(raw, MASKS["v8"])
    matches = []
    for name, mask in MASKS.items():
        try:
            slots = parse_region(raw, mask)
            for payload, _ in slots.values():
                compression(payload)
            matches.append((name, slots))
        except (ValueError, struct.error):
            continue
    require(len(matches) == 1, "Could not identify a unique native sector layout")
    return matches[0]


def field(buf, table, index):
    vtable = table - struct.unpack_from("<i", buf, table)[0]
    length = struct.unpack_from("<H", buf, vtable)[0]
    entry = 4 + 2 * index
    if entry >= length:
        return None
    offset = struct.unpack_from("<H", buf, vtable + entry)[0]
    return table + offset if offset else None


def ref(buf, pos):
    require(pos is not None, "Required chunk field is absent")
    return pos + u32(buf, pos)


def root_fields(raw):
    root = u32(raw, 0)
    return root, ref(raw, field(raw, root, 15))


def count_vector(raw, table, index):
    pos = field(raw, table, index)
    return u32(raw, ref(raw, pos)) if pos is not None else 0


def read_states(raw):
    root_fields(raw)
    return read_stateful_chunk_fb(raw)


def append_ref(dst, pointer, source, obj):
    require(pointer is not None, "Required offset is absent in source chunk")
    dst.extend(b"\0" * (-len(dst) % 8))
    start = len(dst)
    dst.extend(source)
    struct.pack_into("<I", dst, pointer, start + obj - pointer)


def with_architecture(raw, states, lights):
    """Replace terrain and lighting in a supported chunk, retaining unrelated tables."""
    generated = build_stateful_chunk_fb(states)
    root, modern = root_fields(generated)
    out = bytearray(raw if raw is not None else generated)
    if raw is not None:
        old_root, old_modern = root_fields(raw)
        require(not any(count_vector(raw, old_root, i) for i in (3, 4))
                and not count_vector(raw, old_modern, 5), "Edited chunk contains native entity data")
        start = len(out) + (-len(out) % 8)
        append_ref(out, field(raw, old_modern, 2), generated, ref(generated, field(generated, modern, 2)))
        legacy = field(raw, old_root, 1)
        if legacy is not None:
            old_sections = ref(raw, legacy)
            for i in range(count_vector(raw, old_root, 1)):
                section = ref(raw, old_sections + 4 + 4*i)
                require(all(field(raw, section, j) is None for j in range(1, 8))
                        and not count_vector(raw, section, 8), "Edited chunk has legacy section payloads")
            struct.pack_into("<I", out, legacy, start + ref(generated, field(generated, root, 1)) - legacy)
        light_ptr = field(raw, old_modern, 1)
    else:
        light_ptr = field(generated, modern, 1)
    append_ref(out, light_ptr, lights, u32(lights, 0))
    return bytes(out)


class RegionStore:
    """Read a map's m0 or a directory of native region files."""

    def __init__(self, directory):
        directory = Path(directory)
        self.directory = directory / "m0" if (directory / "m0").is_dir() else directory
        require(self.directory.is_dir(), f"No terrain directory: {self.directory}")
        self.paths = {}
        for path in sorted(self.directory.glob("*.r")):
            match = REGION_NAME.fullmatch(path.name)
            if match:
                key = tuple(map(int, match.groups()))
                require(key not in self.paths, f"Duplicate native region: {path.name}")
                self.paths[key] = path
        self.layout = lru_cache(maxsize=12)(self._load_layout)

    def _load_layout(self, region):
        path = self.paths.get(region)
        return detect_layout(path.read_bytes()) if path else (None, {})

    def chunk(self, region, slot):
        record = self.layout(region)[1].get(slot)
        return None if record is None else read_states(decompress_chunk(record[0]))
