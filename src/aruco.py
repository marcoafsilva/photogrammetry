"""Funcoes compartilhadas de ArUco (geracao do tapete, deteccao e pose)."""

import json
import math

import numpy as np
import cv2

DICT_NAMES = {
    "DICT_4X4_50": cv2.aruco.DICT_4X4_50,
    "DICT_4X4_100": cv2.aruco.DICT_4X4_100,
    "DICT_4X4_250": cv2.aruco.DICT_4X4_250,
    "DICT_5X5_50": cv2.aruco.DICT_5X5_50,
    "DICT_5X5_100": cv2.aruco.DICT_5X5_100,
    "DICT_5X5_250": cv2.aruco.DICT_5X5_250,
    "DICT_6X6_50": cv2.aruco.DICT_6X6_50,
    "DICT_6X6_100": cv2.aruco.DICT_6X6_100,
    "DICT_6X6_250": cv2.aruco.DICT_6X6_250,
    "DICT_7X7_50": cv2.aruco.DICT_7X7_50,
    "DICT_7X7_100": cv2.aruco.DICT_7X7_100,
    "DICT_7X7_250": cv2.aruco.DICT_7X7_250,
}


def get_dictionary(name):
    return cv2.aruco.getPredefinedDictionary(DICT_NAMES[name])


def make_board(cfg):
    d = get_dictionary(cfg["dictionary"])
    return cv2.aruco.GridBoard(
        (int(cfg["markers_x"]), int(cfg["markers_y"])),
        float(cfg["marker_length_m"]),
        float(cfg["marker_separation_m"]),
        d,
    )


def make_detector(cfg):
    d = get_dictionary(cfg["dictionary"])
    params = cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    return cv2.aruco.ArucoDetector(d, params)


def board_total_markers(cfg):
    return int(cfg["markers_x"]) * int(cfg["markers_y"])


def board_size_m(cfg):
    w = cfg["markers_x"] * cfg["marker_length_m"] + (cfg["markers_x"] - 1) * cfg["marker_separation_m"]
    h = cfg["markers_y"] * cfg["marker_length_m"] + (cfg["markers_y"] - 1) * cfg["marker_separation_m"]
    return float(w), float(h)


def draw_marker(dictionary, marker_id, side_px, border_bits=1):
    if hasattr(cv2.aruco, "generateImageMarker"):
        return cv2.aruco.generateImageMarker(dictionary, marker_id, side_px, border_bits)
    return cv2.aruco.drawMarker(dictionary, marker_id, side_px, border_bits)


def detect_markers(det, image):
    gray = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    corners, ids, _ = det.detectMarkers(gray)
    return corners, ids


def estimate_board_pose(board, corners, ids, camera_matrix, dist_coeffs, min_markers=4):
    if ids is None or len(ids) < min_markers:
        return None, None, None, None
    corners = [np.float32(c) for c in corners]
    obj_pts, img_pts = board.matchImagePoints(corners, ids)
    if obj_pts is None or len(obj_pts) < min_markers:
        return None, None, None, None
    ok, rvec, tvec = cv2.solvePnP(obj_pts, img_pts, camera_matrix, dist_coeffs)
    if not ok:
        return None, None, None, None
    return obj_pts, img_pts, rvec, tvec


def rvec_tvec_to_camera_center(rvec, tvec):
    R, _ = cv2.Rodrigues(rvec)
    return (-R.T @ tvec).ravel()


# ---------------------------------------------------------------------------
# Layout livre (tags em posicoes arbitrarias)
# ---------------------------------------------------------------------------

def marker_object_points(cx, cy, marker_length, angle_deg=0.0):
    """Cantos 3D de um marcador com centro (cx, cy) no plano z=0.

    Ordem dos cantos: [topo-esquerda, topo-direita, baixo-direita, baixo-esquerda]
    (a mesma ordem canonica retornada pelo detector), eixo y para baixo.
    """
    half = marker_length / 2.0
    theta = np.deg2rad(angle_deg)
    c, s = np.cos(theta), np.sin(theta)
    rot = np.array([[c, -s], [s, c]], dtype=np.float32)
    offsets = np.array(
        [[-half, -half], [half, -half], [half, half], [-half, half]],
        dtype=np.float32,
    )
    corners = (rot @ offsets.T).T + np.array([cx, cy], dtype=np.float32)
    return np.hstack([corners, np.zeros((4, 1), dtype=np.float32)])


def build_board_from_layout(layout):
    """Monta um cv2.aruco.Board a partir de um dicionario de layout."""
    d = get_dictionary(layout["dictionary"])
    ml = float(layout["marker_length_m"])
    obj_points = []
    ids = []
    for tag in layout["tags"]:
        obj_points.append(marker_object_points(
            float(tag["x"]), float(tag["y"]), ml, float(tag.get("angle_deg", 0.0)),
        ))
        ids.append(int(tag["id"]))
    return cv2.aruco.Board(
        np.array(obj_points, dtype=np.float32), d, np.array(ids, dtype=np.int32)
    )


def infer_grid_layout(corners, ids, marker_length_m, dictionary="DICT_4X4_50",
                      max_cols=12, max_err_ratio=0.15):
    """Tenta inferir um layout de grid (ids 0..N-1, row-major) a partir das tags.

    Retorna (layout_dict, info) ou (None, None) se nao parecer um grid regular.
    Usado para reconhecer automaticamente um tapete impresso sem layout.json.
    """
    ids_flat = np.asarray(ids).ravel()
    if ids_flat.size < 4:
        return None, None
    if any(int(x) < 0 for x in ids_flat):
        return None, None
    n_markers = int(ids_flat.max()) + 1
    det = {int(mid): np.asarray(c, np.float32).reshape(4, 2)
           for mid, c in zip(ids_flat, corners)}

    sides = [float(np.linalg.norm(q[0] - q[1])) for q in det.values()]
    med_side = float(np.median(sides)) if sides else 0.0
    if med_side <= 1.0:
        return None, None

    def fit(cols, rows, transposed, r):
        P, I = [], []
        for mid, q in det.items():
            if transposed:
                j = mid % rows
                i = mid // rows
            else:
                i = mid % cols
                j = mid // cols
            P += [(i * r, j * r), (i * r + 1.0, j * r),
                  (i * r + 1.0, j * r + 1.0), (i * r, j * r + 1.0)]
            I += [tuple(p) for p in q]
        P = np.array(P, np.float32)
        I = np.array(I, np.float32)
        H, _ = cv2.findHomography(P, I)
        if H is None:
            return None, None
        Ph = cv2.perspectiveTransform(P.reshape(-1, 1, 2), H).reshape(-1, 2)
        err = float(np.sqrt(np.mean((Ph - I) ** 2)))
        return err, H

    best = None
    candidates = []
    for cols in range(2, max_cols + 1):
        if n_markers % cols != 0:
            continue
        candidates.append((cols, n_markers // cols))
    for cols, rows in candidates:
        for transposed in (False, True):
            for r in np.linspace(1.05, 3.0, 40):
                err, _ = fit(cols, rows, transposed, float(r))
                if err is None:
                    continue
                if best is None or err < best["err"]:
                    best = {"err": err, "cols": cols, "rows": rows,
                            "transposed": transposed, "r": float(r)}

    if best is None:
        return None, None

    # refina o pitch em volta do melhor
    lo = max(1.02, best["r"] - 0.08)
    hi = best["r"] + 0.08
    for r in np.linspace(lo, hi, 33):
        err, _ = fit(best["cols"], best["rows"], best["transposed"], float(r))
        if err is not None and err < best["err"]:
            best["err"] = err
            best["r"] = float(r)

    if best["err"] > max_err_ratio * med_side:
        return None, None

    cols, rows, r = best["cols"], best["rows"], best["r"]
    ml = float(marker_length_m)
    tags = []
    for k in range(n_markers):
        if best["transposed"]:
            j = k % rows
            i = k // rows
        else:
            i = k % cols
            j = k // cols
        tags.append({
            "id": k,
            "x": round((i * r + 0.5) * ml, 6),
            "y": round((j * r + 0.5) * ml, 6),
            "angle_deg": 0.0,
        })
    layout = {"dictionary": dictionary, "marker_length_m": ml, "tags": tags}
    info = {"type": "grid", "cols": cols, "rows": rows, "pitch_ratio": r,
            "transposed": best["transposed"], "err_px": best["err"],
            "markers": n_markers}
    return layout, info


def _marker_corners_units(cx, cy, angle_rad=0.0, half=0.5):
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    offs = [(-half, -half), (half, -half), (half, half), (-half, half)]
    return [(cx + c * dx - s * dy, cy + s * dx + c * dy) for dx, dy in offs]


def infer_ring_layout(corners, ids, marker_length_m, dictionary="DICT_4X4_50",
                      max_err_ratio=0.15):
    """Infere um layout de anel (ids 0..N-1 em circulo) a partir das tags."""
    ids_flat = np.asarray(ids).ravel()
    if ids_flat.size < 5 or any(int(x) < 0 for x in ids_flat):
        return None, None
    n = int(ids_flat.max()) + 1
    if n < 5:
        return None, None
    det = {int(mid): np.asarray(c, np.float32).reshape(4, 2)
           for mid, c in zip(ids_flat, corners)}
    sides = [float(np.linalg.norm(q[0] - q[1])) for q in det.values()]
    med = float(np.median(sides)) if sides else 0.0
    if med <= 1.0:
        return None, None

    def fit(R, direction):
        P, I = [], []
        for mid, q in det.items():
            th = direction * 2.0 * math.pi * mid / n
            cx, cy = R * math.cos(th), R * math.sin(th)
            P += _marker_corners_units(cx, cy, 0.0)
            I += [tuple(p) for p in q]
        P = np.array(P, np.float32)
        I = np.array(I, np.float32)
        H, _ = cv2.findHomography(P, I)
        if H is None:
            return None
        Ph = cv2.perspectiveTransform(P.reshape(-1, 1, 2), H).reshape(-1, 2)
        return float(np.sqrt(np.mean((Ph - I) ** 2)))

    best = None
    for direction in (1, -1):
        for R in np.linspace(1.0, 20.0, 120):
            e = fit(float(R), direction)
            if e is None:
                continue
            if best is None or e < best["err"]:
                best = {"err": e, "R": float(R), "dir": direction}
    if best is None:
        return None, None
    for R in np.linspace(max(0.6, best["R"] - 0.25), best["R"] + 0.25, 49):
        e = fit(float(R), best["dir"])
        if e is not None and e < best["err"]:
            best["err"] = e
            best["R"] = float(R)
    if best["err"] > max_err_ratio * med:
        return None, None

    ml = float(marker_length_m)
    tags = []
    for k in range(n):
        th = best["dir"] * 2.0 * math.pi * k / n
        tags.append({
            "id": k,
            "x": round(best["R"] * math.cos(th) * ml, 6),
            "y": round(best["R"] * math.sin(th) * ml, 6),
            "angle_deg": 0.0,
        })
    layout = {"dictionary": dictionary, "marker_length_m": ml, "tags": tags}
    info = {"type": "ring", "count": n, "radius_m": round(best["R"] * ml, 4),
            "direction": best["dir"], "err_px": best["err"]}
    return layout, info


def infer_arbitrary_layout(corners, ids, marker_length_m, image_size,
                           dictionary="DICT_4X4_50", focal_px=None,
                           max_plane_ratio=0.12):
    """Layout livre (posicoes/rotacoes arbitrarias) via pose de cada tag.

    Cada quadrado ArUco (tamanho conhecido) da sua pose; os centros das tags
    devem ser coplanares. Se focal_px nao for dado, estima o foco minimizando
    o residuo de coplanaridade.
    """
    if image_size is None:
        return None, None
    ids_flat = np.asarray(ids).ravel()
    if ids_flat.size < 4 or any(int(x) < 0 for x in ids_flat):
        return None, None
    det = [(int(mid), np.asarray(c, np.float32).reshape(4, 2))
           for mid, c in zip(ids_flat, corners)]
    ml = float(marker_length_m)
    h = ml / 2.0
    obj = np.array([[-h, -h, 0], [h, -h, 0], [h, h, 0], [-h, h, 0]], np.float64)
    W, Himg = image_size
    cx, cy = W / 2.0, Himg / 2.0

    def marker_pose(q, K, dist):
        img_pts = q.reshape(4, 1, 2).astype(np.float64)
        sols = []
        try:
            ok, rv, tv = cv2.solvePnP(obj, img_pts, K, dist, flags=cv2.SOLVEPNP_ITERATIVE)
            if ok:
                sols.append((rv, tv))
        except cv2.error:
            pass
        try:
            _, rvecs, tvecs, _ = cv2.solvePnPGeneric(
                obj, img_pts, K, dist, flags=cv2.SOLVEPNP_IPPE)
            sols += list(zip(rvecs, tvecs))
        except cv2.error:
            pass
        for rv, tv in sols:
            tv = tv.reshape(3)
            if tv[2] <= 1e-6:
                continue
            R, _ = cv2.Rodrigues(rv)
            if np.dot(R[:, 2], tv) >= 0:  # normal deve apontar para a camera
                continue
            return R, tv
        return None

    def evaluate(f):
        K = np.array([[f, 0, cx], [0, f, cy], [0, 0, 1]], np.float64)
        dist = np.zeros((5, 1))
        centers, frames = [], []
        for mid, q in det:
            r = marker_pose(q, K, dist)
            if r is None:
                return None
            R, tv = r
            centers.append(tv)
            frames.append((mid, R, tv))
        C = np.array(centers)
        centroid = C.mean(axis=0)
        _, _, Vt = np.linalg.svd(C - centroid)
        normal = Vt[-1]
        residual = float(np.sqrt(np.mean(((C - centroid) @ normal) ** 2)))
        return residual, normal, centroid, frames

    if focal_px:
        best_f = float(focal_px)
    else:
        minf = 0.4 * max(W, Himg)
        maxf = 6.0 * max(W, Himg)
        best_f = None
        best_res = None
        for f in np.geomspace(minf, maxf, 55):
            r = evaluate(float(f))
            if r is None:
                continue
            if best_res is None or r[0] < best_res:
                best_res = r[0]
                best_f = float(f)
        if best_f is None:
            return None, None
        lo = max(minf, best_f / 1.15)
        hi = min(maxf, best_f * 1.15)
        for f in np.linspace(lo, hi, 41):
            r = evaluate(float(f))
            if r is not None and r[0] < best_res:
                best_res = r[0]
                best_f = float(f)

    res = evaluate(best_f)
    if res is None:
        return None, None
    residual, normal, centroid, frames = res
    if residual > max_plane_ratio * ml:
        return None, None

    if np.dot(normal, centroid) > 0:
        normal = -normal
    tmp = np.array([1.0, 0.0, 0.0])
    if abs(np.dot(tmp, normal)) > 0.9:
        tmp = np.array([0.0, 1.0, 0.0])
    u = tmp - np.dot(tmp, normal) * normal
    u /= np.linalg.norm(u)
    v = np.cross(normal, u)

    tags = []
    for mid, R, tv in frames:
        p = tv - centroid
        x = float(np.dot(p, u))
        y = float(np.dot(p, v))
        xm = R[:, 0]
        angle = math.degrees(math.atan2(float(np.dot(xm, v)), float(np.dot(xm, u))))
        tags.append({"id": int(mid), "x": round(x, 6), "y": round(y, 6),
                     "angle_deg": round(angle, 3)})
    tags.sort(key=lambda t: t["id"])
    layout = {"dictionary": dictionary, "marker_length_m": ml, "tags": tags}
    info = {"type": "arbitrary", "count": len(tags), "focal_px": round(best_f, 1),
            "plane_residual_mm": round(residual * 1000.0, 3)}
    return layout, info


def detect_layout_auto(corners, ids, marker_length_m, dictionary="DICT_4X4_50",
                       image_size=None, focal_px=None):
    """Tenta descobrir o layout sozinho: grid -> anel -> livre.

    Retorna (layout_dict, info) ou (None, None).
    """
    for fn in (
        lambda: infer_grid_layout(corners, ids, marker_length_m, dictionary),
        lambda: infer_ring_layout(corners, ids, marker_length_m, dictionary),
        lambda: infer_arbitrary_layout(corners, ids, marker_length_m, image_size,
                                       dictionary, focal_px=focal_px),
    ):
        try:
            layout, info = fn()
        except Exception:
            layout, info = None, None
        if layout is not None:
            return layout, info
    return None, None


def load_layout(board_mode, board_cfg, layout_path):
    """Retorna (board, nome_do_dicionario) conforme o modo configurado."""
    if board_mode == "layout":
        try:
            with open(layout_path) as f:
                layout = json.load(f)
            return build_board_from_layout(layout), layout["dictionary"]
        except FileNotFoundError:
            print(
                f"AVISO: layout '{layout_path}' nao encontrado; "
                "usando deteccao automatica (grid/anel/livre)."
            )
    return make_board(board_cfg), board_cfg["dictionary"]


def board_marker_count(board):
    return int(len(board.getIds()))


def mask_markers_in_image(image, board, rvec, tvec, camera_matrix, dist_coeffs, dilate_px=30):
    """Pinta de preto a regiao de cada marcador projetado na imagem."""
    obj = np.asarray(board.getObjPoints(), dtype=np.float32).reshape(-1, 3)
    pts, _ = cv2.projectPoints(obj, rvec, tvec, camera_matrix, dist_coeffs)
    pts = pts.reshape(-1, 4, 2)
    mask = np.zeros(image.shape[:2], dtype=np.uint8)
    for quad in pts:
        cv2.fillPoly(mask, [np.int32(quad)], 255)
    if dilate_px > 0:
        mask = cv2.dilate(mask, np.ones((dilate_px, dilate_px), np.uint8))
    masked = image.copy()
    masked[mask > 0] = 0
    return masked


def mask_detected_markers(image, corners, dilate_px=30):
    """Pinta de preto apenas os marcadores detectados neste frame (pelos cantos)."""
    mask = np.zeros(image.shape[:2], dtype=np.uint8)
    for c in corners:
        quad = np.asarray(c, dtype=np.float32).reshape(4, 2)
        cv2.fillPoly(mask, [np.int32(quad)], 255)
    if dilate_px > 0:
        mask = cv2.dilate(mask, np.ones((dilate_px, dilate_px), np.uint8))
    masked = image.copy()
    masked[mask > 0] = 0
    return masked
