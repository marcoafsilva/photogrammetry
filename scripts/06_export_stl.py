"""Aplica a escala metrica (do ArUco) na malha e exporta como STL.

Compara as posicoes de camera estimadas pelo ArUco (em metros) com as do
COLMAP (escala arbitraria) para descobrir o fator de escala real, aplica na
malha e salva output/model.stl.
"""

import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config


def quat_to_rot(qw, qx, qy, qz):
    q = np.array([qw, qx, qy, qz], dtype=float)
    q = q / np.linalg.norm(q)
    w, x, y, z = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])


def read_colmap_images_txt(path):
    centers = {}
    exts = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff")
    with open(path) as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) < 10:
                continue
            # linha de imagem: id(int) qw..tz camera_id(int) NOME
            if not parts[0].isdigit() or not parts[8].isdigit():
                continue
            if not parts[9].lower().endswith(exts):
                continue
            try:
                qw, qx, qy, qz = map(float, parts[1:5])
                tx, ty, tz = map(float, parts[5:8])
            except ValueError:
                continue
            R = quat_to_rot(qw, qx, qy, qz)
            t = np.array([tx, ty, tz])
            name = os.path.basename(parts[9])
            centers[name] = (-R.T @ t).ravel()
    return centers


def pairwise_scale(a_points, c_points):
    """Escala = mediana das razoes de distancia par a par."""
    a = np.array(a_points)
    c = np.array(c_points)
    ratios = []
    for i in range(len(a)):
        for j in range(i + 1, len(a)):
            da = np.linalg.norm(a[i] - a[j])
            dc = np.linalg.norm(c[i] - c[j])
            if dc > 1e-9 and da > 1e-9:
                ratios.append(da / dc)
    if not ratios:
        return None
    return float(np.median(ratios))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mesh", default=config.PATHS["mesh_ply"])
    ap.add_argument("--out", default=config.PATHS["stl"])
    args = ap.parse_args()

    p = config.PATHS
    if not os.path.exists(p["poses_json"]):
        print("Falta poses.json (rode o script 04).")
        sys.exit(1)
    if not os.path.exists(args.mesh):
        print(f"Malha nao encontrada: {args.mesh} (rode o script 05).")
        sys.exit(1)

    with open(p["poses_json"]) as f:
        poses = json.load(f)

    images_txt = os.path.join(p["colmap_sparse"], "0_txt", "images.txt")
    if not os.path.exists(images_txt):
        print(f"Nao achei {images_txt}. O script 05 deve ter gerado.")
        sys.exit(1)
    colmap_centers = read_colmap_images_txt(images_txt)

    common = [k for k in poses if k in colmap_centers]
    if len(common) < 3:
        print(f"Poucos frames em comum entre o ArUco e o COLMAP "
              f"(poses={len(poses)}, colmap={len(colmap_centers)}).")
        print("  exemplos poses :", sorted(poses)[:3])
        print("  exemplos colmap:", sorted(colmap_centers)[:3])
        sys.exit(1)

    a_pts = [poses[k]["center_m"] for k in common]
    c_pts = [colmap_centers[k] for k in common]
    scale = pairwise_scale(a_pts, c_pts)
    if scale is None or scale <= 0:
        print("Nao consegui calcular a escala.")
        sys.exit(1)

    print(f"Frames em comum: {len(common)}")
    print(f"Fator de escala: {scale:.6f}")

    try:
        import trimesh
    except ImportError:
        print("Instale trimesh: pip install trimesh")
        sys.exit(1)

    mesh = trimesh.load(args.mesh)
    if isinstance(mesh, trimesh.Scene):
        geoms = [g for g in mesh.geometry.values() if isinstance(g, trimesh.Trimesh)]
        if not geoms:
            kinds = sorted({type(g).__name__ for g in mesh.geometry.values()})
            print(f"A malha nao tem superficie (geometrias: {kinds or 'vazia'}).")
            print("Provavelmente a reconstrucao densa gerou pouca/nada de nuvem.")
            sys.exit(1)
        mesh = trimesh.util.concatenate(geoms)
    if not hasattr(mesh, "faces") or len(mesh.faces) == 0:
        print("A malha nao tem faces (reconstrucao densa vazia).")
        sys.exit(1)
    mesh.apply_scale(scale)
    mesh.apply_translation(-mesh.centroid)  # centraliza na origem

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    mesh.export(args.out)

    print(f"STL salvo em {args.out}")
    print(f"Vertices: {len(mesh.vertices)}, faces: {len(mesh.faces)}")
    bmin = mesh.bounds[0]
    bmax = mesh.bounds[1]
    size = bmax - bmin
    print(f"Dimensoes (m): {size[0]:.4f} x {size[1]:.4f} x {size[2]:.4f}")


if __name__ == "__main__":
    main()
