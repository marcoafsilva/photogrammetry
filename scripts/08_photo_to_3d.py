"""Foto unica -> objeto 3D via TripoSR (IA), com escala pelas tags ArUco.

Deteccao/pose/escala usam os mesmos modulos do 07 (auto-layout grid/anel/livre).
O TripoSR gera a malha 3D a partir da foto; a escala e ajustada pelo tamanho
real do objeto medido na vista de cima (plano das tags).

Uso:
  python scripts/08_photo_to_3d.py foto.jpg --out output/model.stl
"""

import argparse
import json
import math
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from src.aruco import load_layout, make_detector, detect_layout_auto, build_board_from_layout


def focal_from_homography(H, cx, cy):
    a1, b1, c1 = H[0, 0], H[1, 0], H[2, 0]
    a2, b2, c2 = H[0, 1], H[1, 1], H[2, 1]
    est = []
    den_o = c1 * c2
    if abs(den_o) > 1e-12:
        num_o = -((a1 - cx * c1) * (a2 - cx * c2) + (b1 - cy * c1) * (b2 - cy * c2))
        if num_o / den_o > 0:
            est.append(math.sqrt(num_o / den_o))
    den_n = c1 * c1 - c2 * c2
    if abs(den_n) > 1e-12:
        num_n = ((a2 - cx * c2) ** 2 + (b2 - cy * c2) ** 2
                 - (a1 - cx * c1) ** 2 - (b1 - cy * c1) ** 2)
        if num_n / den_n > 0:
            est.append(math.sqrt(num_n / den_n))
    return float(sum(est) / len(est)) if est else None


def clean_mask(mask_bool):
    fg = mask_bool.astype(np.uint8) * 255
    k = np.ones((5, 5), np.uint8)
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, k)
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, k)
    contours, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    c = max(contours, key=cv2.contourArea)
    clean = np.zeros_like(fg)
    cv2.drawContours(clean, [c], -1, 255, -1)
    return clean > 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--board-mode", choices=["grid", "layout"], default=config.BOARD_MODE)
    ap.add_argument("--layout-path", default=config.LAYOUT_PATH)
    ap.add_argument("--out", default="output/model.stl")
    ap.add_argument("--no-auto-layout", action="store_true")
    ap.add_argument("--resolution", type=int, default=256)
    args = ap.parse_args()

    from src.ai import ai_available, segment_sam
    from src.ai3d import triposr_available, image_to_mesh

    if not triposr_available():
        print("TripoSR (tsr) nao disponivel.")
        sys.exit(2)

    img = cv2.imread(args.image)
    if img is None:
        print(f"Nao consegui ler a imagem: {args.image}")
        sys.exit(1)
    H_img, W_img = img.shape[:2]

    board, dict_name = load_layout(args.board_mode, config.BOARD, args.layout_path)
    det = make_detector({"dictionary": dict_name})
    print("STEP:Detectando tags ArUco", flush=True)
    corners, ids, _ = det.detectMarkers(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    if ids is None or len(ids) < 4:
        print("Preciso de pelo menos 4 tags detectadas.")
        sys.exit(1)
    print(f"Tags detectadas: {len(ids)}")
    if not args.no_auto_layout:
        try:
            auto_layout, info = detect_layout_auto(
                corners, ids, config.BOARD["marker_length_m"], dict_name,
                image_size=(W_img, H_img))
            if auto_layout is not None:
                board = build_board_from_layout(auto_layout)
                print(f"Layout: auto {info.get('type')}", flush=True)
        except Exception as e:
            print(f"AVISO: auto-layout falhou: {e}")

    obj_pts, img_pts = board.matchImagePoints([np.float32(c) for c in corners], ids)
    if obj_pts is None or len(obj_pts) < 4:
        print("Nao consegui casar os pontos das tags.")
        sys.exit(1)
    obj_xy = obj_pts.reshape(-1, 3)[:, :2].astype(np.float32)
    img_xy = img_pts.reshape(-1, 2).astype(np.float32)
    Hmat, _ = cv2.findHomography(obj_xy, img_xy)
    if Hmat is None:
        print("Nao consegui calcular a homografia.")
        sys.exit(1)

    print("STEP:Estimando pose e escala", flush=True)
    f = focal_from_homography(Hmat, W_img / 2.0, H_img / 2.0)
    if f is None or not (0.2 * max(W_img, H_img) < f < 5 * max(W_img, H_img)):
        f = 1.2 * max(W_img, H_img)
    K = np.array([[f, 0, W_img / 2.0], [0, f, H_img / 2.0], [0, 0, 1]], dtype=np.float64)
    dist = np.zeros((5, 1))
    ok, rvec, tvec = cv2.solvePnP(obj_pts, img_pts, K, dist)
    if not ok:
        print("solvePnP falhou.")
        sys.exit(1)

    print("STEP:Retificando imagem", flush=True)
    all_obj = obj_pts.reshape(-1, 3)
    xmin = float(all_obj[:, 0].min()) - 0.02
    xmax = float(all_obj[:, 0].max()) + 0.02
    ymin = float(all_obj[:, 1].min()) - 0.02
    ymax = float(all_obj[:, 1].max()) + 0.02
    ppm = 2000.0
    tw = int(math.ceil((xmax - xmin) * ppm))
    th = int(math.ceil((ymax - ymin) * ppm))
    A = np.array([[1.0 / ppm, 0, xmin], [0, 1.0 / ppm, ymin], [0, 0, 1]], dtype=np.float64)
    M_img2td = np.linalg.inv(Hmat @ A)
    topdown = cv2.warpPerspective(img, M_img2td, (tw, th))

    centers_xy = all_obj.reshape(-1, 4, 3).mean(axis=1)[:, :2]
    cu = (centers_xy[:, 0] - xmin) * ppm
    cvv = (centers_xy[:, 1] - ymin) * ppm
    bx0, bx1 = float(cu.min()), float(cu.max())
    by0, by1 = float(cvv.min()), float(cvv.max())
    shrink = 0.22 * min(bx1 - bx0, by1 - by0)
    rect = (max(0, int(round(bx0 + shrink))), max(0, int(round(by0 + shrink))),
            max(1, int(round((bx1 - bx0) - 2 * shrink))),
            max(1, int(round((by1 - by0) - 2 * shrink))))

    print("STEP:Segmentando objeto", flush=True)
    mask_bool = None
    seg_mode = "GrabCut"
    if ai_available():
        try:
            box = (rect[0], rect[1], rect[0] + rect[2], rect[1] + rect[3])
            mask_bool = segment_sam(topdown, box)
            seg_mode = "SAM"
        except Exception as e:
            print(f"AVISO: SAM falhou ({e}); usando GrabCut.")
    if mask_bool is None:
        m = np.zeros((th, tw), dtype=np.uint8)
        bgd = np.zeros((1, 65), dtype=np.float64)
        fgd = np.zeros((1, 65), dtype=np.float64)
        try:
            cv2.grabCut(topdown, m, rect, bgd, fgd, 5, cv2.GC_INIT_WITH_RECT)
            mask_bool = (m == cv2.GC_FGD) | (m == cv2.GC_PR_FGD)
        except cv2.error:
            mask_bool = np.zeros((th, tw), dtype=bool)
            mask_bool[rect[1]:rect[1] + rect[3], rect[0]:rect[0] + rect[2]] = True
    clean = clean_mask(mask_bool)
    if clean is None:
        print("Nao encontrei o objeto.")
        sys.exit(1)
    ys, xs = np.where(clean)
    w_m = (xs.max() - xs.min()) / ppm
    h_m = (ys.max() - ys.min()) / ppm
    size_m = max(w_m, h_m)
    print(f"Segmentacao: {seg_mode} | bbox {w_m*1000:.1f} x {h_m*1000:.1f} mm")

    # mascara do objeto de volta na imagem original (sem precisar de rembg)
    M_td2img = np.linalg.inv(M_img2td)
    mask_u8 = (clean.astype(np.uint8) * 255)
    mask_orig = cv2.warpPerspective(mask_u8, M_td2img, (W_img, H_img)) > 127

    print("STEP:Gerando modelo 3D", flush=True)
    mesh = image_to_mesh(args.image, mask=mask_orig, resolution=args.resolution)
    if isinstance(mesh, (list, tuple)):
        mesh = mesh[0]
    extent = mesh.extents
    horiz = max(float(extent[0]), float(extent[1]))
    if horiz <= 1e-9 or size_m <= 1e-6:
        print("Nao consegui determinar a escala.")
        sys.exit(1)
    scale = size_m / horiz
    mesh.apply_scale(scale)
    bounds = mesh.bounds
    c = bounds.mean(axis=0)
    mesh.apply_translation([-c[0], -c[1], -bounds[0][2]])
    print(f"Escala aplicada: {scale:.4f} (objeto ~{size_m*1000:.1f} mm)")

    print("STEP:Exportando STL", flush=True)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    mesh.export(args.out)
    print(f"Modelo 3D (TripoSR) salvo em {args.out} ({len(mesh.faces)} faces)")


if __name__ == "__main__":
    main()
