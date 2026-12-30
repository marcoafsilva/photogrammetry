"""Geometria do relevo 2.5D (extrusao plana e relevo por heightmap) + STL."""

import math
import os
import struct

import numpy as np


# ---------------------------------------------------------------------------
# Extrusao de poligono (relevo plano)
# ---------------------------------------------------------------------------

def _area2(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _point_in_tri(p, a, b, c):
    d1 = _area2(a, b, p)
    d2 = _area2(b, c, p)
    d3 = _area2(c, a, p)
    has_neg = d1 < 0 or d2 < 0 or d3 < 0
    has_pos = d1 > 0 or d2 > 0 or d3 > 0
    return not (has_neg and has_pos)


def triangulate(poly):
    pts = list(poly)
    n = len(pts)
    if n < 3:
        return []
    area = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1]
               for i in range(n))
    if area < 0:
        pts.reverse()
    idx = list(range(len(pts)))
    tris = []
    guard = 0
    while len(idx) > 3 and guard < 200000:
        guard += 1
        m = len(idx)
        ear = False
        for k in range(m):
            i0, i1, i2 = idx[(k - 1) % m], idx[k], idx[(k + 1) % m]
            a, b, c = pts[i0], pts[i1], pts[i2]
            if _area2(a, b, c) <= 0:
                continue
            inside = False
            for j in idx:
                if j in (i0, i1, i2):
                    continue
                if _point_in_tri(pts[j], a, b, c):
                    inside = True
                    break
            if inside:
                continue
            tris.append((a, b, c))
            idx.pop(k)
            ear = True
            break
        if not ear:
            break
    if len(idx) == 3:
        tris.append((pts[idx[0]], pts[idx[1]], pts[idx[2]]))
    return tris


def extrude_polygon(poly_xy, thickness):
    tris = []
    for (a, b, c) in triangulate(poly_xy):
        tris.append([(a[0], a[1], thickness), (b[0], b[1], thickness), (c[0], c[1], thickness)])
        tris.append([(a[0], a[1], 0.0), (c[0], c[1], 0.0), (b[0], b[1], 0.0)])
    n = len(poly_xy)
    for i in range(n):
        a = poly_xy[i]
        b = poly_xy[(i + 1) % n]
        a0 = (a[0], a[1], 0.0)
        b0 = (b[0], b[1], 0.0)
        b1 = (b[0], b[1], thickness)
        a1 = (a[0], a[1], thickness)
        tris.append([a0, b0, b1])
        tris.append([a0, b1, a1])
    return tris


# ---------------------------------------------------------------------------
# Relevo por heightmap (placa com o objeto em relevo)
# ---------------------------------------------------------------------------

def build_relief_plaque(mask, depth, ppm, x_min, y_min, base_m, relief_m, grid_m,
                        invert=False, margin_m=0.004):
    """Monta uma placa retangular com o objeto em relevo a partir da profundidade.

    mask: bool (th, tw) na vista de cima; depth: float (th, tw) na vista de cima;
    ppm: pixels por metro; x_min/y_min: coordenada (m) do pixel (0,0) da vista de cima.
    """
    mask = np.asarray(mask, dtype=bool)
    depth = np.asarray(depth, dtype=np.float32)
    ys, xs = np.where(mask)
    if len(xs) < 10:
        raise ValueError("mascara vazia")

    x0 = float(xs.min()) / ppm + x_min - margin_m
    x1 = float(xs.max() + 1) / ppm + x_min + margin_m
    y0 = float(ys.min()) / ppm + y_min - margin_m
    y1 = float(ys.max() + 1) / ppm + y_min + margin_m

    nx = max(2, int(math.ceil((x1 - x0) / grid_m)) + 1)
    ny = max(2, int(math.ceil((y1 - y0) / grid_m)) + 1)
    Xs = np.linspace(x0, x1, nx)
    Ys = np.linspace(y0, y1, ny)

    dv = depth[mask]
    lo, hi = np.percentile(dv, [2, 98])
    span = (hi - lo) or 1.0
    h01 = np.clip((depth - lo) / span, 0.0, 1.0)
    if invert:
        h01 = 1.0 - h01

    th, tw = mask.shape
    H = np.zeros((ny, nx), dtype=np.float64)
    for j in range(ny):
        v = int(round((Ys[j] - y_min) * ppm))
        v = min(max(v, 0), th - 1)
        for i in range(nx):
            u = int(round((Xs[i] - x_min) * ppm))
            u = min(max(u, 0), tw - 1)
            if mask[v, u]:
                H[j, i] = float(h01[v, u]) * relief_m

    def top_vertex(i, j):
        return (float(Xs[i]), float(Ys[j]), float(base_m + H[j, i]))

    tris = []
    # topo (grade)
    for j in range(ny - 1):
        for i in range(nx - 1):
            a = top_vertex(i, j)
            b = top_vertex(i + 1, j)
            c = top_vertex(i + 1, j + 1)
            d = top_vertex(i, j + 1)
            tris.append([a, b, c])
            tris.append([a, c, d])

    # fundo (-z)
    b0 = (x0, y0, 0.0)
    b1 = (x1, y0, 0.0)
    b2 = (x1, y1, 0.0)
    b3 = (x0, y1, 0.0)
    tris.append([b0, b2, b1])
    tris.append([b0, b3, b2])

    # paredes (4 lados), da base (z=0) ate o topo (z=base_m nas bordas)
    t0 = (x0, y0, base_m)
    t1 = (x1, y0, base_m)
    t2 = (x1, y1, base_m)
    t3 = (x0, y1, base_m)

    def add_wall(a0v, b0v, atv, btv, out_dir):
        def nrm(t):
            p, q, r = t
            u = (q[0] - p[0], q[1] - p[1], q[2] - p[2])
            v = (r[0] - p[0], r[1] - p[1], r[2] - p[2])
            return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])

        t_a = [a0v, b0v, btv]
        t_b = [a0v, btv, atv]
        n = nrm(t_a)
        if n[0] * out_dir[0] + n[1] * out_dir[1] + n[2] * out_dir[2] < 0:
            t_a = [a0v, btv, b0v]
            t_b = [a0v, atv, btv]
        tris.append(t_a)
        tris.append(t_b)

    add_wall(b0, b1, t0, t1, (0, -1, 0))  # frente
    add_wall(b1, b2, t1, t2, (1, 0, 0))   # direita
    add_wall(b2, b3, t2, t3, (0, 1, 0))   # tras
    add_wall(b3, b0, t3, t0, (-1, 0, 0))  # esquerda

    bbox = (x0, y0, x1, y1)
    return tris, bbox


# ---------------------------------------------------------------------------
# STL binario
# ---------------------------------------------------------------------------

def write_binary_stl(path, tris):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"\0" * 80)
        f.write(struct.pack("<I", len(tris)))
        for a, b, c in tris:
            ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
            vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
            nx = uy * vz - uz * vy
            ny = uz * vx - ux * vz
            nz = ux * vy - uy * vx
            nl = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
            nx, ny, nz = nx / nl, ny / nl, nz / nl
            f.write(struct.pack(
                "<12fH", nx, ny, nz,
                a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2], 0,
            ))
