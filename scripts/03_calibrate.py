"""Calibra a camera usando o tapete de ArUco.

Detecta o tapete em varios frames, junta os cantos dos marcadores vistos em
comum e roda a calibracao (cv2.calibrateCamera). O resultado (matriz da
camera + distorcao) e salvo em output/camera.json.

Para calibrar, use frames onde o tapete aparece inteiro (sem o objeto por
cima). O ideal e gravar uns segundos so do tapete vazio, movendo o celular
em varios angulos.
"""

import argparse
import glob
import json
import os
import sys
from collections import Counter

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from src.aruco import load_layout, make_detector, detect_layout_auto, build_board_from_layout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames-dir", default=config.PATHS["frames"])
    ap.add_argument("--min-markers", type=int, default=6,
                    help="minimo de marcadores por frame para aproveitar o frame")
    ap.add_argument("--board-mode", choices=["grid", "layout"], default=config.BOARD_MODE)
    ap.add_argument("--layout-path", default=config.LAYOUT_PATH)
    ap.add_argument("--no-auto-layout", action="store_true")
    args = ap.parse_args()

    frames = sorted(glob.glob(os.path.join(args.frames_dir, "*.jpg"))) + \
             sorted(glob.glob(os.path.join(args.frames_dir, "*.png")))
    if not frames:
        print(f"Nenhum frame em {args.frames_dir}. Rode o script 02 antes.")
        sys.exit(1)

    board, dict_name = load_layout(args.board_mode, config.BOARD, args.layout_path)
    det = make_detector({"dictionary": dict_name})

    per_frame = []
    image_size = None
    for f in frames:
        img = cv2.imread(f)
        if img is None:
            continue
        corners, ids, _ = det.detectMarkers(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
        if ids is None or len(ids) < args.min_markers:
            continue
        order = np.argsort(ids.ravel())
        per_frame.append((ids[order], [corners[i] for i in order]))
        image_size = (img.shape[1], img.shape[0])

    if len(per_frame) < 5:
        print(f"So {len(per_frame)} frames com tapete suficiente. Preciso de pelo menos 5.")
        print("Dica: filme o tapete vazio de varios angulos, bem iluminado e em foco.")
        sys.exit(1)

    if not args.no_auto_layout:
        ids0, corners0 = per_frame[0]
        try:
            auto_layout, info = detect_layout_auto(
                corners0, ids0, config.BOARD["marker_length_m"], dict_name,
                image_size=image_size)
            if auto_layout is not None:
                board = build_board_from_layout(auto_layout)
                print(f"Layout: auto {info.get('type')}")
        except Exception as e:
            print(f"AVISO: auto-layout falhou: {e}")

    common = set(per_frame[0][0].ravel().tolist())
    for ids, _ in per_frame[1:]:
        common &= set(ids.ravel().tolist())
    common = sorted(common)
    if len(common) < args.min_markers:
        counts = Counter()
        for ids, _ in per_frame:
            counts.update(ids.ravel().tolist())
        threshold = int(len(per_frame) * 0.6)
        common = sorted(i for i, n in counts.items() if n >= threshold)

    if len(common) < 4:
        print("Marcadores em comum entre frames insuficientes.")
        sys.exit(1)

    all_obj, all_img = [], []
    for ids, corners in per_frame:
        ids = ids.ravel().tolist()
        keep = [k for k, mid in enumerate(ids) if mid in common]
        if len(keep) < 4:
            continue
        sub_ids = np.array([[ids[k]] for k in keep])
        sub_corners = [corners[k] for k in keep]
        obj_pts, img_pts = board.matchImagePoints(sub_corners, sub_ids)
        if obj_pts is None:
            continue
        all_obj.append(obj_pts)
        all_img.append(img_pts)

    if len(all_obj) < 5:
        print("Poucos frames com pontos em comum para calibrar.")
        sys.exit(1)

    ret, K, dist, rvecs, tvecs = cv2.calibrateCamera(
        all_obj, all_img, image_size, None, None
    )

    out = {
        "camera_matrix": K.tolist(),
        "dist_coeffs": dist.tolist(),
        "image_width": image_size[0],
        "image_height": image_size[1],
        "frames_used": len(all_obj),
        "markers_in_common": len(common),
        "reprojection_error": float(ret),
    }
    os.makedirs(os.path.dirname(config.PATHS["camera_json"]), exist_ok=True)
    with open(config.PATHS["camera_json"], "w") as f:
        json.dump(out, f, indent=2)

    fx, fy = K[0, 0], K[1, 1]
    cx, cy = K[0, 2], K[1, 2]
    print(f"Calibracao salva em {config.PATHS['camera_json']}")
    print(f"Frames usados: {len(all_obj)}  |  marcadores em comum: {len(common)}")
    print(f"Focal: fx={fx:.1f} fy={fy:.1f}  centro: cx={cx:.1f} cy={cy:.1f}")
    print(f"Erro de reprojecao: {ret:.3f} px")


if __name__ == "__main__":
    main()
