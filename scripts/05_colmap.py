"""Executa o COLMAP: SfM + reconstrucao densa + geracao da malha.

Pre-requisito: COLMAP instalado e no PATH (ou passe --colmap com o caminho).
Use COLMAP 3.7 ou superior (o comando poisson_mesher precisa disso).

Uso:
    python scripts/05_colmap.py [--colmap caminho/COLMAP.bat] [--cpu]
"""

import argparse
import glob
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config


def find_colmap():
    for name in ("colmap", "COLMAP.bat", "COLMAP", "colmap.exe"):
        p = shutil.which(name)
        if p:
            return p
    return None


def run(cmd, cwd=None):
    print(">", " ".join(cmd))
    res = subprocess.run(cmd, cwd=cwd)
    if res.returncode != 0:
        print(f"Erro ao executar: {' '.join(cmd)}")
        sys.exit(res.returncode)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--colmap", default=None, help="caminho do executavel COLMAP")
    ap.add_argument("--cpu", action="store_true", help="desligar GPU (SIFT na CPU)")
    args = ap.parse_args()

    colmap = args.colmap or find_colmap()
    if colmap is None:
        print("COLMAP nao encontrado. Instale e coloque no PATH, ou use --colmap.")
        sys.exit(1)

    p = config.PATHS
    images = p["frames_masked"]
    if not os.path.isdir(images) or not glob.glob(os.path.join(images, "*")):
        images = p["frames"]
    if not glob.glob(os.path.join(images, "*")):
        print(f"Nenhuma imagem em {images}. Rode os scripts 02 e 04 antes.")
        sys.exit(1)

    os.makedirs(p["colmap_dense"], exist_ok=True)
    db = p["colmap_database"]
    sparse = p["colmap_sparse"]
    dense = p["colmap_dense"]

    use_gpu = "0" if args.cpu else "1"

    print(f"Usando COLMAP: {colmap}")
    print(f"Imagens de entrada: {images}")

    run([colmap, "feature_extractor",
         "--database_path", db,
         "--image_path", images,
         "--ImageReader.camera_model", "OPENCV",
         f"--SiftExtraction.use_gpu", use_gpu])

    run([colmap, "exhaustive_matcher", "--database_path", db])

    run([colmap, "mapper",
         "--database_path", db,
         "--image_path", images,
         "--output_path", sparse])

    sparse0 = os.path.join(sparse, "0")
    if not os.path.exists(sparse0):
        print("O mapper nao gerou um modelo (sparse/0). Verifique as imagens.")
        sys.exit(1)

    run([colmap, "model_converter",
         "--input_path", sparse0,
         "--output_path", os.path.join(sparse, "0_txt"),
         "--output_type", "TXT"])

    run([colmap, "image_undistorter",
         "--image_path", images,
         "--input_path", sparse0,
         "--output_path", dense,
         "--output_type", "COLMAP"])

    run([colmap, "patch_match_stereo",
         "--workspace_path", dense,
         "--workspace_format", "COLMAP",
         "--PatchMatchStereo.geom_consistency", "true"])

    run([colmap, "stereo_fusion",
         "--workspace_path", dense,
         "--workspace_format", "COLMAP",
         "--input_type", "geometric",
         "--output_path", p["fused_ply"]])

    run([colmap, "poisson_mesher",
         "--input_path", p["fused_ply"],
         "--output_path", p["mesh_ply"]])

    print("Reconstrucao COLMAP concluida.")
    print(f"Nuvem densa: {p['fused_ply']}")
    print(f"Malha:       {p['mesh_ply']}")


if __name__ == "__main__":
    main()
