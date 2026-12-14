"""Stage and install explicitly selected terrain regions with an external journal."""

from __future__ import annotations

import json
import os
import re
import tempfile
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

from .gun_sdk import verify_map_closed
from .terrain_region import REGION_NAME, detect_layout, require


PLAN_VERSION = 1
PLAN_NAME = "terrain-stage.json"


def digest(data):
    return sha256(data).hexdigest()


def plain_path(path):
    return not (path.is_symlink() or getattr(path, "is_junction", lambda: False)())


def target_map(path):
    path = Path(path)
    require(plain_path(path) and re.fullmatch(r"w\d+", path.name), f"Expected a local w<map ID> folder: {path}")
    resolved = path.resolve(strict=True)
    terrain = resolved / "m0"
    require(terrain.is_dir() and plain_path(terrain), f"Expected a real m0 folder: {terrain}")
    return resolved


def region_path(terrain, name):
    require(REGION_NAME.fullmatch(name), f"Invalid region filename: {name}")
    path = terrain / name
    require(plain_path(path) and (not path.exists() or path.is_file()), f"Expected a regular region file: {path}")
    return path


def optional_bytes(path):
    return path.read_bytes() if path.exists() else None


def optional_digest(data):
    return None if data is None else digest(data)


def atomic_write(path, data, *, staging=None):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=staging or path.parent, prefix=f".{path.name}.",
                                         suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_stage(directory, target, entries, *, kind, details):
    directory = Path(directory).resolve()
    target = target_map(target)
    require(not directory.is_relative_to(target), "Stage directory must be outside the target map")
    if directory.exists():
        require(directory.is_dir() and not any(directory.iterdir()), "Choose an empty stage directory")
    directory.mkdir(parents=True, exist_ok=True)
    regions = {}
    for name, (old, new, slots) in sorted(entries.items()):
        path = region_path(directory, name)
        _, records = detect_layout(new)
        require(set(slots) <= records.keys(), f"Staged chunk scope is missing from {name}")
        atomic_write(path, new)
        regions[name] = {"before": optional_digest(old), "after": digest(new), "slots": sorted(slots)}
    plan = {"version": PLAN_VERSION, "kind": kind, "target": str(target), "regions": regions, **details}
    atomic_write(directory / PLAN_NAME, json_bytes(plan))
    return plan


def read_stage(directory):
    directory = Path(directory).resolve(strict=True)
    plan = json.loads((directory / PLAN_NAME).read_bytes())
    require(plan.get("version") == PLAN_VERSION and isinstance(plan.get("regions"), dict), "Unknown terrain stage format")
    payloads = {}
    for name, record in plan["regions"].items():
        data = region_path(directory, name).read_bytes()
        require(digest(data) == record["after"], f"Staged data changed: {name}")
        _, slots = detect_layout(data)
        require(set(record["slots"]) <= slots.keys(), f"Staged verification scope is missing: {name}")
        payloads[name] = data
    return plan, payloads


@contextmanager
def map_lock(target):
    lock_root = target.parent / ".miniworld-terrain-locks" / target.name
    lock_root.mkdir(parents=True, exist_ok=True)
    with (lock_root / "install.lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield lock_root / "pending.json"


def _recover(target, journal, log):
    if not journal.is_file():
        return None
    transaction = json.loads(journal.read_bytes())
    require(transaction["target"] == str(target), "Recovery journal belongs to a different map")
    backup = Path(transaction["backup"]).resolve(strict=True)
    require(not backup.is_relative_to(target), "Recovery backup must be outside the map")
    if (backup / "committed.json").is_file() or (backup / "rolled-back.json").is_file():
        journal.unlink()
        return str(backup)
    restore = []
    for name, entry in transaction["regions"].items():
        path = region_path(target / "m0", name)
        current = optional_digest(optional_bytes(path))
        old = optional_bytes(region_path(backup, name))
        require(optional_digest(old) == entry["before"], f"Recovery backup is inconsistent: {name}")
        require(current in (entry["before"], entry["after"]), f"Region changed since the interrupted write: {path}")
        if current != entry["before"]:
            restore.append((path, current, old))
    for path, expected, old in restore:
        verify_map_closed(str(log))
        require(optional_digest(optional_bytes(path)) == expected, f"Region changed during recovery: {path}")
        if old is None:
            path.unlink()
        else:
            atomic_write(path, old, staging=target.parent)
    atomic_write(backup / "rolled-back.json", json_bytes(transaction))
    journal.unlink()
    return str(backup)


def recover(target, log):
    target = target_map(target)
    with map_lock(target) as journal:
        verify_map_closed(str(log))
        return _recover(target, journal, log)


def install(target, directory, log, backup_parent=None):
    target = target_map(target)
    plan, payloads = read_stage(directory)
    require(plan["target"] == str(target), "This stage was prepared for a different map directory")
    if not payloads:
        return {"regions": 0, "backup": None}
    backup_parent = Path(backup_parent or target.parent / ".miniworld-terrain-backups" / target.name).resolve()
    require(not backup_parent.is_relative_to(target), "Backup directory must be outside the target map")
    terrain = target / "m0"
    verify_map_closed(str(log))
    with map_lock(target) as journal:
        verify_map_closed(str(log))
        _recover(target, journal, log)
        old = {}
        for name, entry in plan["regions"].items():
            original = optional_bytes(region_path(terrain, name))
            require(optional_digest(original) == entry["before"], f"Target changed since staging: {name}")
            old[name] = original
        backup_parent.mkdir(parents=True, exist_ok=True)
        backup = Path(tempfile.mkdtemp(prefix="before_", dir=backup_parent))
        for name, data in old.items():
            if data is not None:
                atomic_write(backup / name, data)
                require(digest((backup / name).read_bytes()) == plan["regions"][name]["before"],
                        f"Backup readback differs: {name}")
        transaction = {"target": str(target), "backup": str(backup), "regions": plan["regions"]}
        atomic_write(journal, json_bytes(transaction))
        try:
            for name, data in payloads.items():
                verify_map_closed(str(log))
                dest = region_path(terrain, name)
                require(optional_bytes(dest) == old[name], f"Target changed during installation: {name}")
                atomic_write(dest, data, staging=target.parent)
            for name, entry in plan["regions"].items():
                require(digest(region_path(terrain, name).read_bytes()) == entry["after"], f"Readback differs: {name}")
            verify_map_closed(str(log))
        except BaseException:
            _recover(target, journal, log)
            raise
        atomic_write(backup / "committed.json", json_bytes(transaction))
        atomic_write(backup / PLAN_NAME, json_bytes(plan))
        journal.unlink()
    return {"regions": len(payloads), "backup": str(backup)}
