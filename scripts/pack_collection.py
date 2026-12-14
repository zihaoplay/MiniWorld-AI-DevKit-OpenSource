"""Pack a four-tier catalogue into a local single-file viewer. No client or network required."""

import argparse
import base64
import html
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

from PIL import Image

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "tools"))
from mw_assets import output, read, require


def b64(b):
    return base64.b64encode(b).decode("ascii")


def web(im, size):
    thumb = im.copy()
    thumb.thumbnail((size, size), Image.Resampling.LANCZOS)
    data = io.BytesIO()
    thumb.save(data, format="WEBP", quality=92, method=3)
    return "data:image/webp;base64," + b64(data.getvalue())


def pack(root, doc):
    mesh = {}

    def asset(name):
        p = (root / name).resolve(strict=True)
        require(p.is_relative_to(root) and p.is_file(), name)
        return p

    for key, s in doc["mesh"].items():
        shape = asset(s["shape"]).read_bytes()
        blob = json.loads(zlib.decompress(shape))
        require(
            blob["parts"]
            and all(
                len(zlib.decompress(base64.b64decode(v))) % 30 == 0 for v in blob["parts"].values()
            ),
            key,
        )
        if "normals" in blob:
            require(set(blob["normals"]) == set(blob["parts"]), key)
            for part, encoded in blob["parts"].items():
                count = len(zlib.decompress(base64.b64decode(encoded))) // 10
                ns = zlib.decompress(base64.b64decode(blob["normals"][part]))
                require(len(ns) == count * 6, "顶点与法线数不符 " + key)
        require(len(blob["tracks"]["idle"]) >= 2, key)

        def tex(k):
            return Image.open(asset(s[k])).convert("RGB")

        base = tex("base")
        rough = tex("rough")
        metal = tex("metal")
        emit = tex("glow")
        require(len({im.size for im in [base, rough, metal, emit]}) == 1, "材质尺寸不一致")
        orm = Image.merge(
            "RGB", (Image.new("L", base.size, 255), rough.getchannel(0), metal.getchannel(0))
        )
        off = s.get("offset", [0, 0, 0])
        require(len(off) == 3 and all(math.isfinite(q) for q in off), key)
        mesh[key] = dict(
            shape=b64(shape),
            paint=web(base, 1024),
            pbr=web(orm, 512),
            emit=web(emit, 512),
            offset=off,
        )
    items = []
    require(doc["groups"], "空系列")
    for i, group in enumerate(doc["groups"], 1):
        require(len(group["tiers"]) == 4, "每组需要四档素材")
        for t, r in enumerate(group["tiers"], 1):
            k = r["id"]
            extra = r.get("extra")
            require(k in mesh and (not extra or extra in mesh), k)
            pic = Image.open(asset(r["pic"])).convert("RGBA")
            require(pic.getbbox(), "预览图全透明")
            pic = pic.crop(pic.getbbox())
            audio = {}
            for typ in "SER":
                data = asset(r["audio"][typ]).read_bytes()
                require(data.startswith(b"OggS"), typ)
                audio[typ] = "data:audio/ogg;base64," + b64(data)
            col = r.get("color", "84D5FF")
            require(re.fullmatch("[0-9a-fA-F]{6}", col), col)
            items.append(
                dict(
                    id=k,
                    i=i,
                    t=t,
                    extra=extra,
                    short=group["name"],
                    typ=group.get("type", ""),
                    english=group.get("en", ""),
                    skin=r["name"],
                    tier=r.get("tier", ["原皮", "史诗", "传说", "典藏"][t - 1]),
                    voice=r.get("voice", ""),
                    note=r.get("note", ""),
                    colors=[col] * 3,
                    audio=audio,
                    pic=web(pic, 950),
                    thumb=web(pic, 330),
                )
            )
    return dict(items=items, mesh=mesh)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--modules", type=Path, help="directory containing three and esbuild")
    p.add_argument("--esbuild", type=Path)
    a = p.parse_args()
    require(a.out.suffix.lower() == ".html", "输出扩展名应为 .html")
    root = a.manifest.resolve().parent
    doc = read(a.manifest)
    modules = (a.modules or root / "node_modules").resolve()
    bundler = a.esbuild or next(
        (
            x
            for x in [modules / "@esbuild/win32-x64/esbuild.exe", modules / ".bin/esbuild"]
            if x.is_file()
        ),
        None,
    )
    require(bundler and bundler.is_file(), "指定 --esbuild 可执行文件")
    assets = BASE / "assets"
    with tempfile.TemporaryDirectory() as tmp:
        js = Path(tmp) / "viewer.js"
        shutil.copyfile(assets / "collection.js", js)
        dist = Path(tmp) / "bundle.js"
        subprocess.run(
            [
                str(bundler.resolve()),
                str(js),
                "--bundle",
                "--minify",
                "--target=chrome110",
                "--outfile=" + str(dist),
            ],
            check=True,
            env={**os.environ, "NODE_PATH": str(modules)},
        )
        code = dist.read_text(encoding="utf8")
    bank = pack(root, doc)
    license = (modules / "three/LICENSE").read_text(encoding="utf8")
    page = (assets / "collection.html").read_text(encoding="utf8")
    content = json.dumps(bank, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace(
        "<", r"\u003c"
    )
    tokens = dict(
        TITLE=html.escape(doc["title"]),
        TOTAL=str(len(bank["items"])),
        COUNT=str(len(doc["groups"])),
        CODE="/*" + license + "*/\n" + code.replace("</script", r"<\/script"),
        PAYLOAD=content,
    )
    page = re.sub("__(TITLE|COUNT|TOTAL|CODE|PAYLOAD)__", lambda m: tokens[m[1]], page)
    with output(a.out) as tmp:
        tmp.write_text(page, encoding="utf8")
        payload = (
            tmp.read_text(encoding="utf8")
            .split('<script id="data" type="application/json">', 1)[1]
            .split("</script>", 1)[0]
        )
        require(json.loads(payload) == bank, "本地展柜内容回读不符")
    print("Verified viewer:", len(bank["items"]), "items,", len(bank["mesh"]), "meshes")


if __name__ == "__main__":
    main()
