import sys
import numpy as np
import trimesh
from PIL import Image

glb_path = sys.argv[1]
geom_name = sys.argv[2]
out_path = sys.argv[3]
canvas_long_px = int(sys.argv[4]) if len(sys.argv) > 4 else 2048

scene = trimesh.load(glb_path)
geom = scene.geometry[geom_name]

verts = geom.vertices  # Nx3: (X, Y=thickness, Z)
uv = geom.visual.uv    # Nx2
faces = geom.faces     # Mx3
tex = geom.visual.material.baseColorTexture.convert("RGBA")
tex_arr = np.asarray(tex)
tex_h, tex_w = tex_arr.shape[:2]

x = verts[:, 0]
z = verts[:, 2]
min_x, max_x = x.min(), x.max()
min_z, max_z = z.min(), z.max()
extent_x = max_x - min_x
extent_z = max_z - min_z

if extent_z >= extent_x:
    canvas_h = canvas_long_px
    canvas_w = max(1, int(round(canvas_long_px * extent_x / extent_z)))
else:
    canvas_w = canvas_long_px
    canvas_h = max(1, int(round(canvas_long_px * extent_z / extent_x)))

print(f"extents: x={extent_x:.3f}m z={extent_z:.3f}m -> canvas {canvas_w}x{canvas_h}")

# world (x,z) -> canvas pixel (px, py); py=0 at top corresponds to max_z (so "up" in world = up in image)
px = (x - min_x) / extent_x * (canvas_w - 1)
py = (max_z - z) / extent_z * (canvas_h - 1)

canvas = np.zeros((canvas_h, canvas_w, 4), dtype=np.uint8)
weight = np.zeros((canvas_h, canvas_w), dtype=np.float32)

u = uv[:, 0]
v = uv[:, 1]
tex_x = u * (tex_w - 1)
tex_y = v * (tex_h - 1)

for tri in faces:
    i0, i1, i2 = tri
    x0, y0 = px[i0], py[i0]
    x1, y1 = px[i1], py[i1]
    x2, y2 = px[i2], py[i2]

    min_px = max(0, int(np.floor(min(x0, x1, x2))))
    max_px = min(canvas_w - 1, int(np.ceil(max(x0, x1, x2))))
    min_py = max(0, int(np.floor(min(y0, y1, y2))))
    max_py = min(canvas_h - 1, int(np.ceil(max(y0, y1, y2))))
    if min_px > max_px or min_py > max_py:
        continue

    denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
    if abs(denom) < 1e-9:
        continue

    gy, gx = np.mgrid[min_py:max_py + 1, min_px:max_px + 1]
    gx = gx.astype(np.float64) + 0.5
    gy = gy.astype(np.float64) + 0.5

    w0 = ((y1 - y2) * (gx - x2) + (x2 - x1) * (gy - y2)) / denom
    w1 = ((y2 - y0) * (gx - x2) + (x0 - x2) * (gy - y2)) / denom
    w2 = 1.0 - w0 - w1

    eps = -1e-4
    inside = (w0 >= eps) & (w1 >= eps) & (w2 >= eps)
    if not inside.any():
        continue

    tu = w0 * tex_x[i0] + w1 * tex_x[i1] + w2 * tex_x[i2]
    tv = w0 * tex_y[i0] + w1 * tex_y[i1] + w2 * tex_y[i2]
    tu_i = np.clip(np.round(tu), 0, tex_w - 1).astype(np.int32)
    tv_i = np.clip(np.round(tv), 0, tex_h - 1).astype(np.int32)

    sub = canvas[min_py:max_py + 1, min_px:max_px + 1]
    sampled = tex_arr[tv_i, tu_i]
    sub[inside] = sampled[inside]

out_img = Image.fromarray(canvas, "RGBA")
out_img.save(out_path)
print("saved", out_path)
