"""Make offline terrain previews, architectural sections and walking-route checks."""

from __future__ import annotations

import argparse
from collections import Counter, deque
import json
from math import isfinite
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mw_terrain import source_path
from sdk.arch_codec import (
    state_arc_plate, state_basic, state_log, state_slab, state_stair, state_triangle_slope,
    state_vary_vertical_slab, state_vertical_slab,
)
from sdk.terrain_build import FAMILIES
from sdk.terrain_region import RegionStore, require
from sdk.terrain_shapes import native_profile, properties, slice_prism, state_mesh
from sdk.terrain_volume import Volume, bounds_axes, crop_native, crop_volume, load_catalog, load_volume


def world_bounds(volume):
    x,y,z = volume.origin
    h,d,w = volume.blocks.shape
    return [x,y,z,x+w-1,y+h-1,z+d-1]


def read_crop(args):
    if args.volume is not None:
        volume = load_volume(args.volume, args.origin)
        bounds = list(args.bounds or world_bounds(volume))
    else:
        require(args.bounds, "Supply --bounds for native region sampling")
        bounds = list(args.bounds)
        volume = None
    if args.action == "section":
        i = "xyz".index(args.axis)
        require(isfinite(args.at) and bounds[i] <= args.at < bounds[i+3]+1, "The section plane is outside the crop")
        bounds[i] = bounds[i+3] = int(np.floor(args.at))
    if volume is not None:
        return crop_volume(volume,bounds), [], volume.origin
    crop,missing = crop_native(RegionStore(source_path(args.map)),bounds)
    return crop,missing,None


def board_states(bid, kind):
    if kind=="slab":
        return [state_slab(bid,n,top) for top in (False,True) for n in range(1,4 if top else 5)]
    if kind=="stair":
        return [state_stair(bid,d,up) for up in (False,True) for d in range(4)]
    if kind=="verticalslab":
        return [state_vertical_slab(bid,d,double) for double in (False,True) for d in range(4)]
    if kind=="varyverticalslab":
        return [state_vary_vertical_slab(bid,d,n) for n in range(1,5) for d in range(4)]
    if kind in FAMILIES[0xB73D43A1]:
        return [state_triangle_slope(bid,d,p) for p in range(4) for d in range(4)]
    if kind in FAMILIES[0x493964F2]:
        return [state_arc_plate(bid,d,p) for p in range(4) for d in range(4)]
    raise ValueError(f"Block {bid} ({kind}) has no supported orientation board")


def build_board(output, origin, blocks, backing, catalogue):
    rows = [board_states(bid,catalogue.get(bid,{}).get("type")) for bid in blocks]
    if backing is not None:
        kind = catalogue.get(backing,{}).get("type")
        require(kind in {"basic","log"}, "Choose a basic or log block for the board backing")
        backing = state_log(backing) if kind=="log" else state_basic(backing)
    height,width = 3*len(rows), 2*max(map(len,rows))-1
    require(0 <= origin[1] and origin[1]+height <= 256, "The board exceeds the supported native Y range")
    cells = np.zeros((height,2 if backing else 1,width),dtype=np.uint16)
    palette = [(0,()),(0,())]
    codes = {}

    def index(state):
        if state not in codes:
            codes[state] = len(palette)
            palette.append(state)
        return codes[state]

    if backing:
        cells[:,1,:] = index(backing)
    samples = []
    for row,states in enumerate(rows):
        for column,state in enumerate(states):
            x,y = 2*column,3*row+1
            cells[y,0,x] = index(state)
            samples.append({"xyz":[origin[0]+x,origin[1]+y,origin[2]],"state":state})
    if output.exists():
        require(output.is_dir() and not any(output.iterdir()), "Choose an empty sample-board directory")
    output.mkdir(parents=True,exist_ok=True)
    np.savez_compressed(output/"before.npz",blocks=np.zeros_like(cells),palette=json.dumps(palette[:2]),origin=origin)
    np.savez_compressed(output/"after.npz",blocks=cells,palette=json.dumps(palette),origin=origin)
    (output/"samples.json").write_text(json.dumps(samples,ensure_ascii=False,indent=2),encoding="utf-8")
    return {"output":str(output.resolve()),"samples":len(samples),"bounds":world_bounds(Volume(cells,tuple(palette),tuple(origin)))}


def color_for(state, catalogue, proxy):
    if proxy:
        return "#c19a80"
    meta = catalogue.get(state[0], {})
    tint = (meta.get("miniColor") or "a0afb6")[-6:]
    return f"#{tint}" if len(tint)==6 and all(char in "0123456789abcdefABCDEF" for char in tint) else "#a0afb6"


def draw_section(volume, catalogue, axis, at, scale):
    data = volume.blocks
    normal = "xyz".index(axis)
    local = at-np.floor(at)
    grid = (data[:,:,0], data[0], data[:,0,:])[normal]
    h,w = grid.shape
    require(6 <= scale <= 120 and max(w,h)*scale <= 8192, "Choose a smaller crop or section scale")
    margin,top = 58,50
    image = Image.new("RGB", (margin+w*scale+20,top+h*scale+45), "#f5f8fa")
    painter = ImageDraw.Draw(image)
    painter.text((16,16), f"{axis.upper()} = {at:g}   |   Native block section", fill="#223845")
    painter.text((16,33), "Ochre marks shapes drawn as cell proxies", fill="#76593b")
    for i in range(w+1):
        x = margin+i*scale
        painter.line((x,top,x,top+h*scale), fill="#dbe3e9")
    for i in range(h+1):
        y = top+i*scale
        painter.line((margin,y,margin+w*scale,y), fill="#dbe3e9")
    screen_axis = (2,0,0)[normal]
    level_axis = (1,2,1)[normal]
    horizontal,vertical = volume.origin[screen_axis],volume.origin[level_axis]
    for i in range(0,w,max(1,45//scale)):
        painter.text((margin+i*scale+2,top+h*scale+10), str(horizontal+i), fill="#405660")
    for i in range(0,h,max(1,35//scale)):
        j = i if normal==1 else h-i-1
        painter.text((5,top+j*scale+1), str(vertical+i), fill="#405660")
    cache, proxies = {},Counter()
    for row,col in np.argwhere(grid):
        index = int(grid[row,col])
        state = volume.palette[index]
        if state[0] == 0:
            continue
        if index not in cache:
            prisms, proxy = native_profile(state,catalogue)
            polygons = [polygon for prism in prisms if (polygon := slice_prism(prism,normal,local)) is not None]
            cache[index] = polygons, color_for(state,catalogue,proxy), proxy
        polygons,color,proxy = cache[index]
        for polygon in polygons:
            if normal==1:
                xy = [(margin+(col+x)*scale,top+(row+y)*scale) for x,y in polygon]
            else:
                xy = [(margin+(col+x)*scale,top+(h-row-y)*scale) for x,y in polygon]
            painter.polygon(xy, fill=color, outline="#7c8c93")
        if proxy and polygons:
            proxies[state[0]] += 1
    return image,proxies


def render_preview(volume, catalogue, textures, size, direction):
    try:
        from sdk.terrain_renderer import Renderer
    except ImportError as error:
        raise RuntimeError("3D preview requires ModernGL and an OpenGL 3.3 context") from error
    require(all(64 <= value <= 4096 for value in size), "Preview sides must be between 64 and 4096 pixels")
    require(all(map(isfinite,direction)) and np.hypot(direction[0],direction[2])>1.e-5,
            "For a straight overhead view use a horizontal section")
    if textures is not None:
        require(textures.is_dir(), f"Texture root is missing: {textures}")
    bids = {volume.palette[i][0] for i in np.unique(volume.blocks)}
    renderer = Renderer(bids,catalogue,textures)
    try:
        mesh,proxies = state_mesh(volume,renderer,catalogue)
        image,_,_ = renderer.render(mesh,tuple(size),tuple(direction),1.1)
    finally:
        renderer.ctx.release()
    height,width = size[1],size[0]
    y = np.linspace(0,1,height,dtype=np.float32)[:,None]
    mix = np.array((112,149,162),dtype=np.float32)*(1-y)+np.array((244,232,201),dtype=np.float32)*y
    background = Image.fromarray(np.broadcast_to(mix[:,None,:],(height,width,3)).astype("u1")).convert("RGBA")
    return Image.alpha_composite(background,image).convert("RGB"),proxies


def walking_routes(volume, catalogue, start, checks, flat_y=None):
    states, data = volume.palette, volume.blocks
    heading = ((1,0),(-1,0),(0,1),(0,-1))
    ox,oy,oz = volume.origin
    headroom = np.array([state[0]==0 for state in states])[data]
    stairs = []
    supported = []
    for bid,props in states:
        args = {key:value or 0 for key,_,value in props}
        direction = args.get(0x62572DBA,-1) if not args.get(0x8520F805) else -1
        meta = catalogue.get(bid,{})
        is_slab = 0x14393352 in args
        dry = meta.get("type") not in {"water","stillfluidwater","liquid","airwall","airwall_nobullet"}
        supported.append(bool(bid and dry and (direction>=0 or (args[0x14393352]==2 if is_slab else meta.get("fullCube")))))
        stairs.append(direction)
    support = np.array(supported)[data]
    if flat_y is not None and oy <= flat_y < oy+len(data):
        require(states[:2]==((0,()),(0,())), "Assumed flat ground applies to authors' unowned cells only")
        support[flat_y-oy] |= data[flat_y-oy]==0
    walk = support[:-2] & headroom[1:-1] & headroom[2:]
    stair_codes = np.asarray(stairs,dtype=np.int8)
    visited = np.zeros_like(walk)

    def local(world):
        return world[0]-ox,world[1]-oy,world[2]-oz

    def possible(x,y,z):
        return 1 <= y <= len(walk) and 0 <= z < walk.shape[1] and 0 <= x < walk.shape[2] and walk[y-1,z,x]

    start_local = local(start)
    require(possible(*start_local), f"Route start {start} lacks two clear cells or a supported foothold")
    pending = {local(point) for _,a,b in checks for point in (a,b)}
    sx,sy,sz = start_local
    visited[sy-1,sz,sx] = True
    queue = deque([start_local])
    while queue and pending:
        x,y,z = queue.popleft()
        pending.discard((x,y,z))
        for direction,(dx,dz) in enumerate(heading):
            u,v = x+dx,z+dz
            for step in (0,1,-1):
                next_y = y+step
                if not possible(u,next_y,v) or visited[next_y-1,v,u]:
                    continue
                if step==1 and stair_codes[data[y,v,u]]!=direction:
                    continue
                if step==-1 and stair_codes[data[y-1,z,x]]!=(direction^1):
                    continue
                visited[next_y-1,v,u] = True
                queue.append((u,next_y,v))
    failures = [{"name": title, "unreached": [point for point in (a,b) if local(point) in pending]}
                for title,a,b in checks if any(local(point) in pending for point in (a,b))]
    return {"start_xyz":start,"verified":len(checks)-len(failures),"failed":failures,
            "reachable_cells_visited":int(visited.sum()),"assumed_flat_y":flat_y}


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    sub = root.add_subparsers(dest="action",required=True)
    board = sub.add_parser("board",help="Prepare an isolated native shape board as two NPZ volumes")
    board.add_argument("--block",type=int,action="append",required=True)
    board.add_argument("--backing",type=int)
    board.add_argument("--catalog",type=Path,required=True)
    board.add_argument("--origin",type=int,nargs=3,required=True,metavar=("X","Y","Z"))
    board.add_argument("--output",type=Path,required=True)
    for mode,description in (("preview","Render an orthographic image"),
                             ("section","Draw a vertical or horizontal profile"),
                             ("routes","Check two-cell headroom, floor and stair directions")):
        task = sub.add_parser(mode,help=description)
        source = task.add_mutually_exclusive_group(required=True)
        source.add_argument("--map")
        source.add_argument("--volume",type=Path)
        task.add_argument("--origin",type=int,nargs=3,metavar=("X","Y","Z"))
        task.add_argument("--bounds",type=int,nargs=6,metavar=("X0","Y0","Z0","X1","Y1","Z1"))
        task.add_argument("--catalog",type=Path,required=mode=="routes")
        if mode=="preview":
            task.add_argument("--textures",type=Path)
            task.add_argument("--size",type=int,nargs=2,default=(1280,800))
            task.add_argument("--direction",type=float,nargs=3,default=(.5,.45,1.2))
        elif mode=="section":
            task.add_argument("--axis",choices="xyz",required=True)
            task.add_argument("--at",type=float,required=True)
            task.add_argument("--scale",type=int,default=24)
        else:
            task.add_argument("--start",type=int,nargs=3,required=True)
            task.add_argument("--to",type=int,nargs=3,action="append",default=[])
            task.add_argument("--checkpoints",type=Path,help="JSON with a checkpoints array of [name,start,end] entries")
            task.add_argument("--site-points",action="store_true",help="Checkpoint file is relative to the NPZ origin")
            task.add_argument("--assume-flat-y",type=int,help="Known flat ground for unowned NPZ cells at this Y")
        if mode!="routes":
            task.add_argument("--output",type=Path,required=True)
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        catalogue = load_catalog(args.catalog)
        if args.action=="board":
            print(json.dumps(build_board(args.output,args.origin,args.block,args.backing,catalogue),ensure_ascii=False,indent=2))
            return 0
        volume,missing,source_origin = read_crop(args)
        if args.action=="routes":
            require(args.assume_flat_y is None or args.volume is not None, "Use actual ground when checking a native map")
            checks = [(f"destination_{i}",args.start,end) for i,end in enumerate(args.to,1)]
            if args.checkpoints:
                points = json.loads(args.checkpoints.read_bytes())["checkpoints"]
                if args.site_points:
                    require(args.volume is not None, "Site-relative points require the source NPZ")
                    points = [(name,[a+b for a,b in zip(start,source_origin)],[a+b for a,b in zip(end,source_origin)])
                              for name,start,end in points]
                checks.extend(points)
            require(checks, "Supply --to or --checkpoints")
            result = walking_routes(volume,catalogue,args.start,checks,args.assume_flat_y)
            status = int(bool(result["failed"]))
        else:
            if args.action=="section":
                image,proxies = draw_section(volume,catalogue,args.axis,args.at,args.scale)
            else:
                image,proxies = render_preview(volume,catalogue,args.textures,args.size,args.direction)
            args.output.parent.mkdir(parents=True,exist_ok=True)
            image.save(args.output,quality=94)
            result,status = {"output":str(args.output),"approximate_shape_cells_by_id": proxies},0
        print(json.dumps({**result,"missing_chunks_xz":missing},ensure_ascii=False,indent=2))
        return status
    except (OSError,ValueError,RuntimeError,KeyError,IndexError) as error:
        print(f"[ERR] {error}",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
