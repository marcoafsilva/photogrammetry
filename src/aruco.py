"""Funcoes compartilhadas de ArUco (geracao do tapete, deteccao e pose)."""

import json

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


def load_layout(board_mode, board_cfg, layout_path):
    """Retorna (board, nome_do_dicionario) conforme o modo configurado."""
    if board_mode == "layout":
        with open(layout_path) as f:
            layout = json.load(f)
        return build_board_from_layout(layout), layout["dictionary"]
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
