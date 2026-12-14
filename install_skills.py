# -*- coding: utf-8 -*-
"""
Install miniworld-dev-suite Skill into local AI host directories
(Codex, Universal .agents, Claude Code, Antigravity).
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent


def install_to_target(dst: Path, include_full_dbs: bool = False):
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)

    for folder in ("tools", "sdk", "scripts", "references", "agents", "assets"):
        src = REPO_ROOT / folder
        if src.exists():
            shutil.copytree(src, dst / folder, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    shutil.copy2(REPO_ROOT / "SKILL.md", dst / "SKILL.md")

    # Install lightweight kb + config template; optionally copy heavy vector DBs
    db_dst = dst / "databases"
    db_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO_ROOT / "databases" / "kb_config.example.json", db_dst / "kb_config.example.json")
    lite_src = REPO_ROOT / "databases" / "lite_kb"
    if lite_src.exists():
        shutil.copytree(lite_src, db_dst / "lite_kb", ignore=shutil.ignore_patterns("__pycache__"))

    if include_full_dbs:
        for sub in ("api_kb", "exp_kb", "asset_kbs"):
            s = REPO_ROOT / "databases" / sub
            if s.exists():
                shutil.copytree(
                    s,
                    db_dst / sub,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "kb_config.json", "*cache*.json", "search_results"),
                )


def main():
    ap = argparse.ArgumentParser(description="Install miniworld-dev-suite into AI host skill roots")
    ap.add_argument("--with-vectors", action="store_true", help="Also copy ~95MB vector .bin DBs into each host folder (by default tools point to REPO_ROOT/databases or lightweight KB)")
    ap.add_argument("--target", nargs="*", default=None, help="Custom target directories")
    args = ap.parse_args()

    home = Path.home()
    targets = (
        [Path(t) for t in args.target]
        if args.target
        else [
            home / ".codex" / "skills" / "miniworld-dev-suite",
            home / ".agents" / "skills" / "miniworld-dev-suite",
            home / ".claude" / "skills" / "miniworld-dev-suite",
            home / ".gemini" / "config" / "skills" / "miniworld-dev-suite",
        ]
    )

    for t in targets:
        install_to_target(t, include_full_dbs=args.with_vectors)
        print(f"[INSTALLED] {t}")


if __name__ == "__main__":
    main()
