"""Extrai frames de um video.

Uso:
    python scripts/02_extract_frames.py [caminho_do_video]

Se nenhum caminho for passado, usa config.PATHS["input_video"].
"""

import argparse
import os
import sys

import cv2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video", nargs="?", default=config.PATHS["input_video"])
    ap.add_argument("--stride", type=int, default=config.FRAMES["stride"])
    ap.add_argument("--max-frames", type=int, default=config.FRAMES["max_frames"])
    ap.add_argument("--target-frames", type=int, default=0,
                    help="se >0, escolhe stride para pegar ~N frames no video todo")
    args = ap.parse_args()

    out_dir = config.PATHS["frames"]
    os.makedirs(out_dir, exist_ok=True)

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        print(f"Nao consegui abrir o video: {args.video}")
        sys.exit(1)

    stride = args.stride
    if args.target_frames and args.target_frames > 0:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total > 0:
            stride = max(1, int(round(total / args.target_frames)))
            print(f"Amostrando ~{args.target_frames} frames (stride={stride})")

    fps = cap.get(cv2.CAP_PROP_FPS)
    print(f"Video: {args.video} ({fps:.1f} fps)")

    count = 0
    saved = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if count % stride != 0:
            count += 1
            continue
        name = f"frame_{saved:05d}.jpg"
        cv2.imwrite(os.path.join(out_dir, name), frame)
        saved += 1
        count += 1
        if args.max_frames and saved >= args.max_frames:
            break

    cap.release()
    print(f"{saved} frames salvos em {out_dir}")


if __name__ == "__main__":
    main()
