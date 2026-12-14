"""Orthographic OpenGL renderer ported from the native building reviews."""

from pathlib import Path

import moderngl as gl
import numpy as np
from PIL import Image

FACES = (
    ((0, -1, 0), ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1))),
    ((0, 1, 0), ((0, 1, 1), (1, 1, 1), (1, 1, 0), (0, 1, 0))),
    ((-1, 0, 0), ((0, 0, 1), (0, 0, 0), (0, 1, 0), (0, 1, 1))),
    ((1, 0, 0), ((1, 0, 0), (1, 0, 1), (1, 1, 1), (1, 1, 0))),
    ((0, 0, -1), ((1, 0, 0), (0, 0, 0), (0, 1, 0), (1, 1, 0))),
    ((0, 0, 1), ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))),
)
TRIS = np.array((0, 1, 2, 0, 2, 3))
UV = np.array(((0, 0), (1, 0), (1, 1), (0, 1)), dtype="f4")[TRIS]
SOFT_BLOCKS = {632, 636, 640, 642, 643, 648, 1112, 1206, 1210, 1217, 1222}
TINTS = {
    35: ("76e3ff", 0.67),
    112: ("483867", 0.49),
    411: ("8996af", 0.26),
    416: ("39adca", 0.65),
    456: ("b9924c", 0.62),
    547: ("435064", 0.60),
    550: ("ffbe5a", 0.77),
    573: ("424a68", 0.58),
    674: ("53657d", 0.57),
    677: ("7757a9", 0.63),
    678: ("455cbd", 0.53),
    682: ("222937", 0.77),
    684: ("2f374d", 0.65),
    862: ("eafffa", 0.87),
    863: ("ffa245", 0.86),
    865: ("52eeff", 0.89),
    872: ("da7dff", 0.86),
    875: ("72ffc0", 0.81),
    876: ("ff6657", 0.84),
    1106: ("263b50", 0.63),
    1110: ("d0f5ff", 0.84),
    1206: ("8bd8ee", 0.83),
    1210: ("56c5f5", 0.81),
    1217: ("9861df", 0.80),
    1222: ("4a627e", 0.73),
    169005: ("3a3a48", 0.52),
    1968: ("293f69", 0.67),
    1969: ("855137", 0.54),
    1970: ("503576", 0.55),
}
VERTEX = """
#version 330
in vec3 in_pos;
in vec3 in_normal;
in vec2 in_uv;
in vec3 in_mat;
uniform mat4 camera;
uniform mat4 sunlight;
out vec3 world_pos;
out vec3 normal;
out vec3 light_pos;
out vec2 uv;
flat out vec3 material;
void main() {
    gl_Position = camera * vec4(in_pos,1.0);
    light_pos=(sunlight*vec4(in_pos,1.0)).xyz*0.5+0.5;
    world_pos=in_pos; normal=in_normal; uv=in_uv; material=in_mat;
}
"""
FRAGMENT = """
#version 330
uniform sampler2DArray tiles;
uniform sampler2D shadow_depth;
uniform vec3 camera_dir;
uniform vec3 light_dir;
in vec3 world_pos;
in vec3 normal;
in vec3 light_pos;
in vec2 uv;
flat in vec3 material;
layout(location=0) out vec4 color;
layout(location=1) out vec4 bloom;
float shadow_amount() {
    if(any(lessThan(light_pos,vec3(0.001)))||any(greaterThan(light_pos,vec3(0.999)))) return 1.0;
    float sum = 0.0;
    float bias = .00065 + (1.0-max(dot(normal,light_dir),0.0))*.00065;
    vec2 texel = 1.0/vec2(textureSize(shadow_depth,0));
    for(int x=-1;x<=1;x++) for(int y=-1;y<=1;y++){
        float near_z=texture(shadow_depth,light_pos.xy+vec2(x,y)*texel*1.25).r;
        sum += light_pos.z - bias <= near_z ? 1.0 : 0.0;
    }
    return sum/9.0;
}
void main() {
    if (dot(normal,camera_dir)<-0.001) discard;
    vec4 tile=texture(tiles,vec3(uv,material.x));
    float emissive=material.y;
    float alpha=material.z;
    float edge=min(min(uv.x,1.0-uv.x),min(uv.y,1.0-uv.y));
    float fade=clamp((world_pos.y-3.0)/6.0,0.0,1.0);
    float diffuse=max(dot(normal,light_dir),0.0);
    float shadow=shadow_amount();
    float grain=0.95+0.10*fract(sin(dot(floor(world_pos+vec3(0.13)),vec3(51.1,10.7,37.9)))*17315.443);
    float seam=mix(0.94,1.0,smoothstep(0.0,0.09,edge));
    vec3 c=pow(max(tile.rgb,vec3(0.02)),vec3(1.24))
       *(0.70+0.67*diffuse*(0.20+0.8*shadow))*grain*seam;
    c += vec3(.025,.053,.091)*(0.45+0.55*max(normal.y,0.0));
    c *= mix(0.66,1.0,fade);
    if (emissive>0.0) c = mix(c,tile.rgb*0.78+0.24,0.24+0.68*emissive);
    if (alpha<1.0) {
        c = mix(tile.rgb,vec3(0.57,0.77,0.98),0.32+0.3*(1.0-abs(dot(normal,camera_dir))));
        alpha *= 0.30+0.68*(1.0-smoothstep(0.0,0.09,edge))+0.15*tile.a;
    }
    color=vec4(clamp(c,0.0,1.0),clamp(alpha,0.0,1.0));
    bloom=vec4(c*emissive*emissive,alpha);
}
"""
SHADOW_VERTEX = """
#version 330
in vec3 in_pos;
uniform mat4 sunlight;
void main(){gl_Position=sunlight*vec4(in_pos,1.0);}
"""
SHADOW_FRAGMENT = """
#version 330
void main(){}
"""


def tint_rgb(value):
    return tuple(bytes.fromhex(value))


def read_tile(root, catalog, bid, top, size=32):
    entry = catalog.get(bid, {})
    relative = entry.get("topTex" if top else "sideTex")
    name = (root / relative).resolve() if root is not None and relative else None
    if name is not None and not name.is_relative_to(root.resolve()):
        raise ValueError(f"Texture path escapes the catalogue root: {relative}")
    tint, strength = TINTS.get(bid, (entry.get("miniColor") or "858ba5", 0.19))
    color = np.array(tint_rgb(tint[-6:]), dtype=np.float32)
    if name and name.is_file():
        with Image.open(name) as im:
            tile = np.asarray(
                im.convert("RGBA").resize((size, size), Image.Resampling.NEAREST),
                dtype=np.float32,
            ).copy()
        luminance = np.clip(
            tile[:, :, :3].mean(axis=2) / max(76, tile[:, :, :3].mean()), 0.58, 1.35
        )
        for channel in range(3):
            tile[:, :, channel] = (
                tile[:, :, channel] * (1 - strength)
                + color[channel] * strength * luminance
            )
        if int(entry.get("light") or 0) > 8:
            tile[:, :, :3] = np.maximum(tile[:, :, :3], color * 0.67)
    else:
        tile = np.empty((size, size, 4), dtype=np.float32)
        grid = np.indices((size, size)).sum(axis=0)
        tile[:, :, :3] = color + (4 * ((grid % 7) - 3))[:, :, None]
        tile[:, :, 3] = 255
    return np.clip(tile, 0, 255).astype("u1")[::-1].tobytes()


def quad_vertices(points, corners, normal, mat):
    records = np.empty((len(points), 6, 11), dtype="f4")
    records[:, :, :3] = points[:, None, :] + corners[TRIS][None, :, :]
    records[:, :, 3:6] = normal
    records[:, :, 6:8] = UV
    records[:, :, 8:] = mat
    return records


def norm(vector):
    vector = np.asarray(vector, dtype="f4")
    return vector / np.linalg.norm(vector)


def matrix(center, direction, width, height, span):
    f = norm(direction)
    right = norm(np.cross((0, 1, 0), f))
    up = np.cross(f, right)
    axes = np.array([right * 2 / width, up * 2 / height, -f * 2 / span], dtype="f4")
    projection = np.eye(4, dtype="f4")
    projection[:3, :3] = axes
    projection[:3, 3] = -axes @ np.asarray(center)
    return projection


def fit(points, direction, shape, margin):
    f = norm(direction)
    right = norm(np.cross((0, 1, 0), f))
    up = np.cross(f, right)
    bounds = np.asarray(points) @ np.array([right, up, f]).T
    minb, maxb = bounds.min(axis=0), bounds.max(axis=0)
    center = ((minb + maxb) / 2) @ np.array([right, up, f])
    aspect = shape[0] / shape[1]
    width = max(maxb[0] - minb[0], (maxb[1] - minb[1]) * aspect) * margin
    return matrix(
        center, f, width, width / aspect, max(250.0, (maxb[2] - minb[2]) * 1.65)
    )


class Renderer:
    def __init__(self, block_ids, catalog, tex_root):
        bids = sorted(set(block_ids) - {0})
        if not bids:
            raise ValueError("The preview crop contains no occupied cells")
        self.ctx = gl.create_standalone_context(require=330)
        keys = [(bid, top) for bid in bids for top in (False, True)]
        self.index = {key: i for i, key in enumerate(keys)}
        self.tiles = self.ctx.texture_array(
            (32, 32, len(keys)),
            4,
            b"".join(read_tile(tex_root, catalog, *key) for key in keys),
        )
        self.tiles.build_mipmaps()
        self.tiles.filter = (gl.NEAREST_MIPMAP_LINEAR, gl.LINEAR)
        self.program = self.ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
        self.depth_program = self.ctx.program(
            vertex_shader=SHADOW_VERTEX, fragment_shader=SHADOW_FRAGMENT
        )
        self.sun = norm((-0.51, 0.82, 0.28))
        self.program["light_dir"].value = tuple(self.sun)
        self.program["tiles"].value = 0
        self.program["shadow_depth"].value = 1

    def render(self, mesh, shape, direction, margin, frame=None):
        ctx = self.ctx
        opaque, glass = mesh
        visible = [layer for layer in mesh if len(layer)]
        if not visible:
            raise ValueError("The preview crop contains no geometry")
        points = np.concatenate([layer[:, :, :3].reshape(-1, 3) for layer in visible])
        limits = points.min(axis=0), points.max(axis=0)
        lo, hi = limits
        corners = np.array(
            [
                (x, y, z)
                for x in (lo[0], hi[0])
                for y in (lo[1], hi[1])
                for z in (lo[2], hi[2])
            ]
        )
        # Fit against real silhouette points so tall towers and cross-shaped plazas frame tightly.
        auto = points[::6]
        f = norm(direction)
        view = fit(auto if frame is None else frame, f, shape, margin)
        sun = fit(corners, self.sun, (1, 1), 1.13)
        color = ctx.texture(shape, 4)
        emissive = ctx.texture(shape, 4)
        depth = ctx.depth_renderbuffer(shape)
        fbo = ctx.framebuffer(
            color_attachments=(color, emissive), depth_attachment=depth
        )
        shadow = ctx.depth_texture((2048, 2048))
        shadow.compare_func = ""
        shadow.repeat_x = shadow.repeat_y = False
        shadow.filter = (gl.NEAREST, gl.NEAREST)
        depth_fb = ctx.framebuffer(depth_attachment=shadow)

        ctx.enable_only(gl.DEPTH_TEST)
        ctx.depth_func = "<="
        depth_fb.use()
        depth_fb.clear(depth=1.0)
        resources = [depth_fb, shadow, fbo, depth, color, emissive]
        arr = None
        if len(opaque):
            raw = ctx.buffer(opaque.tobytes())
            arr = ctx.vertex_array(
                self.program, [(raw, "3f 3f 2f 3f", "in_pos", "in_normal", "in_uv", "in_mat")],
            )
            depth_arr = ctx.vertex_array(self.depth_program, [(raw, "3f 32x", "in_pos")])
            self.depth_program["sunlight"].write(sun.T.copy().tobytes())
            depth_arr.render(gl.TRIANGLES)
            resources[:0] = (arr, depth_arr, raw)

        fbo.use()
        fbo.clear(0.0, 0.0, 0.0, 0.0, depth=1.0)
        self.tiles.use(0)
        shadow.use(1)
        self.program["sunlight"].write(sun.T.copy().tobytes())
        self.program["camera"].write(view.T.copy().tobytes())
        self.program["camera_dir"].value = tuple(f)
        if arr is not None:
            arr.render(gl.TRIANGLES)
        if len(glass):
            order = np.argsort(glass[:, 0, :3] @ f)
            glass_vbo = ctx.buffer(glass[order].tobytes())
            ga = ctx.vertex_array(
                self.program,
                [(glass_vbo, "3f 3f 2f 3f", "in_pos", "in_normal", "in_uv", "in_mat")],
            )
            ctx.enable(gl.BLEND)
            # Standard RGB compositing, with separately accumulated opacity.
            ctx.blend_func = (
                gl.SRC_ALPHA,
                gl.ONE_MINUS_SRC_ALPHA,
                gl.ONE,
                gl.ONE_MINUS_SRC_ALPHA,
            )
            ga.render(gl.TRIANGLES)
            ga.release()
            glass_vbo.release()
        matrix_out = view
        rendered = Image.frombytes("RGBA", shape, color.read()).transpose(
            Image.Transpose.FLIP_TOP_BOTTOM
        )
        glow = Image.frombytes("RGBA", shape, emissive.read()).transpose(
            Image.Transpose.FLIP_TOP_BOTTOM
        )
        for obj in resources:
            obj.release()
        return rendered, glow, matrix_out
