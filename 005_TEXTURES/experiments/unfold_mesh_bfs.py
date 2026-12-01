import sys
from collections import deque
import numpy as np
import trimesh
from PIL import Image

glb_path = sys.argv[1]
geom_name = sys.argv[2]
out_path = sys.argv[3]
canvas_long_px = int(sys.argv[4]) if len(sys.argv) > 4 else 2048

scene = trimesh.load(glb_path)
geom = scene.geometry[geom_name]

verts3d = geom.vertices  # Nx3
faces = geom.faces       # Mx3 (original vertex indices, per-corner UV differs at seams)
uv = geom.visual.uv      # Nx2
tex = geom.visual.material.baseColorTexture.convert("RGBA")
tex_arr = np.asarray(tex)
tex_h, tex_w = tex_arr.shape[:2]

nF = len(faces)

# glTF duplicates vertices at UV seams / hard-normal boundaries, so two triangles
# that are geometrically touching often do NOT share a vertex INDEX. Rebuild
# connectivity from vertex POSITIONS (rounded to merge exact float dupes) and do
# all topology/placement in terms of these position-groups; UV sampling still
# uses the original per-corner vertex index (unaffected).
rounded = np.round(verts3d, 5)
_, group_id = np.unique(rounded, axis=0, return_inverse=True)
group_id = group_id.reshape(-1)
faces_g = group_id[faces]  # Mx3 group ids per face corner

edge_to_faces: dict[tuple[int, int], list[int]] = {}
for fi, (ga, gb, gc) in enumerate(faces_g):
    for ea, eb in ((ga, gb), (gb, gc), (ga, gc)):
        key = (ea, eb) if ea < eb else (eb, ea)
        edge_to_faces.setdefault(key, []).append(fi)

neighbors = [[] for _ in range(nF)]  # face_idx -> list of (neighbor_face_idx, group_a, group_b)
for (ga, gb), flist in edge_to_faces.items():
    for i in range(len(flist)):
        for j in range(i + 1, len(flist)):
            f0, f1 = flist[i], flist[j]
            neighbors[f0].append((f1, ga, gb))
            neighbors[f1].append((f0, ga, gb))

shared_edges = sum(1 for v in edge_to_faces.values() if len(v) >= 2)
print(f"edges: {len(edge_to_faces)} total, {shared_edges} shared by 2+ faces")

group_pos3d = {}
for gi, oi in zip(group_id, range(len(verts3d))):
    group_pos3d.setdefault(gi, verts3d[oi])


def edge_len_g(ga, gb):
    return np.linalg.norm(group_pos3d[ga] - group_pos3d[gb])


def solve_third_point(pA, pB, dA, dB, prefer_sign):
    pA = np.asarray(pA, dtype=np.float64)
    pB = np.asarray(pB, dtype=np.float64)
    d_ab = np.linalg.norm(pB - pA)
    if d_ab < 1e-9:
        return pA + np.array([dA, 0.0])
    a = (dA**2 - dB**2 + d_ab**2) / (2 * d_ab)
    h = np.sqrt(max(dA**2 - a**2, 0.0))
    dirv = (pB - pA) / d_ab
    perp = np.array([-dirv[1], dirv[0]])
    base = pA + a * dirv
    return base + h * perp if prefer_sign >= 0 else base - h * perp


def tri_sign(p0, p1, p2):
    return (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p1[1] - p0[1]) * (p2[0] - p0[0])


face_placed = np.zeros(nF, dtype=bool)
face_tri2d = np.zeros((nF, 3, 2), dtype=np.float64)  # 2D pos per face corner, same order as faces[fi]
all_min = np.array([1e18, 1e18])
all_max = np.array([-1e18, -1e18])
num_components = 0


def place_component(seed_face):
    global all_min, all_max, num_components
    num_components += 1
    ga, gb, gc = faces_g[seed_face]
    dab, dbc, dac = edge_len_g(ga, gb), edge_len_g(gb, gc), edge_len_g(ga, gc)
    p_a = np.array([0.0, 0.0])
    p_b = np.array([dab, 0.0])
    p_c = solve_third_point(p_a, p_b, dac, dbc, prefer_sign=1)
    local = {ga: p_a, gb: p_b, gc: p_c}
    face_tri2d[seed_face] = [p_a, p_b, p_c]
    face_placed[seed_face] = True
    target_sign = np.sign(tri_sign(p_a, p_b, p_c))

    q = deque([seed_face])
    placed_pts = [p_a, p_b, p_c]
    while q:
        f = q.popleft()
        for (nf, ga_e, gb_e) in neighbors[f]:
            if face_placed[nf]:
                continue
            fg = faces_g[nf]
            gc_list = [g for g in fg if g != ga_e and g != gb_e]
            if len(gc_list) != 1:
                continue
            gc_e = gc_list[0]
            if ga_e not in local or gb_e not in local:
                continue
            pA, pB = local[ga_e], local[gb_e]
            dA, dB = edge_len_g(ga_e, gc_e), edge_len_g(gb_e, gc_e)
            cand1 = solve_third_point(pA, pB, dA, dB, prefer_sign=1)
            cand2 = solve_third_point(pA, pB, dA, dB, prefer_sign=-1)

            def tri_for(vc_pos):
                return [pA if g == ga_e else pB if g == gb_e else vc_pos for g in fg]

            s1 = np.sign(tri_sign(*tri_for(cand1)))
            chosen = cand1 if s1 == target_sign else cand2
            local[gc_e] = chosen
            face_tri2d[nf] = tri_for(chosen)
            face_placed[nf] = True
            placed_pts.append(chosen)
            q.append(nf)

    pts = np.array(placed_pts)
    all_min = np.minimum(all_min, pts.min(axis=0))
    all_max = np.maximum(all_max, pts.max(axis=0))


for f in range(nF):
    if not face_placed[f]:
        place_component(f)

print(f"components: {num_components}, faces placed: {int(face_placed.sum())}/{nF}")

extent = all_max - all_min
if extent[1] >= extent[0]:
    canvas_h = canvas_long_px
    canvas_w = max(1, int(round(canvas_long_px * extent[0] / extent[1])))
else:
    canvas_w = canvas_long_px
    canvas_h = max(1, int(round(canvas_long_px * extent[1] / extent[0])))
print(f"layout extent: {extent}, canvas {canvas_w}x{canvas_h}")

canvas = np.zeros((canvas_h, canvas_w, 4), dtype=np.uint8)

tex_x_all = uv[:, 0] * (tex_w - 1)
tex_y_all = uv[:, 1] * (tex_h - 1)


def to_px(p):
    nx = (p[0] - all_min[0]) / extent[0] * (canvas_w - 1)
    ny = (all_max[1] - p[1]) / extent[1] * (canvas_h - 1)
    return nx, ny


for fi in range(nF):
    (x0, y0), (x1, y1), (x2, y2) = [to_px(p) for p in face_tri2d[fi]]
    i0, i1, i2 = faces[fi]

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

    inside = (w0 >= -1e-3) & (w1 >= -1e-3) & (w2 >= -1e-3)
    if not inside.any():
        continue

    tu = w0 * tex_x_all[i0] + w1 * tex_x_all[i1] + w2 * tex_x_all[i2]
    tv = w0 * tex_y_all[i0] + w1 * tex_y_all[i1] + w2 * tex_y_all[i2]
    tu_i = np.clip(np.round(tu), 0, tex_w - 1).astype(np.int32)
    tv_i = np.clip(np.round(tv), 0, tex_h - 1).astype(np.int32)

    sub = canvas[min_py:max_py + 1, min_px:max_px + 1]
    sampled = tex_arr[tv_i, tu_i]
    sub[inside] = sampled[inside]

Image.fromarray(canvas, "RGBA").save(out_path)
print("saved", out_path)
