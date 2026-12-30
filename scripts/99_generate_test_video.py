"""Gera um video sintetico para testar o pipeline (sem imprimir/filmar).

Dois modos de tags:
  --tags grid  -> tapete 5x7 (config.BOARD); funciona no modo grid (padrao).
  --tags ring  -> N tags em circulo; gera tambem um layout.json (modo layout).
Dois objetos: --object ziggurat (padrao) ou cube.

Exemplo (9 tags em anel + peca em degraus):
  python scripts/99_generate_test_video.py --tags ring --ring-count 9 \
      --ring-radius-mm 130 --object ziggurat \
      --out test_data/test_video_ring9.mp4 \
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


def build_sheet(args):
    if args.tags == "grid":
        tex, ex, ey = build_board_texture(px_per_m=2400.0)
        return tex, ex, ey, None
    tex, ex, ey, layout = build_ring_texture(
        args.ring_count, args.ring_radius_mm / 1000.0, px_per_m=2400.0)
    return tex, ex, ey, layout


def build_object(args, rng):
    if args.object == "cube":
        return build_cube_faces(0.055, rng), 0.055
    return build_ziggurat_faces([0.056, 0.038, 0.020], 0.012, rng), 0.036


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="test_data/test_video.mp4")
    ap.add_argument("--width", type=int, default=960)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--fps", type=int, default=15)
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--tags", choices=["grid", "ring"], default="grid")
    ap.add_argument("--ring-count", type=int, default=9)
    ap.add_argument("--ring-radius-mm", type=float, default=130.0)
    ap.add_argument("--layout-out", default=None)
    ap.add_argument("--object", choices=["ziggurat", "cube"], default="ziggurat")
    args = ap.parse_args()

    W, H = args.width, args.height
    K = np.array([[1000.0, 0, W / 2.0], [0, 1000.0, H / 2.0], [0, 0, 1.0]])
    dist = np.zeros((5, 1))

    sheet_tex, ex, ey, layout = build_sheet(args)
    sheet_corners = np.array([[-ex, ey, 0], [ex, ey, 0], [ex, -ey, 0], [-ex, -ey, 0]], np.float64)

    rng = np.random.default_rng(1234)
    faces, top_z = build_object(args, rng)
    target = np.array([0.0, 0.0, top_z / 2.0])

    n_frames = int(args.fps * args.seconds)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    writer = cv2.VideoWriter(args.out, cv2.VideoWriter_fourcc(*"mp4v"), args.fps, (W, H))
    if not writer.isOpened():
        print("Nao consegui abrir o VideoWriter.")
        sys.exit(1)

    for f in range(n_frames):
        az = 2.0 * np.pi * f / n_frames
        elev = np.deg2rad(42.0 + 7.0 * np.sin(2.0 * az))
        radius = 0.46 + 0.03 * np.cos(az)
        C = target + radius * np.array([
            np.cos(az) * np.cos(elev), np.sin(az) * np.cos(elev), np.sin(elev),
        ])
        canvas = render_scene(sheet_tex, sheet_corners, faces, C, target, K, dist, W, H)
        writer.write(canvas)
        if f % 60 == 0:
            print(f"frame {f}/{n_frames}")

    writer.release()
    print(f"Video salvo em {args.out} ({n_frames} frames, {args.fps} fps, {args.seconds:.0f}s)")

    if layout is not None:
        lp = args.layout_out or os.path.join(
            os.path.dirname(args.out) or ".", f"layout_ring{args.ring_count}.json")
        with open(lp, "w") as fh:
            json.dump(layout, fh, indent=2)
        print(f"Layout salvo em {lp}")


if __name__ == "__main__":
    main()
