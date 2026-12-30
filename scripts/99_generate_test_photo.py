"""Gera uma FOTO sintetica para testar o fluxo de foto (relevo 2.5D).

Cena: tags ArUco no chao + peca texturizada no centro, vista de cima
(elevacao alta) para o relevo sair proximo da silhueta real.

Exemplo (9 tags em anel + peca em degraus):
  python scripts/99_generate_test_photo.py --tags ring --ring-count 9 \
      --ring-radius-mm 130 --object ziggurat \
      --out test_data/test_photo_ring9.png \
      --layout-out test_data/layout_ring9.json
"""

import argparse
import json
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.synthetic import (
    build_board_texture,
    build_ring_texture,
    build_cube_faces,
    build_ziggurat_faces,
    render_scene,
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="test_data/test_photo.png")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=960)
    ap.add_argument("--tags", choices=["grid", "ring"], default="ring")
    ap.add_argument("--ring-count", type=int, default=9)
    ap.add_argument("--ring-radius-mm", type=float, default=130.0)
    ap.add_argument("--layout-out", default=None)
    ap.add_argument("--object", choices=["ziggurat", "cube"], default="ziggurat")
    ap.add_argument("--elevation-deg", type=float, default=68.0)
    ap.add_argument("--azimuth-deg", type=float, default=0.0)
    ap.add_argument("--radius", type=float, default=0.46)
    args = ap.parse_args()

    W, H = args.width, args.height
    f = 1000.0 * (W / 960.0)
    K = np.array([[f, 0, W / 2.0], [0, f, H / 2.0], [0, 0, 1.0]])
    dist = np.zeros((5, 1))

    if args.tags == "grid":
        sheet_tex, ex, ey = build_board_texture(px_per_m=2400.0)
        layout = None
    else:
        sheet_tex, ex, ey, layout = build_ring_texture(
            args.ring_count, args.ring_radius_mm / 1000.0, px_per_m=2400.0)

    sheet_corners = np.array([[-ex, ey, 0], [ex, ey, 0], [ex, -ey, 0], [-ex, -ey, 0]], np.float64)

    rng = np.random.default_rng(1234)
    if args.object == "cube":
        faces, top_z = build_cube_faces(0.055, rng), 0.055
    else:
        faces, top_z = build_ziggurat_faces([0.056, 0.038, 0.020], 0.012, rng), 0.036

    target = np.array([0.0, 0.0, top_z / 2.0])
    az = np.deg2rad(args.azimuth_deg)
    elev = np.deg2rad(args.elevation_deg)
    C = target + args.radius * np.array([
        np.cos(az) * np.cos(elev), np.sin(az) * np.cos(elev), np.sin(elev),
    ])
    canvas = render_scene(sheet_tex, sheet_corners, faces, C, target, K, dist, W, H)

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    cv2.imwrite(args.out, canvas)
    print(f"Foto salva em {args.out} ({W}x{H})")

    if layout is not None:
        lp = args.layout_out or os.path.join(
            os.path.dirname(args.out) or ".", f"layout_ring{args.ring_count}.json")
        with open(lp, "w") as fh:
            json.dump(layout, fh, indent=2)
        print(f"Layout salvo em {lp}")


if __name__ == "__main__":
    main()
