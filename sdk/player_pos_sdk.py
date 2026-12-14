"""Read and patch a local player's saved actor position and flight state."""

from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from pathlib import Path
import os
import re
import struct
import tempfile

from gun_sdk import verify_map_closed


_ROLE_FILE = re.compile(r"u([1-9][0-9]{0,19})\.p")
_XYZ = struct.Struct("<iii")
_SCALE = 100
MOVE_MODES = ("keep", "walk", "fly")
_MOVEMENT_FIELD = 6
_FLY_FLAG = 0x08


def _read(data, fmt, offset):
    size = struct.calcsize(fmt)
    if offset < 0 or offset + size > len(data):
        raise ValueError("角色存档字段超出文件范围")
    return struct.unpack_from(fmt, data, offset)[0]


def _table_layout(data, table):
    vtable = table - _read(data, "<i", table)
    vtable_size = _read(data, "<H", vtable)
    table_size = _read(data, "<H", vtable + 2)
    if (
        vtable_size < 4 or vtable_size % 2 or vtable + vtable_size > len(data)
        or table_size < 4 or table + table_size > len(data)
    ):
        raise ValueError("角色存档的 FlatBuffers 结构不受支持")
    count = (vtable_size - 4) // 2
    offsets = struct.unpack_from(f"<{count}H", data, vtable + 4)
    if any(offset and not 4 <= offset < table_size for offset in offsets):
        raise ValueError("角色存档字段偏移超出表范围")
    return vtable, vtable_size, table_size, offsets


def _field(data, table, index, width, *, optional=False):
    _, _, table_size, offsets = _table_layout(data, table)
    offset = offsets[index] if index < len(offsets) else 0
    if not offset and optional:
        return None
    if not offset or offset + width > table_size or any(
        i != index and offset <= other < offset + width for i, other in enumerate(offsets)
    ):
        raise ValueError("角色档缺少所需的内联字段或布局不受支持")
    return table + offset


def _actor_reference(data, uin):
    root_table = _read(data, "<I", 0)
    actor_field = _field(data, root_table, 0, 4)
    actor_offset = _read(data, "<I", actor_field)
    if actor_offset < 4:
        raise ValueError("角色档缺少 Actor 表")
    actor_table = actor_field + actor_offset
    if _read(data, "<Q", _field(data, actor_table, 0, 8)) != uin:
        raise ValueError("Actor UIN 与角色文件名不一致")
    return actor_field, actor_table


def _movement(data, actor):
    field = _field(data, actor, _MOVEMENT_FIELD, 4, optional=True)
    flags = _read(data, "<I", field) if field is not None else 0
    return field, flags


def _mode_name(flags):
    return "fly" if flags & _FLY_FLAG else "walk"


def _add_flight_flags(data, actor_field, actor):
    """Use the end of the actor's private vtable for a new table header.

    The former header becomes the flags field. Existing field addresses and every
    relative pointer they contain stay unchanged. A new vtable describes the layout.
    """
    vtable, vtable_size, size, offsets = _table_layout(data, actor)
    header = actor - 4
    if vtable + vtable_size != actor or actor % 4 or vtable_size < 8 or size > 65531 or header < actor_field + 4:
        raise ValueError("角色档布局无法安全补写飞行字段")

    for pos in range(4, len(data) - 3, 4):
        if pos == actor or vtable <= pos < actor:
            continue
        value = _read(data, "<i", pos)
        if pos - value == vtable or (pos != actor_field and pos + value == actor and value > 0):
            raise ValueError("角色表或其 vtable 存在共享引用，无法安全补写飞行字段")

    expanded = [offset + 4 if offset else 0 for offset in offsets]
    expanded.extend([0] * max(0, _MOVEMENT_FIELD + 1 - len(expanded)))
    expanded[_MOVEMENT_FIELD] = 4
    new_vtable = len(data) + len(data) % 2
    if new_vtable - header > 0x7FFFFFFF:
        raise ValueError("角色文件超出可处理范围")
    if new_vtable > len(data):
        data.append(0)
    data.extend(struct.pack(f"<HH{len(expanded)}H", 4 + 2 * len(expanded), size + 4, *expanded))
    struct.pack_into("<I", data, actor_field, header - actor_field)
    struct.pack_into("<i", data, header, header - new_vtable)
    struct.pack_into("<I", data, actor, _FLY_FLAG)


def resolve_role(map_dir, uin=None):
    """Select a single saved role. Multiple roles require an explicit UIN."""
    roles = Path(map_dir).resolve() / "roles"
    if not roles.is_dir():
        raise FileNotFoundError("没有角色存档，请用该账号进图并正常退出一次")
    candidates = {
        int(match[1]): item
        for item in roles.iterdir()
        if (match := _ROLE_FILE.fullmatch(item.name)) and item.is_file()
    }
    if uin is None:
        if len(candidates) > 1:
            raise ValueError(f"地图有多个角色，请用 --uin 指定：{', '.join(map(str, sorted(candidates)))}")
        if candidates:
            uin = next(iter(candidates))
    if uin not in candidates:
        raise FileNotFoundError("找不到指定角色存档，请用该账号进图并正常退出一次")
    role = candidates[uin]
    if role.resolve() != role:
        raise ValueError("角色存档路径存在重定向")
    return role, uin


def _to_storage(value):
    try:
        coordinate = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError(f"无效坐标：{value}") from error
    if not coordinate.is_finite() or not Decimal("-21474836.48") <= coordinate <= Decimal("21474836.47"):
        raise ValueError(f"坐标超出角色存档的数值范围：{value}")
    exact = coordinate.quantize(Decimal("0.01"))
    if exact != coordinate:
        raise ValueError(f"坐标精度为 0.01 格：{value}")
    return int(exact * _SCALE)


def _world_coordinates(values):
    return tuple(value / _SCALE for value in values)


def read_position(map_dir, uin=None):
    role, uin = resolve_role(map_dir, uin)
    data = role.read_bytes()
    _, actor = _actor_reference(data, uin)
    position = _XYZ.unpack_from(data, _field(data, actor, 1, _XYZ.size))
    _, flags = _movement(data, actor)
    return {"uin": uin, "file": str(role), "position": _world_coordinates(position), "move_mode": _mode_name(flags)}


def _edit_actor(original, uin, position, move_mode):
    actor_field, actor = _actor_reference(original, uin)
    xyz_offset = _field(original, actor, 1, _XYZ.size)
    old_position = _XYZ.unpack_from(original, xyz_offset)
    new_position = old_position if position is None else position
    flag_offset, old_flags = _movement(original, actor)
    new_flags = old_flags
    if move_mode == "fly":
        new_flags |= _FLY_FLAG
    elif move_mode == "walk":
        new_flags &= ~_FLY_FLAG

    updated = bytearray(original)
    if new_position != old_position:
        _XYZ.pack_into(updated, xyz_offset, *new_position)
    if old_flags != new_flags:
        if flag_offset is None:
            _add_flight_flags(updated, actor_field, actor)
        else:
            struct.pack_into("<I", updated, flag_offset, new_flags)

    if move_mode == "fly":
        # Drop the velocity from the previous session when starting at a new hover.
        velocity = _field(original, actor, 2, _XYZ.size, optional=True)
        if velocity is not None:
            _XYZ.pack_into(updated, velocity, 0, 0, 0)

    _, updated_actor = _actor_reference(updated, uin)
    if (
        _XYZ.unpack_from(updated, _field(updated, updated_actor, 1, _XYZ.size)) != new_position
        or _movement(updated, updated_actor)[1] != new_flags
    ):
        raise ValueError("角色档坐标或移动方式回读失败")
    return bytes(updated), {
        "previous_position": _world_coordinates(old_position),
        "position": _world_coordinates(new_position),
        "previous_move_mode": _mode_name(old_flags),
        "move_mode": _mode_name(new_flags),
    }


@contextmanager
def _lock_role(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _stage(path, data):
    """Create a unique, flushed temporary file in the destination directory."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        return temporary
    except BaseException:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        raise


def set_position(map_dir, xyz=None, *, move_mode="keep", uin=None, log_path=None, backup_dir=None, dry_run=False):
    """Change saved coordinates, flight state, or both in one backed-up write."""
    map_dir = Path(map_dir).resolve()
    role, uin = resolve_role(map_dir, uin)
    if move_mode not in MOVE_MODES:
        raise ValueError(f"不支持的移动方式：{move_mode}")
    position = None if xyz is None else tuple(_to_storage(value) for value in xyz)
    if position is not None and len(position) != 3:
        raise ValueError("请提供 X、Y、Z 三个坐标")
    if position is None and move_mode == "keep":
        raise ValueError("请提供坐标或指定移动方式")
    report = {
        "uin": uin, "file": str(role), "changed": False, "dry_run": dry_run, "backup": None,
    }
    if dry_run:
        original = role.read_bytes()
        updated, actor_report = _edit_actor(original, uin, position, move_mode)
        return dict(report, **actor_report, would_change=updated != original)

    if log_path is None:
        raise ValueError("写入角色位置需要 GameApp.log")
    verify_map_closed(log_path)
    default_backup_root = (map_dir.parent / ".miniworld-player-pos-backups" / map_dir.name).resolve()
    backup_root = Path(backup_dir).resolve() if backup_dir is not None else default_backup_root
    if backup_root.is_relative_to(map_dir) or default_backup_root.is_relative_to(map_dir):
        raise ValueError("备份须放在地图目录外")
    with _lock_role(default_backup_root / f"u{uin}.lock"):
        verify_map_closed(log_path)
        original = role.read_bytes()
        updated, actor_report = _edit_actor(original, uin, position, move_mode)
        report.update(actor_report)
        if original == updated:
            return report

        backup_root.mkdir(parents=True, exist_ok=True)
        backup = Path(tempfile.mkdtemp(prefix=f"{map_dir.name}-u{uin}-", dir=backup_root)) / role.name
        staged_backup = _stage(backup, original)
        try:
            os.replace(staged_backup, backup)
        finally:
            staged_backup.unlink(missing_ok=True)
        if backup.read_bytes() != original:
            raise OSError(f"角色档备份校验失败：{backup}")

        staged_role = _stage(role, updated)
        try:
            verify_map_closed(log_path)
            if role.read_bytes() != original:
                raise RuntimeError("角色档在操作期间发生变化，已停止写入")
            os.replace(staged_role, role)
        finally:
            staged_role.unlink(missing_ok=True)
        if role.read_bytes() != updated:
            raise OSError(f"角色档写入后校验失败。原档备份：{backup}")
        return dict(report, changed=True, backup=str(backup))
