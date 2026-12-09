# -*- coding: utf-8 -*-
"""
MiniWorld Client .pkg Archive & LuaJIT Constant Inspector (mw_pkg_tool.py)
===========================================================================
Reads Mini World LZ4 .pkg bundles (game_script.pkg / patch_game_script.pkg / etc.)
without external dependencies beyond lz4, allowing any host AI agent to verify UI/store
limits, game CSV configs, or FairyGUI scripts directly from client archives.
"""
from __future__ import annotations

import argparse
import os
import struct
import sys
from pathlib import Path
import lz4.block


def default_pkg_dir() -> Path:
    return Path(os.path.expandvars(r"%APPDATA%\miniworddata110\pkg_assets"))


class MiniPkgArchive:
    def __init__(self, pkg_path: str | Path):
        self.pkg_path = str(pkg_path)
        with open(self.pkg_path, "rb") as f:
            _, _, tbl_off, tbl_sz = struct.unpack("<IIII", f.read(16))
            f.seek(tbl_off)
            raw = f.read(tbl_sz)
        usz = struct.unpack("<I", raw[:4])[0]
        tbl = lz4.block.decompress(raw[4:], uncompressed_size=usz)
        cur = 0
        n1 = struct.unpack_from("<I", tbl, cur)[0]
        cur += 4
        recs1 = [
            (
                struct.unpack_from("<II", tbl, cur + i * 44 + 16)[0],
                struct.unpack_from("<II", tbl, cur + i * 44 + 16)[1],
                struct.unpack_from("<I", tbl, cur + i * 44 + 40)[0],
            )
            for i in range(n1)
        ]
        cur += n1 * 44
        n2 = struct.unpack_from("<I", tbl, cur)[0]
        cur += 4
        recs2 = [struct.unpack_from("<III", tbl, cur + i * 12) for i in range(n2)]
        cur += n2 * 12
        n_paths = struct.unpack_from("<I", tbl, cur)[0]
        cur += 4
        self.files: dict[str, tuple[int, int, int]] = {}
        for _ in range(n_paths):
            slen = struct.unpack_from("<I", tbl, cur)[0]
            cur += 4
            path = tbl[cur : cur + slen].decode("utf-8", errors="replace")
            cur += (slen + 3) & ~3
            raw_idx = struct.unpack_from("<I", tbl, cur)[0]
            cur += 4
            self.files[path] = recs2[raw_idx & 0x7FFFFFFF] if (raw_idx & 0x80000000) else recs1[raw_idx]
        n_blks = struct.unpack_from("<I", tbl, cur)[0]
        cur += 4
        self.blocks = []
        fo, vo = 16, 16
        for _ in range(n_blks):
            us, cs = struct.unpack_from("<II", tbl, cur)
            cur += 8
            self.blocks.append((vo, us, fo, cs))
            vo += us
            fo += cs

    def read(self, path: str) -> bytes:
        off, sz, _ = self.files[path]
        out = bytearray()
        with open(self.pkg_path, "rb") as f:
            for vo, us, fo, cs in self.blocks:
                if vo + us <= off or vo >= off + sz:
                    continue
                f.seek(fo)
                cd = f.read(cs)
                ud = lz4.block.decompress(cd, uncompressed_size=us) if cs != us else cd
                out.extend(ud[max(0, off - vo) : min(us, off + sz - vo)])
        return bytes(out)


def decode_lj_constants(blob: bytes) -> list[dict]:
    def uleb(data: bytes, pos: int):
        v, shift = 0, 0
        while pos < len(data):
            b = data[pos]
            pos += 1
            v |= (b & 0x7F) << shift
            if not (b & 0x80):
                break
            shift += 7
        return v, pos

    def uleb33(data: bytes, pos: int):
        v = data[pos]
        isn = v & 1
        v >>= 1
        shift = 6
        pos += 1
        while data[pos - 1] & 0x80:
            b = data[pos]
            pos += 1
            v |= (b & 0x7F) << shift
            shift += 7
        return isn, v, pos

    if not blob.startswith(b"\x1bLJ"):
        return []
    pos = 4
    flags, pos = uleb(blob, pos)
    if not (flags & 2):
        nl, pos = uleb(blob, pos)
        pos += nl
    protos = []
    while pos < len(blob):
        psize, pos = uleb(blob, pos)
        if psize == 0:
            break
        pend = pos + psize
        pt = pos + 4
        sk, pt = uleb(blob, pt)
        sn, pt = uleb(blob, pt)
        sb, pt = uleb(blob, pt)
        fl = 0
        if not (flags & 2):
            _, pt = uleb(blob, pt)
            fl, pt = uleb(blob, pt)
            _, pt = uleb(blob, pt)
        bcs = [struct.unpack_from("<I", blob, pt + i * 4)[0] for i in range(sb)]
        pt += sb * 4 + blob[pos + 3] * 2
        kg = []

        def rt(pp: int):
            tp, pp = uleb(blob, pp)
            if tp >= 5:
                return blob[pp : pp + tp - 5].decode("utf-8", "ignore"), pp + tp - 5
            if tp == 3:
                v, pp = uleb(blob, pp)
                return (v - 0x100000000 if v & 0x80000000 else v), pp
            if tp == 4:
                lo, pp = uleb(blob, pp)
                hi, pp = uleb(blob, pp)
                return struct.unpack("<d", struct.pack("<II", lo, hi))[0], pp
            return (tp == 2 if tp in (1, 2) else None), pp

        for _ in range(sk):
            tp, pt = uleb(blob, pt)
            if tp >= 5:
                kg.append(blob[pt : pt + tp - 5].decode("utf-8", "ignore"))
                pt += tp - 5
            elif tp == 1:
                na, pt = uleb(blob, pt)
                nh, pt = uleb(blob, pt)
                d = {}
                for _ in range(na):
                    _, pt = rt(pt)
                for _ in range(nh):
                    k, pt = rt(pt)
                    v, pt = rt(pt)
                    d[k] = v
                kg.append(d)
            elif tp in (2, 3):
                _, pt = uleb(blob, pt)
                _, pt = uleb(blob, pt)
            elif tp == 4:
                _, pt = uleb(blob, pt)
        knums = []
        for _ in range(sn):
            isn, lo, pt = uleb33(blob, pt)
            if isn:
                hi, pt = uleb(blob, pt)
                knums.append(struct.unpack("<d", struct.pack("<II", lo & 0xFFFFFFFF, hi & 0xFFFFFFFF))[0])
            else:
                knums.append(lo - 0x100000000 if lo & 0x80000000 else lo)
        kshorts = [((ins >> 16) - 0x10000 if ((ins >> 16) & 0x8000) else (ins >> 16)) for ins in bcs if (ins & 0xFF) == 20]
        protos.append({"line": fl, "strs": list(reversed(kg)), "nums": knums, "kshorts_op20": kshorts})
        pos = pend
    return protos


def main() -> int:
    ap = argparse.ArgumentParser(description="MiniWorld .pkg Archive Inspector")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_s = sub.add_parser("search", help="Search filenames & LuaJIT string constants in script pkgs")
    p_s.add_argument("keyword")
    p_d = sub.add_parser("dump", help="Dump LuaJIT constants for a specific script path")
    p_d.add_argument("script_path")
    args = ap.parse_args()

    pdir = default_pkg_dir()
    pkgs = [pdir / "patch_game_script.pkg", pdir / "game_script.pkg"]
    seen = set()

    if args.cmd == "search":
        kw = args.keyword.lower()
        for pk in pkgs:
            if not pk.exists():
                continue
            arc = MiniPkgArchive(pk)
            for path in sorted(arc.files):
                if path in seen:
                    continue
                if kw in path.lower():
                    seen.add(path)
                    print(f"[{pk.name} PATH] {path}")
                    continue
                blob = arc.read(path)
                if args.keyword.encode("utf-8") in blob:
                    seen.add(path)
                    print(f"[{pk.name} BODY] {path}")
    elif args.cmd == "dump":
        for pk in pkgs:
            if not pk.exists():
                continue
            arc = MiniPkgArchive(pk)
            if args.script_path in arc.files:
                blob = arc.read(args.script_path)
                print(f"=== [{pk.name}] {args.script_path} ===")
                for pr in decode_lj_constants(blob):
                    if pr["strs"] or pr["nums"]:
                        print(f"L{pr['line']}: strs={pr['strs']} nums={pr['nums']} op20_ints={pr['kshorts_op20']}")
                return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
