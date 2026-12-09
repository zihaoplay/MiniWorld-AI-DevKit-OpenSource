# -*- coding: utf-8 -*-
"""
迷你世界 3.0 离线自定义生物 SDK (MiniWorld 3.0 Offline Creature SDK)
核心能力:
  1. 100% 字节级精确 MiniBinV2 编解码器（支持 signed int8/16/32/64、0x2F float64、C++/Lua 两种短整数边界）
  2. 100% 无损 allocatedids.json (XOR 0xAF + 12块置换 + MiniBinV2) 编解码器
  3. 完整 5+1 文件离线造生物闭环:
       - ugc/scene/prefabs/monster/<RID>.uprefab  (AssetPrefab, classType=1, 9大组件全可定制)
       - ugc/scene/prefabs/monster/<RID>.png_     (资源库缩略图图标)
       - ugc/scene/allocatedids.json              (分配运行时整数 monsterId = 1000001+N)
       - string/38_0.t & string/38_1.t            (elkR 本地化名称注册)
       - resourceList.data                        (Type=7, pType=1, 精确同步 fSize)
       - [可选] ugc/scene/assets/tree/<MAPID>_MapDefault.uscene (直接将生物实例摆放到 3D 场景坐标！)
"""
import base64
import copy
import json
import os
import re
import shutil
import struct
import time
import zlib

# ---------------- elkR & ZipCrypto 基础编解码 ----------------
ELKR_ALPH = "Vg21WQ5KdRt0yNpcr9m4O3PoHaZvsLeCY8FjSwiTkUbuEBIJlAG7fqXM6xDnzh-;"
STD_B64   = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
ENC_TRANS = str.maketrans(STD_B64 + "=", ELKR_ALPH + "_")
DEC_TRANS = str.maketrans(ELKR_ALPH + "_", STD_B64 + "=")


def elkr_encode(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii").translate(ENC_TRANS)


def elkr_decode(enc: str) -> str:
    s = re.sub(r"[\s\ufeff]", "", enc)
    b64 = s.translate(DEC_TRANS)
    b64 += "=" * ((4 - len(b64) % 4) % 4)
    return base64.b64decode(b64).decode("utf-8")


_CRCT = []
for _n in range(256):
    _c = _n
    for _ in range(8):
        _c = (0xEDB88320 ^ (_c >> 1)) if (_c & 1) else (_c >> 1)
    _CRCT.append(_c & 0xFFFFFFFF)


def _crc32_step(k, b):
    return ((k >> 8) ^ _CRCT[(k ^ b) & 0xFF]) & 0xFFFFFFFF


def crc_of(buf: bytes) -> int:
    c = 0xFFFFFFFF
    for b in buf:
        c = _crc32_step(c, b)
    return (c ^ 0xFFFFFFFF) & 0xFFFFFFFF


def _zc_step(k, pl):
    k0 = _crc32_step(k[0], pl)
    k1 = (((k[1] + (k0 & 0xFF)) * 134775813) + 1) & 0xFFFFFFFF
    k2 = _crc32_step(k[2], (k1 >> 24) & 0xFF)
    return [k0, k1, k2]


def _zc_ks(k):
    t = (k[2] | 2) & 0xFFFF
    return ((t * (t ^ 1)) >> 8) & 0xFF


ZC_KEYS = [0x1F85D854, 0xDBAF3374, 0xC4D7BE09]


def atomic_write_bytes(path: str, data: bytes):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def write_zc_container(path: str, items: list):
    locals_, centrals, offset = [], [], 0
    for name, raw in items:
        nb = name.encode("utf-8")
        raw = raw.encode("utf-8") if isinstance(raw, str) else raw
        co = zlib.compressobj(zlib.Z_DEFAULT_COMPRESSION, zlib.DEFLATED, -15)
        comp = co.compress(raw) + co.flush()
        crc = crc_of(raw)
        plain = os.urandom(11) + bytes([(crc >> 24) & 0xFF]) + comp
        k = list(ZC_KEYS)
        enc = bytearray(len(plain))
        for i, pl in enumerate(plain):
            enc[i] = pl ^ _zc_ks(k)
            k = _zc_step(k, pl)
        payload = bytes(enc)
        lh = struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 3, 8, 0, 0x20,
                         crc, len(payload), len(raw), len(nb), 0) + nb
        ch = struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, 20, 20, 3, 8, 0, 0x20,
                         crc, len(payload), len(raw), len(nb), 0, 0, 0, 0, 0, offset) + nb
        locals_.extend([lh, payload])
        centrals.append(ch)
        offset += len(lh) + len(payload)
    cd = b"".join(centrals)
    cmt = b"miniw"
    eocd = struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, len(items), len(items), len(cd), offset, len(cmt)) + cmt
    atomic_write_bytes(path, b"".join(locals_) + cd + eocd)


def read_zc_container(path: str):
    b = open(path, "rb").read()
    eocd = b.rfind(b"PK\x05\x06")
    n = struct.unpack_from("<H", b, eocd + 10)[0]
    off = struct.unpack_from("<I", b, eocd + 16)[0]
    out = []
    for _ in range(n):
        flags, method = struct.unpack_from("<HH", b, off + 8)
        crc, csize, usize = struct.unpack_from("<III", b, off + 16)
        nl, el, cl = struct.unpack_from("<HHH", b, off + 28)
        lho = struct.unpack_from("<I", b, off + 42)[0]
        name = b[off + 46:off + 46 + nl].decode("utf-8", "replace")
        lnl, lel = struct.unpack_from("<HH", b, lho + 26)
        ds = lho + 30 + lnl + lel
        body = b[ds:ds + csize]
        k = list(ZC_KEYS)
        dec = bytearray(csize - 12)
        for i in range(csize):
            pl = body[i] ^ _zc_ks(k)
            k = _zc_step(k, pl)
            if i >= 12:
                dec[i - 12] = pl
        data = zlib.decompress(bytes(dec), -15) if method == 8 else bytes(dec)
        assert len(data) == usize and crc_of(data) == crc, f"CRC mismatch {name}"
        out.append((name, data))
        off += 46 + nl + el + cl
    return out


# ---------------- 100% 字节级精确 MiniBinV2 编解码器 ----------------
class MiniBinV2Decoder:
    def __init__(self, buf: bytes):
        self.buf = buf
        n = struct.unpack_from("<I", buf, 0)[0]
        self.pos = 4
        self.strs = [self._read_raw_str() for _ in range(n)]

    def _read_raw_str(self):
        tag = self.buf[self.pos]; self.pos += 1
        if 0x50 <= tag <= 0x5A:
            slen = tag - 0x50
        elif tag == 0x5C:
            slen = self.buf[self.pos]; self.pos += 1
        elif tag == 0x5D:
            slen = struct.unpack_from("<H", self.buf, self.pos)[0]; self.pos += 2
        elif tag == 0x5E:
            slen = struct.unpack_from("<I", self.buf, self.pos)[0]; self.pos += 4
        else:
            raise ValueError(f"Unknown raw str tag {hex(tag)} at {self.pos - 1}")
        s = self.buf[self.pos:self.pos + slen].decode("utf-8")
        self.pos += slen
        return s

    def read_val(self):
        tag = self.buf[self.pos]; self.pos += 1
        if tag == 0x00: return None
        if tag == 0x01: return True
        if tag == 0x02: return False
        if 0x10 <= tag <= 0x1B: return tag - 0x10
        if tag == 0x1C:
            v = struct.unpack_from("<b", self.buf, self.pos)[0]; self.pos += 1; return v
        if tag == 0x1D:
            v = struct.unpack_from("<h", self.buf, self.pos)[0]; self.pos += 2; return v
        if tag == 0x1E:
            v = struct.unpack_from("<i", self.buf, self.pos)[0]; self.pos += 4; return v
        if tag == 0x1F:
            v = struct.unpack_from("<q", self.buf, self.pos)[0]; self.pos += 8; return v
        if 0x20 <= tag <= 0x2A: return -(tag - 0x20)
        if tag == 0x2E:
            v = struct.unpack_from("<f", self.buf, self.pos)[0]; self.pos += 4; return v
        if tag == 0x2F:
            v = struct.unpack_from("<d", self.buf, self.pos)[0]; self.pos += 8; return v
        if 0x30 <= tag <= 0x3A:
            return [self.read_val() for _ in range(tag - 0x30)]
        if tag == 0x3C:
            cnt = self.buf[self.pos]; self.pos += 1
            return [self.read_val() for _ in range(cnt)]
        if tag == 0x3D:
            cnt = struct.unpack_from("<H", self.buf, self.pos)[0]; self.pos += 2
            return [self.read_val() for _ in range(cnt)]
        if tag == 0x3E:
            cnt = struct.unpack_from("<I", self.buf, self.pos)[0]; self.pos += 4
            return [self.read_val() for _ in range(cnt)]
        if 0x40 <= tag <= 0x4A:
            return self._read_dict(tag - 0x40)
        if tag == 0x4C:
            cnt = self.buf[self.pos]; self.pos += 1
            return self._read_dict(cnt)
        if tag == 0x4D:
            cnt = struct.unpack_from("<H", self.buf, self.pos)[0]; self.pos += 2
            return self._read_dict(cnt)
        if tag == 0x4E:
            cnt = struct.unpack_from("<I", self.buf, self.pos)[0]; self.pos += 4
            return self._read_dict(cnt)
        if 0x50 <= tag <= 0x5E:
            self.pos -= 1; return self._read_raw_str()
        if 0x60 <= tag <= 0x6A:
            return self.strs[tag - 0x60]
        if tag == 0x6C:
            idx = self.buf[self.pos]; self.pos += 1; return self.strs[idx]
        if tag == 0x6D:
            idx = struct.unpack_from("<H", self.buf, self.pos)[0]; self.pos += 2; return self.strs[idx]
        if tag == 0x6E:
            idx = struct.unpack_from("<I", self.buf, self.pos)[0]; self.pos += 4; return self.strs[idx]
        raise ValueError(f"Unknown MiniBinV2 tag {hex(tag)} at {self.pos - 1}")

    def _read_dict(self, cnt):
        d = {}
        for _ in range(cnt):
            k = self.read_val()
            v = self.read_val()
            d[k] = v
        return d


def encode_minibin_v2(obj, *, strict_c_int10: bool = False) -> bytes:
    """
    100% 字节级精确 MiniBinV2 编码器：
    - 全部 0xXC 单字节长度/索引严格为有符号 int8 (<= 127)
    - 浮点数使用 0x2F IEEE-754 float64
    - strict_c_int10=True 用于 resourceList.data (C++ 整数短编码上限 10)
    - strict_c_int10=False 用于 .uprefab / .uscene / allocatedids.json (整数短编码上限 11)
    """
    int_max_inline = 10 if strict_c_int10 else 11
    strs, str_idx = [], {}

    def intern(s: str) -> int:
        idx = str_idx.get(s)
        if idx is None:
            idx = len(strs); str_idx[s] = idx; strs.append(s)
        return idx

    def enc_raw_str(s: str) -> bytes:
        bs = s.encode("utf-8"); n = len(bs)
        if n <= 10: return bytes([0x50 + n]) + bs
        if n <= 127: return bytes([0x5C, n]) + bs
        if n <= 32767: return bytes([0x5D]) + struct.pack("<h", n) + bs
        return bytes([0x5E]) + struct.pack("<i", n) + bs

    body = bytearray()

    def write_str(s: str):
        idx = intern(s)
        if idx <= 10: body.append(0x60 + idx)
        elif idx <= 127: body.extend([0x6C, idx])
        elif idx <= 32767: body.append(0x6D); body.extend(struct.pack("<h", idx))
        else: body.append(0x6E); body.extend(struct.pack("<i", idx))

    def write_val(v):
        if v is None: body.append(0x00)
        elif isinstance(v, bool): body.append(0x01 if v else 0x02)
        elif isinstance(v, int):
            if 0 <= v <= int_max_inline:
                body.append(0x10 + v)
            elif -128 <= v <= 127:
                body.append(0x1C); body.extend(struct.pack("<b", v))
            elif -32768 <= v <= 32767:
                body.append(0x1D); body.extend(struct.pack("<h", v))
            elif -2147483648 <= v <= 2147483647:
                body.append(0x1E); body.extend(struct.pack("<i", v))
            else:
                body.append(0x1F); body.extend(struct.pack("<q", v))
        elif isinstance(v, float):
            body.append(0x2F); body.extend(struct.pack("<d", v))
        elif isinstance(v, str):
            write_str(v)
        elif isinstance(v, list):
            cnt = len(v)
            if cnt <= 10: body.append(0x30 + cnt)
            elif cnt <= 127: body.extend([0x3C, cnt])
            elif cnt <= 32767: body.append(0x3D); body.extend(struct.pack("<h", cnt))
            else: body.append(0x3E); body.extend(struct.pack("<i", cnt))
            for it in v: write_val(it)
        elif isinstance(v, dict):
            cnt = len(v)
            if cnt <= 10: body.append(0x40 + cnt)
            elif cnt <= 127: body.extend([0x4C, cnt])
            elif cnt <= 32767: body.append(0x4D); body.extend(struct.pack("<h", cnt))
            else: body.append(0x4E); body.extend(struct.pack("<i", cnt))
            for k, dv in v.items(): write_val(k); write_val(dv)
        else:
            raise TypeError(f"Unsupported MiniBinV2 type: {type(v)}")

    write_val(obj)
    pool = bytearray(struct.pack("<I", len(strs)))
    for s in strs:
        pool.extend(enc_raw_str(s))
    return bytes(pool) + bytes(body)


# ---------------- allocatedids.json (XOR 0xAF + 12块置换 + MiniBinV2) ----------------
DEFAULT_PERM_12 = [2, 3, 8, 10, 4, 9, 12, 6, 11, 1, 7, 5]


def decode_allocatedids(path: str):
    raw = open(path, "rb").read()
    x = bytes(b ^ 0xAF for b in raw)
    hdr_sz, ver, mode, pay_sz, n_blk = struct.unpack_from("<5I", x, 0)
    perm = list(struct.unpack_from(f"<{n_blk}I", x, 20))
    payload = x[hdr_sz:hdr_sz + pay_sz]
    if pay_sz == 0:
        return {}, perm
    base_len = pay_sz // n_blk
    rem = pay_sz % n_blk
    chunks = {}
    pos = 0
    for p in perm:
        clen = base_len + (rem if p == n_blk else 0)
        chunks[p] = payload[pos:pos + clen]
        pos += clen
    unshuf = b"".join(chunks[i] for i in range(1, n_blk + 1))
    return MiniBinV2Decoder(unshuf).read_val(), perm


def encode_allocatedids(obj: dict, perm: list = None) -> bytes:
    perm = list(perm) if perm else list(DEFAULT_PERM_12)
    n_blk = len(perm)
    payload_plain = encode_minibin_v2(obj, strict_c_int10=False)
    pay_sz = len(payload_plain)
    hdr_sz = 88
    # 按 n_blk 切分（最后一块承担余数 rem）并按 perm 重排
    base_len = pay_sz // n_blk
    rem = pay_sz % n_blk
    orig_chunks = {}
    pos = 0
    for i in range(1, n_blk + 1):
        clen = base_len + (rem if i == n_blk else 0)
        orig_chunks[i] = payload_plain[pos:pos + clen]
        pos += clen
    shuffled = b"".join(orig_chunks[p] for p in perm)
    hdr = bytearray(struct.pack("<5I", hdr_sz, 1, 2, pay_sz, n_blk))
    hdr.extend(struct.pack(f"<{n_blk}I", *perm))
    hdr.extend(b"\x00" * (hdr_sz - len(hdr)))
    plain = bytes(hdr) + shuffled
    return bytes(b ^ 0xAF for b in plain)


# ---------------- 离线造生物核心工厂 ----------------
TEMPLATE_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "decoded_specimen", "creature_uprefab.json")


def _load_base_template():
    """以实机采集并字节级验证的 r1_1000000000000000001_9328 资产为基准骨架，保证 100% 字段兼容。"""
    local_tpl = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "base_monster.uprefab")
    raw_uprefab_sample = r"%APPDATA%\miniworddata110\data\w12345678901234\ugc\scene\prefabs\monster\r1_1000000000000000001_9328.uprefab"
    for cand in (local_tpl, raw_uprefab_sample):
        if os.path.exists(cand):
            items = dict(read_zc_container(cand))
            desc = json.loads(items["desc.json"].decode("utf-8"))
            bin_key = next(k for k in items if k.endswith(".uprefab"))
            data = MiniBinV2Decoder(items[bin_key]).read_val()
            return desc, data
    raise FileNotFoundError(f"Missing reference monster template: {local_tpl}")


def _get_comp(root_node: dict, name: str) -> dict:
    for c in root_node["components"]:
        if c["name"] == name:
            return c["properties"]
    raise KeyError(f"Component not found: {name}")


def build_creature_uprefab(
    *,
    rid: str,
    name: str,
    owner_uin: int,
    model_ref: str,
    model_depend_str: str = None,
    cver: int = 81152,
    hp: int = 100,
    max_hp: int = None,
    hp_recover: int = 0,
    attack: int = 10,
    attack_distance: int = 8,
    view_distance: int = 16,
    def_physical: int = 0,
    team: int = 0,
    walk_speed: float = 10,
    run_speed: float = 200,
    jump_speed: float = 50,
    walk_action: str = "100101",
    run_action: str = "100101",
    jump_action: str = "100109",
    attack_action: str = "100105",
    hurt_action: str = "100107",
    death_action: str = "100106",
    scale: tuple = (1, 1, 1),
    collider_height: float = 1.8,
    collider_radius: float = 0.6,
    color_rgba: tuple = (255, 255, 255, 255),
    material_slots: int = 1,
    btree_id: str = None,
    drop_exp: int = 10,
    script_cid: str = None,
    script_name: str = None,
    root_instance_id: int = None,
    ts: int = None,
):
    """
    构造完整且 100% 符合迷你世界 3.0 协议的自定义生物 .uprefab 二进制与 desc.json。
    - model_ref:
        - 自定义 FBX 模型: "UGCGameObject_s_<snowflake>"（需同时提供 model_depend_str）
        - 官方内置生物模型: "mob_<id>"（例如 "mob_3101", "mob_3400", "mob_3817"）
    """
    ts = int(ts or time.time())
    max_hp = max_hp if max_hp is not None else hp
    base_desc, base_data = _load_base_template()
    desc = copy.deepcopy(base_desc)
    data = copy.deepcopy(base_data)

    # 1. 更新 AssetPrefab 元信息（注意 root.instanceid 必须是整数，不是字符串 rid！）
    data["name"] = name
    data["uuid"] = rid
    data["uin"] = owner_uin
    data["createtime"] = ts
    data["modifytime"] = ts
    root = data["root"]
    root["name"] = name
    if root_instance_id is None:
        # 从 rid 尾号生成稳定的 64 位整数实例 ID（与引擎 4294967335 区间一致）
        tail_digits = "".join(ch for ch in rid.split("_")[-1] if ch.isdigit())
        root_instance_id = 4294967336 + (int(tail_digits) if tail_digits else 1)
    root["instanceid"] = int(root_instance_id)

    # 2. Model 组件
    m_props = _get_comp(root, "Model")
    m_props["model"]["value"] = model_ref
    m_props["useCustomModel"] = True
    cr, cg, cb, ca = color_rgba
    base_slot = copy.deepcopy(m_props["materialGroup"]["value"][0])
    base_slot["value"]["color"]["value"] = {"a": ca, "b": cb, "g": cg, "r": cr}
    m_props["materialGroup"]["value"] = [copy.deepcopy(base_slot) for _ in range(max(1, int(material_slots)))]

    # 3. HP 组件
    hp_props = _get_comp(root, "HP")
    hp_props["hp"] = hp
    hp_props["maxHp"] = max_hp
    hp_props["recover"] = hp_recover

    # 4. Fight 组件
    f_props = _get_comp(root, "Fight")
    f_props["attack"] = attack
    f_props["attackDistance"] = attack_distance
    f_props["viewDistance"] = view_distance
    f_props["defPhysical"] = def_physical
    f_props["team"]["value"] = team
    f_props["animationName"]["value"] = attack_action
    f_props["hurtAnimation"]["value"] = hurt_action
    f_props["deathAnimation"]["value"] = death_action

    # 5. Move 组件
    mv_props = _get_comp(root, "Move")
    mv_props["walkSpeed"] = walk_speed
    mv_props["runSpeed"]["value"] = run_speed
    mv_props["jumpSpeed"] = jump_speed
    mv_props["walkAction"]["value"] = walk_action
    mv_props["runAction"]["value"] = run_action
    mv_props["jumpAction"]["value"] = jump_action

    # 6. Collider & Transform 组件
    col_props = _get_comp(root, "Collider")
    col_props["height"] = float(collider_height)
    col_props["radius"] = float(collider_radius)
    col_props["width"] = float(collider_radius)

    tf_props = _get_comp(root, "Transform")
    sx, sy, sz = scale
    tf_props["scale"]["value"] = {"x": sx, "y": sy, "z": sz}

    # 7. BTree 组件（若不挂行为树则置空数组）
    bt_props = _get_comp(root, "BTree")
    if btree_id:
        bt_props["BTreeArray"]["value"] = [{
            "__type__": "CustomData",
            "value": {
                "isEnable": {"__type__": "Boolean", "value": True},
                "treeid": {"__type__": "String", "value": btree_id},
            },
        }]
    else:
        bt_props["BTreeArray"]["value"] = {}

    # 8. DropItem 经验
    di_props = _get_comp(root, "DropItem")
    di_props["dropExp"] = drop_exp

    # 9. 可选挂载组件脚本
    if script_cid:
        root["components"].append({
            "__type__": "Component",
            "active": True,
            "name": script_cid,
            "properties": {},
        })

    # 10. desc.json 依赖项精准装配
    depends = []
    if model_depend_str:
        depends.append(model_depend_str)
    depends.append("mat_79000203|t=24")
    if btree_id:
        depends.append(f"{btree_id}|t=50")
    if script_cid:
        depends.append(f"{script_cid}|name={script_name or script_cid}|t=2")

    desc["id"] = rid
    desc["owner"] = owner_uin
    desc["cTime"] = ts
    desc["cver"] = cver
    desc["prefabType"] = 1
    desc["type"] = 7
    desc["dependIds"] = depends

    bin_bytes = encode_minibin_v2(data, strict_c_int10=False)
    desc_bytes = json.dumps(desc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return bin_bytes, desc_bytes, data


def make_scene_mob_node_json(prefab_data: dict, *, mob_def_id: int, node_index: int, instance_id: int, pos: tuple, rot: tuple = (0, 0, 0)) -> str:
    """
    将生物预制体实例化为 MapDefault.uscene 的 scene.children JSON 字符串节点，
    直接摆放到地图 3D 坐标 (x, y, z) 上！
    """
    node = copy.deepcopy(prefab_data["root"])
    rid = prefab_data["uuid"]
    node["index"] = node_index
    node["instanceid"] = instance_id
    node["instanceparam"] = {"objtype": 1, "meshtype": -1}
    node["mapId"] = 0
    node["nodeType"] = "mob"
    node["mobDef"] = mob_def_id
    node["prefabrefer"] = {
        "name": "PrefabRefer",
        "PrefabRootIndex": 1,
        "PrefabNodeIndex": 1,
        "PrefabUUID": rid,
        "__type__": "PrefabRefer",
        "active": True,
    }
    mv = _get_comp(node, "Move")
    if "navAdditionalGroup" in mv and "value" not in mv["navAdditionalGroup"]:
        mv["navAdditionalGroup"]["value"] = ""
    tf = _get_comp(node, "Transform")
    px, py, pz = pos
    rx, ry, rz = rot
    tf["position"]["value"] = {"x": px, "y": py, "z": pz}
    tf["rotation"]["value"] = {"x": rx, "y": ry, "z": rz}
    return json.dumps(node, ensure_ascii=False, separators=(",", ":"))


def extract_fbx_depend_str(map_dir: str, model_sid: str) -> str:
    """从地图 resourceList.data 提取已上传 FBX 模型的完整 dependIds 依赖串 (t=53)。"""
    rl_path = os.path.join(map_dir, "resourceList.data")
    rl = dict(read_zc_container(rl_path))
    obj = MiniBinV2Decoder(rl["resourceList.data"]).read_val()
    for info in obj["resouceInfos"]:
        if info.get("id") == model_sid:
            meta = json.loads(info["meta"])
            dep_str = json.dumps({"dependInfo": meta.get("dependInfo", [])}, ensure_ascii=False, separators=(",", ":"))
            return f"{model_sid}|v={info.get('version', 10)}|name={info['Name']}|s3={info['sId']}|dependIds={dep_str}|t=53"
    raise KeyError(f"Model {model_sid} not found in resourceList.data")


def register_creature_to_map(
    map_dir: str,
    *,
    rid: str,
    name: str,
    uprefab_bin: bytes,
    uprefab_desc: bytes,
    prefab_data: dict,
    icon_png_bytes: bytes,
    place_positions: list = None,
    ts: int = None,
):
    """
    执行完整 5+1 文件原子注册闭环，将离线构造的生物写入目标地图目录！
    返回分配到的运行时整数 mobDef (如 1000002)。
    """
    ts = int(ts or time.time())

    # 1. 写入 ugc/scene/prefabs/monster/<RID>.uprefab 与 <RID>.png_
    up_path = os.path.join(map_dir, "ugc", "scene", "prefabs", "monster", f"{rid}.uprefab")
    png_path = os.path.join(map_dir, "ugc", "scene", "prefabs", "monster", f"{rid}.png_")
    write_zc_container(up_path, [
        (f"{rid}.uprefab", uprefab_bin),
        ("desc.json", uprefab_desc),
    ])
    atomic_write_bytes(png_path, icon_png_bytes)
    up_fsize = os.path.getsize(up_path)

    # 2. 更新 ugc/scene/allocatedids.json（分配或复用运行时整数 monsterId = 1000000 + N）
    alloc_path = os.path.join(map_dir, "ugc", "scene", "allocatedids.json")
    alloc_obj, perm = decode_allocatedids(alloc_path)
    m_list = alloc_obj.setdefault("monsterIds", [])
    existing_id = None
    for item in m_list:
        if item.get("resid") == rid:
            existing_id = item["id"]
            break
    if existing_id is None:
        next_seq = int(alloc_obj.get("monsterAllocId", 0)) + 1
        existing_id = 1000000 + next_seq
        alloc_obj["monsterAllocId"] = next_seq
        m_list.append({"id": existing_id, "resid": rid})
    atomic_write_bytes(alloc_path, encode_allocatedids(alloc_obj, perm))

    # 3. 更新 string/38_0.t & string/38_1.t (elkR 生物名称本地化表)
    s38_0_p = os.path.join(map_dir, "string", "38_0.t")
    s38_1_p = os.path.join(map_dir, "string", "38_1.t")
    s38_0 = json.loads(elkr_decode(open(s38_0_p, "r", encoding="utf-8").read())) if os.path.exists(s38_0_p) else {"fileIndex": "1", "fileStrNum": "0"}
    s38_1 = json.loads(elkr_decode(open(s38_1_p, "r", encoding="utf-8").read())) if os.path.exists(s38_1_p) else {}
    key_n = f"{rid}?n"
    s38_0[key_n] = "1"
    s38_1[key_n] = name
    s38_0["fileStrNum"] = str(sum(1 for k in s38_0 if k not in ("fileIndex", "fileStrNum")))
    atomic_write_bytes(s38_0_p, elkr_encode(json.dumps(s38_0, ensure_ascii=False, indent="\t", sort_keys=True).replace("\n", "\r\n")).encode("utf-8"))
    atomic_write_bytes(s38_1_p, elkr_encode(json.dumps(s38_1, ensure_ascii=False, indent="\t", sort_keys=True).replace("\n", "\r\n")).encode("utf-8"))

    # 4. 更新 resourceList.data (严格 strict_c_int10=True，精确同步 fSize)
    rl_path = os.path.join(map_dir, "resourceList.data")
    rl_items = dict(read_zc_container(rl_path))
    rl_obj = MiniBinV2Decoder(rl_items["resourceList.data"]).read_val()
    rl_desc = json.loads(rl_items["desc.json"].decode("utf-8"))
    updated = False
    for info in rl_obj["resouceInfos"]:
        if info.get("id") == rid:
            info["Name"] = name
            info["fSize"] = up_fsize
            info["createTime"] = ts
            updated = True
            break
    if not updated:
        rl_obj["resouceInfos"].append({
            "FolderIdx": 29,
            "Name": name,
            "Type": 7,
            "createTime": ts,
            "fSize": up_fsize,
            "id": rid,
            "pType": 1,
        })
    rl_desc["cTime"] = ts
    write_zc_container(rl_path, [
        ("desc.json", json.dumps(rl_desc, ensure_ascii=False, indent="\t").encode("utf-8")),
        ("resourceList.data", encode_minibin_v2(rl_obj, strict_c_int10=True)),
    ])

    # 5. [可选] 直接将生物实例摆放到 3D 场景树 <MAPID>_MapDefault.uscene
    if place_positions:
        map_id = os.path.basename(map_dir).lstrip("w")
        sc_name = f"{map_id}_MapDefault.uscene"
        sc_path = os.path.join(map_dir, "ugc", "scene", "assets", "tree", sc_name)
        sc_items = dict(read_zc_container(sc_path))
        sc_obj = MiniBinV2Decoder(sc_items[sc_name]).read_val()
        sc_desc = json.loads(sc_items["desc.json"].decode("utf-8"))

        # 先移除该 rid 的旧实例（幂等可重跑）
        kept = []
        max_inst_id = 4294967300
        for ch_str in sc_obj["scene"].get("children", []):
            ch = json.loads(ch_str) if isinstance(ch_str, str) else ch_str
            max_inst_id = max(max_inst_id, int(ch.get("instanceid", 4294967300)))
            pref = ch.get("prefabrefer", {})
            if pref.get("PrefabUUID") != rid:
                kept.append(ch_str)

        node_idx = int(sc_obj.get("nodeindex", 5))
        for pos_rot in place_positions:
            pos = pos_rot[:3]
            rot = pos_rot[3:6] if len(pos_rot) >= 6 else (0, 0, 0)
            node_idx += 1
            max_inst_id += 1
            kept.append(make_scene_mob_node_json(
                prefab_data,
                mob_def_id=existing_id,
                node_index=node_idx,
                instance_id=max_inst_id,
                pos=pos,
                rot=rot,
            ))

        sc_obj["scene"]["children"] = kept
        sc_obj["nodeindex"] = node_idx
        sc_obj["nodecount"] = len(kept) + 2
        sc_obj["modifytime"] = ts
        sc_desc["cTime"] = ts

        write_zc_container(sc_path, [
            (sc_name, encode_minibin_v2(sc_obj, strict_c_int10=False)),
            ("desc.json", json.dumps(sc_desc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")),
        ])
        # 同步更新 resourceList.data 中场景树 fSize
        sc_fsize = os.path.getsize(sc_path)
        rl_items2 = dict(read_zc_container(rl_path))
        rl_obj2 = MiniBinV2Decoder(rl_items2["resourceList.data"]).read_val()
        for info in rl_obj2["resouceInfos"]:
            if info.get("id") == f"{map_id}_MapDefault":
                info["fSize"] = sc_fsize
        write_zc_container(rl_path, [
            ("desc.json", rl_items2["desc.json"]),
            ("resourceList.data", encode_minibin_v2(rl_obj2, strict_c_int10=True)),
        ])

    return existing_id, up_fsize
