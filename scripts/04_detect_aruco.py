"""Detecta o tapete de ArUco em cada frame, estima a pose da camera e
gera frames com o tapete mascarado (preto) para a reconstrucao.

Saidas:
  output/poses.json          -> pose (rvec/tvec) por frame, em METROS
  output/frames_masked/      -> frames com o tapete removido

A pose em metros vem do tamanho fisico dos marcadores definido em config.py.
"""

import argparse
import glob
import json
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from src.aruco import (
    load_layout,
    make_detector,
    estimate_board_pose,
    rvec_tvec_to_camera_center,
    mask_detected_markers,
    detect_layout_auto,
    build_board_from_layout,
)


def load_camera():
    with open(config.PATHS["camera_json"]) as f:
        data = json.load(f)
    K = np.array(data["camera_matrix"])
    dist = np.array(data["dist_coeffs"])
    return K, dist


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames-dir", default=config.PATHS["frames"])
    ap.add_argument("--no-mask", action="store_true", help="nao gerar frames mascarados")
    ap.add_argument("--board-mode", choices=["grid", "layout"], default=config.BOARD_MODE)
    ap.add_argument("--layout-path", default=config.LAYOUT_PATH)
    ap.add_argument("--no-auto-layout", action="store_true")
    args = ap.parse_args()

    frames = sorted(glob.glob(os.path.join(args.frames_dir, "*.jpg"))) + \
             sorted(glob.glob(os.path.join(args.frames_dir, "*.png")))
    if not frames:
        print(f"Nenhum frame em {args.frames_dir}.")
        sys.exit(1)
    if not os.path.exists(config.PATHS["camera_json"]):
        print("Falta camera.json. Rode o script 03 (calibracao) antes.")
        sys.exit(1)

    K, dist = load_camera()
    board, dict_name = load_layout(args.board_mode, config.BOARD, args.layout_path)
    det = make_detector({"dictionary": dict_name})
    det_cfg = config.DETECTION

    out_dir = config.PATHS["frames_masked"]
    os.makedirs(out_dir, exist_ok=True)

    poses = {}
    n_pose = 0
    n_mask = 0
    auto_decided = args.no_auto_layout

    for f in frames:
        img = cv2.imread(f)
        if img is None:
            continue
        name = os.path.basename(f)

        corners, ids, _ = det.detectMarkers(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))

        if not auto_decided and ids is not None and len(ids) >= det_cfg["min_markers_pose"]:
            auto_decided = True
            try:
                auto_layout, info = detect_layout_auto(
                    corners, ids, config.BOARD["marker_length_m"], dict_name,
                    image_size=(img.shape[1], img.shape[0]))
                if auto_layout is not None:
                    board = build_board_from_layout(auto_layout)
                    print(f"Layout: auto {info.get('type')}", flush=True)
            except Exception as e:
                print(f"AVISO: auto-layout falhou: {e}", flush=True)

        obj_pts, img_pts, rvec, tvec = estimate_board_pose(
            board, corners, ids, K, dist, min_markers=det_cfg["min_markers_pose"]
        )

        if rvec is None:
            continue

        center = rvec_tvec_to_camera_center(rvec, tvec)
        poses[name] = {
            "rvec": rvec.ravel().tolist(),
            "tvec": tvec.ravel().tolist(),
            "center_m": center.tolist(),
            "n_markers": int(len(ids)),
        }
        n_pose += 1

        if not args.no_mask:
            masked = mask_detected_markers(
                img, corners, dilate_px=det_cfg["mask_dilate_px"]
            )
            cv2.imwrite(os.path.join(out_dir, name), masked)
            n_mask += 1

    os.makedirs(os.path.dirname(config.PATHS["poses_json"]), exist_ok=True)
    with open(config.PATHS["poses_json"], "w") as f:
        json.dump(poses, f, indent=2)

    print(f"Pose estimada em {n_pose}/{len(frames)} frames -> {config.PATHS['poses_json']}")
    print(f"Frames mascarados: {n_mask} -> {out_dir}")
    if n_pose < 20:
        print("AVISO: menos de 20 frames com pose. Para uma boa reconstrucao, grave o")
        print("       objeto por mais tempo (mais frames) com boa iluminacao e foco.")


if __name__ == "__main__":
    main()
