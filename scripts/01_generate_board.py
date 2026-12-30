"""Gera o tapete de ArUco para impressao.

Produz:
  output/board.png       -> imagem em alta resolucao para imprimir
  output/board_info.json -> medidas fisicas reais (para conferencia)

Imprima o PNG em "tamanho real" (100%, sem escala) em papel A3 ou A4.
"""

import json
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from src.aruco import get_dictionary, board_size_m

MM_PER_INCH = 25.4


def main():
    cfg = config.BOARD
    paths = config.PATHS

    dictionary = get_dictionary(cfg["dictionary"])
    nx, ny = int(cfg["markers_x"]), int(cfg["markers_y"])
    marker_mm = cfg["marker_length_m"] * 1000.0
    sep_mm = cfg["marker_separation_m"] * 1000.0
    dpi = cfg["dpi"]
    margin_mm = cfg["margin_mm"]

    px_per_mm = dpi / MM_PER_INCH
    marker_px = int(round(marker_mm * px_per_mm))
    sep_px = int(round(sep_mm * px_per_mm))
    margin_px = int(round(margin_mm * px_per_mm))

    board_w_mm = nx * marker_mm + (nx - 1) * sep_mm
    board_h_mm = ny * marker_mm + (ny - 1) * sep_mm

    img_w = margin_px * 2 + nx * marker_px + (nx - 1) * sep_px
    img_h = margin_px * 2 + ny * marker_px + (ny - 1) * sep_px

    canvas = np.full((img_h, img_w), 255, dtype=np.uint8)

    marker_id = 0
    for j in range(ny):
        for i in range(nx):
            marker = draw_marker(dictionary, marker_id, marker_px)
            x = margin_px + i * (marker_px + sep_px)
            y = margin_px + j * (marker_px + sep_px)
            canvas[y : y + marker_px, x : x + marker_px] = marker
            marker_id += 1

    os.makedirs(os.path.dirname(paths["board_png"]), exist_ok=True)
    cv2.imwrite(paths["board_png"], canvas)

    info = {
        "dictionary": cfg["dictionary"],
        "markers_x": nx,
        "markers_y": ny,
        "marker_length_m": cfg["marker_length_m"],
        "marker_separation_m": cfg["marker_separation_m"],
        "board_width_m": round(board_w_mm / 1000.0, 6),
        "board_height_m": round(board_h_mm / 1000.0, 6),
        "board_width_mm": round(board_w_mm, 2),
        "board_height_mm": round(board_h_mm, 2),
        "dpi": dpi,
        "image_width_px": img_w,
        "image_height_px": img_h,
        "total_markers": nx * ny,
        "print_note": "Imprima em tamanho real (100%), sem ajustar a escala.",
    }
    with open(paths["board_info_json"], "w") as f:
        json.dump(info, f, indent=2)

    print(f"Tapete gerado: {paths['board_png']}")
    print(f"Medidas: {board_w_mm:.1f} x {board_h_mm:.1f} mm  ({nx}x{ny} marcadores)")
    print(f"Resolucao da imagem: {img_w}x{img_h} px a {dpi} dpi")
    print(f"Marcador: {marker_mm} mm, espacamento: {sep_mm} mm")
    print("IMPORTANTE: imprima em tamanho real (100%).")


def draw_marker(dictionary, marker_id, side_px):
    if hasattr(cv2.aruco, "generateImageMarker"):
        return cv2.aruco.generateImageMarker(dictionary, marker_id, side_px, 1)
    return cv2.aruco.drawMarker(dictionary, marker_id, side_px, 1)


if __name__ == "__main__":
    main()
