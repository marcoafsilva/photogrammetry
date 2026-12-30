"""Relevo 2.5D a partir de UMA foto com tags ArUco.

Recebe uma unica foto com as tags (grade ou layout livre), estima pose/escala,
retifica para a vista de cima (escala metrica), segmenta o objeto e gera um STL.

Modos (automaticos):
  - Segmentacao: SAM (IA) se disponivel; senao GrabCut.
  - Relevo: profundidade (Depth Anything) se disponivel -> placa com relevo;
            senao extrusao plana do contorno.

Use --no-ai para forcar o modo classico; --flat para forcar relevo plano.

Uso:
  python scripts/07_photo_relief.py foto.jpg
  python scripts/07_photo_relief.py foto.jpg --board-mode layout \
      --layout-path test_data/layout_ring9.json --thickness-mm 3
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
from src.relief import extrude_polygon, build_relief_plaque, write_binary_stl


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
    if not est:
        return None
    return float(sum(est) / len(est))


def clean_mask(mask_bool):
    fg = mask_bool.astype(np.uint8) * 255
    k = np.ones((5, 5), np.uint8)
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, k)
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, k)
    contours, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None, None
    contour = max(contours, key=cv2.contourArea)
    clean = np.zeros_like(fg)
    cv2.drawContours(clean, [contour], -1, 255, -1)
    return clean > 0, contour


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--board-mode", choices=["grid", "layout"], default=config.BOARD_MODE)
    ap.add_argument("--layout-path", default=config.LAYOUT_PATH)
    ap.add_argument("--camera", default=None, help="camera.json (intrinsecos)")
    ap.add_argument("--focal-px", type=float, default=None)
    ap.add_argument("--thickness-mm", type=float, default=3.0)
    ap.add_argument("--ppm", type=float, default=2.0, help="pixels por mm na vista de cima")
    ap.add_argument("--out", default="output/relief.stl")
    ap.add_argument("--debug-dir", default="output")
    ap.add_argument("--no-ai", action="store_true", help="nao usar SAM/Depth (modo classico)")
    ap.add_argument("--no-auto-layout", action="store_true",
                    help="nao tentar inferir o layout do grid automaticamente")
    ap.add_argument("--flat", action="store_true", help="forcar relevo plano (extrusao)")
    ap.add_argument("--relief-height-mm", type=float, default=8.0)
    ap.add_argument("--depth-grid-mm", type=float, default=2.0)
    ap.add_argument("--invert-depth", action="store_true")
    ap.add_argument("--sam-model", default=None)
    ap.add_argument("--depth-model", default=None)
    args = ap.parse_args()

    from src.ai import ai_available, segment_sam, estimate_depth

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
        focal = args.focal_px
        if args.camera:
            try:
                focal = json.load(open(args.camera))["camera_matrix"][0][0]
            except Exception:
                pass
        try:
            auto_layout, info = detect_layout_auto(
                corners, ids, config.BOARD["marker_length_m"], dict_name,
                image_size=(W_img, H_img), focal_px=focal)
            if auto_layout is not None:
                board = build_board_from_layout(auto_layout)
                t = info.get("type")
                if t == "grid":
                    print(f"Layout: auto grid {info['cols']}x{info['rows']} "
                          f"(ids 0..{info['markers'] - 1}, pitch {info['pitch_ratio']:.2f})",
                          flush=True)
                elif t == "ring":
                    print(f"Layout: auto anel {info['count']} tags "
                          f"(R={info['radius_m'] * 1000:.0f}mm)", flush=True)
                else:
                    print(f"Layout: auto livre {info['count']} tags "
                          f"(coplanares, residuo {info['plane_residual_mm']:.1f}mm)", flush=True)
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
        print("Nao consegui calcular a homografia das tags.")
        sys.exit(1)

    print("STEP:Estimando pose e escala", flush=True)
    if args.camera:
        cam = json.load(open(args.camera))
        K = np.array(cam["camera_matrix"], dtype=np.float64)
        dist = np.array(cam["dist_coeffs"], dtype=np.float64)
        print("Intrinsecos: camera.json")
    elif args.focal_px:
        f = args.focal_px
        K = np.array([[f, 0, W_img / 2.0], [0, f, H_img / 2.0], [0, 0, 1]], dtype=np.float64)
        dist = np.zeros((5, 1))
        print(f"Intrinsecos: focal informado = {f:.1f}px")
    else:
        f = focal_from_homography(Hmat, W_img / 2.0, H_img / 2.0)
        if f is None or not (0.2 * max(W_img, H_img) < f < 5 * max(W_img, H_img)):
            f = 1.2 * max(W_img, H_img)
            print("AVISO: foco nao estimado com confianca; usando fallback.")
        K = np.array([[f, 0, W_img / 2.0], [0, f, H_img / 2.0], [0, 0, 1]], dtype=np.float64)
        dist = np.zeros((5, 1))
        print(f"Intrinsecos: focal estimado = {f:.1f}px (centro no meio)")

    ok, rvec, tvec = cv2.solvePnP(obj_pts, img_pts, K, dist)
    if not ok:
        print("solvePnP falhou.")
        sys.exit(1)
    cam_center = (-cv2.Rodrigues(rvec)[0].T @ tvec).ravel()
    print(f"Pose (centro da camera, m): [{cam_center[0]:.3f}, {cam_center[1]:.3f}, {cam_center[2]:.3f}]")

    print("STEP:Retificando imagem", flush=True)
    # --- retificacao para vista de cima (escala metrica) ---
    all_obj = obj_pts.reshape(-1, 3)
    xmin = float(all_obj[:, 0].min()) - 0.02
    xmax = float(all_obj[:, 0].max()) + 0.02
    ymin = float(all_obj[:, 1].min()) - 0.02
    ymax = float(all_obj[:, 1].max()) + 0.02
    ppm = args.ppm * 1000.0
    tw = int(math.ceil((xmax - xmin) * ppm))
    th = int(math.ceil((ymax - ymin) * ppm))
    A = np.array([[1.0 / ppm, 0, xmin], [0, 1.0 / ppm, ymin], [0, 0, 1]], dtype=np.float64)
    H_td2img = Hmat @ A
    M_img2td = np.linalg.inv(H_td2img)
    topdown = cv2.warpPerspective(img, M_img2td, (tw, th))

    # --- regiao interna das tags (para o prompt/segmentacao) ---
    centers_xy = all_obj.reshape(-1, 4, 3).mean(axis=1)[:, :2]
    cu = (centers_xy[:, 0] - xmin) * ppm
    cvv = (centers_xy[:, 1] - ymin) * ppm
    bx0, bx1 = float(cu.min()), float(cu.max())
    by0, by1 = float(cvv.min()), float(cvv.max())
    shrink = 0.22 * min(bx1 - bx0, by1 - by0)
    rx0 = int(round(bx0 + shrink)); ry0 = int(round(by0 + shrink))
    rx1 = int(round(bx1 - shrink)); ry1 = int(round(by1 - shrink))
    rect = (max(0, rx0), max(0, ry0), max(1, rx1 - rx0), max(1, ry1 - ry0))

    print("STEP:Segmentando objeto", flush=True)
    use_ai = (not args.no_ai) and ai_available()
    mask_bool = None
    seg_mode = "GrabCut"

    if use_ai:
        try:
            box = (rect[0], rect[1], rect[0] + rect[2], rect[1] + rect[3])
            mask_bool = segment_sam(topdown, box, model_id=args.sam_model)
            seg_mode = "SAM"
        except Exception as e:
            print(f"AVISO: SAM falhou ({e}); usando GrabCut.")
            mask_bool = None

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

    clean, contour = clean_mask(mask_bool)
    if clean is None:
        print("Nao encontrei o objeto na imagem.")
        sys.exit(1)
    if cv2.contourArea(contour) < 50:
        print("Objeto pequeno demais para segmentar.")
        sys.exit(1)

    os.makedirs(args.debug_dir, exist_ok=True)
    cv2.imwrite(os.path.join(args.debug_dir, "photo_topdown.png"), topdown)
    cv2.imwrite(os.path.join(args.debug_dir, "photo_mask.png"),
                (clean.astype(np.uint8) * 255))

    ys, xs = np.where(clean)
    base_bw = (xs.max() - xs.min()) / ppm * 1000.0
    base_bh = (ys.max() - ys.min()) / ppm * 1000.0
    print(f"Segmentacao: {seg_mode} | contorno {len(contour)} pts | bbox {base_bw:.1f} x {base_bh:.1f} mm")

    # --- relevo ---
    print("STEP:Gerando modelo 3D", flush=True)
    used_depth = False
    if use_ai and not args.flat:
        try:
            depth_img = estimate_depth(img, model_id=args.depth_model)
            depth_td = cv2.warpPerspective(depth_img.astype(np.float32), M_img2td, (tw, th))
            tris, bbox = build_relief_plaque(
                clean, depth_td, ppm, xmin, ymin,
                base_m=args.thickness_mm / 1000.0,
                relief_m=args.relief_height_mm / 1000.0,
                grid_m=args.depth_grid_mm / 1000.0,
                invert=args.invert_depth,
            )
            print("STEP:Exportando STL", flush=True)
            write_binary_stl(args.out, tris)
            used_depth = True
            print(f"Relevo por profundidade (Depth Anything) salvo em {args.out} ({len(tris)} triangulos)")
        except Exception as e:
            print(f"AVISO: Depth Anything falhou ({e}); usando relevo plano.")

    if not used_depth:
        eps = 1.5
        approx = cv2.approxPolyDP(contour, eps, True).reshape(-1, 2)
        poly = [((float(u) / ppm + xmin), (float(v) / ppm + ymin)) for u, v in approx]
        tris = extrude_polygon(poly, args.thickness_mm / 1000.0)
        print("STEP:Exportando STL", flush=True)
        write_binary_stl(args.out, tris)
        print(f"Relevo plano salvo em {args.out} ({len(tris)} triangulos)")

    print(f"Vista de cima em {os.path.join(args.debug_dir, 'photo_topdown.png')}")


if __name__ == "__main__":
    main()
