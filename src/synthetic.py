"""Utilitarios para gerar cenas sinteticas de teste (tags + objeto).

Usados pelos scripts 99_generate_test_video.py e 99_generate_test_photo.py.
"""

import cv2
import numpy as np

import config
from src.aruco import get_dictionary, draw_marker


def make_texture(rng, size=128, block=16):
    img = np.zeros((size, size, 3), np.uint8)
    for by in range(0, size, block):
        for bx in range(0, size, block):
            c = rng.integers(30, 226, size=3)
            img[by:by + block, bx:bx + block] = c
    noise = rng.integers(-30, 31, size=(size, size, 3))
    return np.clip(img.astype(np.int32) + noise, 0, 255).astype(np.uint8)


def look_at(C, target, up=np.array([0.0, 0.0, 1.0])):
    r3 = target - C
    r3 /= np.linalg.norm(r3)
    r1 = np.cross(up, r3)
    r1 /= np.linalg.norm(r1)
    r2 = np.cross(r3, r1)
    R = np.vstack([r1, r2, r3])
    t = -R @ C
    return R, t


def draw_quad(canvas, texture, world_corners, R, t, K, dist, rvec):
    depth = (R @ np.array(world_corners).T + t.reshape(3, 1))[2]
    if np.any(depth <= 0.01):
        return
    pts, _ = cv2.projectPoints(np.array(world_corners, np.float32), rvec, t, K, dist)
    pts = pts.reshape(4, 2).astype(np.float32)
    h, w = texture.shape[:2]
    src = np.array([[0, 0], [w, 0], [w, h], [0, h]], np.float32)
    H = cv2.getPerspectiveTransform(src, pts)
    cv2.warpPerspective(texture, H, (canvas.shape[1], canvas.shape[0]),
                        dst=canvas, borderMode=cv2.BORDER_TRANSPARENT)


def build_board_texture(px_per_m=2400.0):
    """Textura do tapete em grade (branco + marcadores): (img, ex, ey)."""
    b = config.BOARD
    d = get_dictionary(b["dictionary"])
    nx, ny = int(b["markers_x"]), int(b["markers_y"])
    ml_mm = b["marker_length_m"] * 1000.0
    sep_mm = b["marker_separation_m"] * 1000.0
    margin_mm = b.get("margin_mm", 15.0)

    px_per_mm = px_per_m / 1000.0
    mp = int(round(ml_mm * px_per_mm))
    sp = int(round(sep_mm * px_per_mm))
    mg = int(round(margin_mm * px_per_mm))

    board_w_mm = nx * ml_mm + (nx - 1) * sep_mm
    board_h_mm = ny * ml_mm + (ny - 1) * sep_mm
    w = 2 * mg + nx * mp + (nx - 1) * sp
    h = 2 * mg + ny * mp + (ny - 1) * sp

    img = np.full((h, w, 3), 255, np.uint8)
    mid = 0
    for j in range(ny):
        for i in range(nx):
            m = draw_marker(d, mid, mp, 1)
            x = mg + i * (mp + sp)
            y = mg + j * (mp + sp)
            img[y:y + mp, x:x + mp] = cv2.cvtColor(m, cv2.COLOR_GRAY2BGR)
            mid += 1

    ex = (board_w_mm + 2 * margin_mm) / 1000.0
    ey = (board_h_mm + 2 * margin_mm) / 1000.0
    return img, ex, ey


def build_ring_texture(count, radius_m, px_per_m=2400.0):
    """Textura com 'count' tags em circulo: (img, ex, ey, layout)."""
    b = config.BOARD
    d = get_dictionary(b["dictionary"])
    ml = b["marker_length_m"]
    qz = ml / 6.0
    margin = 0.02
    ex = radius_m + ml / 2.0 + qz + margin
    ey = ex
    w = int(round(2 * ex * px_per_m))
    h = int(round(2 * ey * px_per_m))
    img = np.full((h, w, 3), 255, np.uint8)
    mp = int(round(ml * px_per_m))

    tags = []
    for k in range(count):
        ang = 2.0 * np.pi * k / count
        x = radius_m * np.cos(ang)
        y = radius_m * np.sin(ang)
        tags.append({"id": k, "x": round(float(x), 6), "y": round(float(y), 6), "angle_deg": 0.0})
        m = draw_marker(d, k, mp, 1)
        cx = int(round((x + ex) * px_per_m))
        cy = int(round((y + ey) * px_per_m))
        x0, y0 = cx - mp // 2, cy - mp // 2
        img[y0:y0 + mp, x0:x0 + mp] = cv2.cvtColor(m, cv2.COLOR_GRAY2BGR)

    layout = {"dictionary": b["dictionary"], "marker_length_m": ml, "tags": tags}
    return img, ex, ey, layout


def build_cube_faces(size_m, rng):
    h = size_m / 2.0
    s = size_m
    V = {
        "000": [-h, -h, 0.0], "100": [h, -h, 0.0], "110": [h, h, 0.0], "010": [-h, h, 0.0],
        "001": [-h, -h, s], "101": [h, -h, s], "111": [h, h, s], "011": [-h, h, s],
    }
    F = [
        ([V["001"], V["101"], V["111"], V["011"]], [0, 0, 1]),
        ([V["000"], V["100"], V["101"], V["001"]], [0, -1, 0]),
        ([V["010"], V["011"], V["111"], V["110"]], [0, 1, 0]),
        ([V["000"], V["001"], V["011"], V["010"]], [-1, 0, 0]),
        ([V["100"], V["110"], V["111"], V["101"]], [1, 0, 0]),
        ([V["000"], V["010"], V["110"], V["100"]], [0, 0, -1]),
    ]
    return [(np.array(c, float), np.array(n, float), make_texture(rng)) for c, n in F]


def build_ziggurat_faces(sizes_m, tier_h_m, rng):
    """Piramide escalonada: faces externas (sem faces internas)."""
    faces = []

    def add(corners, normal):
        faces.append((np.array(corners, float), np.array(normal, float), make_texture(rng)))

    h0 = sizes_m[0] / 2.0
    add([[-h0, -h0, 0], [h0, -h0, 0], [h0, h0, 0], [-h0, h0, 0]], [0, 0, -1])

    n = len(sizes_m)
    for i in range(n):
        s_lo = sizes_m[i]
        hl = s_lo / 2.0
        z0 = i * tier_h_m
        z1 = z0 + tier_h_m
        add([[-hl, -hl, z0], [hl, -hl, z0], [hl, -hl, z1], [-hl, -hl, z1]], [0, -1, 0])
        add([[-hl, hl, z0], [hl, hl, z0], [hl, hl, z1], [-hl, hl, z1]], [0, 1, 0])
        add([[-hl, -hl, z0], [-hl, hl, z0], [-hl, hl, z1], [-hl, -hl, z1]], [-1, 0, 0])
        add([[hl, -hl, z0], [hl, hl, z0], [hl, hl, z1], [hl, -hl, z1]], [1, 0, 0])

        if i < n - 1:
            hh = sizes_m[i + 1] / 2.0
            zt = z1
            add([[-hl, -hl, zt], [hl, -hl, zt], [hl, -hh, zt], [-hl, -hh, zt]], [0, 0, 1])
            add([[-hl, hh, zt], [hl, hh, zt], [hl, hl, zt], [-hl, hl, zt]], [0, 0, 1])
            add([[-hl, -hh, zt], [-hh, -hh, zt], [-hh, hh, zt], [-hl, hh, zt]], [0, 0, 1])
            add([[hh, -hh, zt], [hl, -hh, zt], [hl, hh, zt], [hh, hh, zt]], [0, 0, 1])
        else:
            add([[-hl, -hl, z1], [hl, -hl, z1], [hl, hl, z1], [-hl, hl, z1]], [0, 0, 1])

    return faces


def render_scene(sheet_tex, sheet_corners, faces, C, target, K, dist, W, H, floor=(200, 200, 200)):
    """Renderiza um frame da cena para a camera em C olhando para target."""
    R, t = look_at(C, target)
    rvec = cv2.Rodrigues(R)[0]
    canvas = np.full((H, W, 3), np.array(floor, np.uint8), np.uint8)
    draw_quad(canvas, sheet_tex, sheet_corners, R, t, K, dist, rvec=rvec)

    vis = []
    for corners, normal, tex in faces:
        centroid = corners.mean(axis=0)
        if np.dot(normal, C - centroid) <= 0:
            continue
        vis.append((float(np.linalg.norm(centroid - C)), corners, tex))
    vis.sort(key=lambda x: -x[0])
    for _, corners, tex in vis:
        draw_quad(canvas, tex, corners, R, t, K, dist, rvec=rvec)
    return canvas
