"""Gera um layout de tags em posicoes livres (para tags individuais).

Cria dois arquivos:
  layout.json            -> posicoes (em metros) de cada tag, para o pipeline
  output/layout_sheet.png -> folha imprimivel com as tags ja posicionadas

Depois de rodar, defina BOARD_MODE = "layout" no config.py (o LAYOUT_PATH ja
aponta para layout.json).

Presets:
  grid  -> grade fixa (igual ao tapete)
  ring  -> tags em circulo ao redor da peca

Exemplos:
  python scripts/00_generate_layout.py --preset ring --count 10 --radius-mm 150
  python scripts/00_generate_layout.py --preset grid --markers-x 4 --markers-y 4
"""

import argparse
import json
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from src.aruco import get_dictionary, draw_marker

MM_PER_INCH = 25.4


def grid_tags(nx, ny, ml_m, sep_m):
    tags = []
    mid = 0
    for j in range(ny):
        for i in range(nx):
            tags.append({
                "id": mid,
                "x": i * (ml_m + sep_m) + ml_m / 2.0,
                "y": j * (ml_m + sep_m) + ml_m / 2.0,
                "angle_deg": 0.0,
            })
            mid += 1
    return tags


def ring_tags(count, radius_m, ml_m):
    tags = []
    for k in range(count):
        ang = 2.0 * np.pi * k / count
        tags.append({
            "id": k,
            "x": radius_m * np.cos(ang),
            "y": radius_m * np.sin(ang),
            "angle_deg": 0.0,
        })
    return tags


def render_tag(dictionary, tag_id, marker_px, angle_deg):
    m = draw_marker(dictionary, tag_id, marker_px, 1)
    if angle_deg != 0.0:
        pad = int(marker_px * 0.6)
        m = cv2.copyMakeBorder(m, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)
        center = ((m.shape[1] - 1) / 2.0, (m.shape[0] - 1) / 2.0)
        rot = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
        m = cv2.warpAffine(m, rot, (m.shape[1], m.shape[0]), borderValue=255)
    return m


def paste(canvas, patch, cx, cy):
    h, w = patch.shape
    x0 = int(round(cx - w / 2.0))
    y0 = int(round(cy - h / 2.0))
    x1, y1 = x0 + w, y0 + h
    if x0 < 0 or y0 < 0 or x1 > canvas.shape[1] or y1 > canvas.shape[0]:
        return
    canvas[y0:y1, x0:x1] = patch


def render_sheet(dictionary, tags, ml_m, dpi, out_path):
    px_per_m = dpi * 1000.0 / MM_PER_INCH  # pixels por METRO
    marker_px = int(round(ml_m * px_per_m))
    label_m = 0.014

    xs = [t["x"] for t in tags]
    ys = [t["y"] for t in tags]
    minx = min(xs) - ml_m / 2.0
    maxx = max(xs) + ml_m / 2.0
    miny = min(ys) - ml_m / 2.0
    maxy = max(ys) + ml_m / 2.0
    margin_m = 0.03

    w = int((maxx - minx + 2 * margin_m) * px_per_m)
    h = int((maxy - miny + 2 * margin_m + label_m) * px_per_m)
    canvas = np.full((h, w), 255, dtype=np.uint8)

    font_scale = dpi / 200.0
    thickness = max(1, int(dpi / 150))

    for t in tags:
        px = (t["x"] - minx + margin_m) * px_per_m
        py = (t["y"] - miny + margin_m) * px_per_m
        m = render_tag(dictionary, t["id"], marker_px, t.get("angle_deg", 0.0))
        paste(canvas, m, px, py)
        label = str(t["id"])
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, thickness)
        tx = int(round(px - tw / 2.0))
        ty = int(round(py + marker_px / 2.0 + th + label_m * px_per_m))
        cv2.putText(canvas, label, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX,
                    font_scale, (0, 0, 0), thickness, cv2.LINE_AA)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    cv2.imwrite(out_path, canvas)
    return w, h


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preset", choices=["grid", "ring"], default="ring")
    ap.add_argument("--marker-length-mm", type=float, default=35.0)
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--dictionary", default="DICT_4X4_50")
    ap.add_argument("--json", default=config.LAYOUT_PATH)
    ap.add_argument("--sheet", default="output/layout_sheet.png")
    # grid
    ap.add_argument("--markers-x", type=int, default=5)
    ap.add_argument("--markers-y", type=int, default=7)
    ap.add_argument("--separation-mm", type=float, default=17.5)
    # ring
    ap.add_argument("--count", type=int, default=10)
    ap.add_argument("--radius-mm", type=float, default=150.0)
    args = ap.parse_args()

    ml_m = args.marker_length_mm / 1000.0

    if args.preset == "grid":
        tags = grid_tags(args.markers_x, args.markers_y, ml_m,
                         args.separation_mm / 1000.0)
    else:
        tags = ring_tags(args.count, args.radius_mm / 1000.0, ml_m)

    layout = {
        "dictionary": args.dictionary,
        "marker_length_m": ml_m,
        "tags": tags,
    }
    with open(args.json, "w") as f:
        json.dump(layout, f, indent=2)

    dictionary = get_dictionary(args.dictionary)
    w, h = render_sheet(dictionary, tags, ml_m, args.dpi, args.sheet)

    print(f"Layout com {len(tags)} tags salvo em {args.json}")
    print(f"Folha imprimivel: {args.sheet} ({w}x{h} px a {args.dpi} dpi)")
    print(f"Tamanho da tag: {args.marker_length_mm} mm")
    print("Agora defina BOARD_MODE = 'layout' no config.py e rode 03 e 04.")


if __name__ == "__main__":
    main()
