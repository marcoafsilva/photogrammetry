"""Executa o COLMAP: SfM + reconstrucao densa + geracao da malha.

Pre-requisito: COLMAP instalado e no PATH (ou passe --colmap com o caminho).
Use COLMAP 3.7 ou superior (o comando poisson_mesher precisa disso).

A extracao de features roda em CPU por padrao (funciona no colmap do apt/sem
CUDA). A reconstrucao densa (patch_match_stereo) precisa de COLMAP com CUDA +
GPU — se nao houver, os passos esparsos rodam e avisamos no final.
"""

import argparse
import glob
import json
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


def gpu_available():
    if not shutil.which("nvidia-smi"):
        return False
    try:
        return subprocess.run(["nvidia-smi", "-L"], capture_output=True).returncode == 0
    except Exception:
        return False


def colmap_has_cuda(colmap):
    if os.name == "nt":
        return True  # builds pre-compiladas do Windows tem CUDA
    try:
        out = subprocess.run(["ldd", colmap], capture_output=True, text=True).stdout
        return "cuda" in out.lower()
    except Exception:
        return False


def run(cmd, cwd=None, check=True):
    print(">", " ".join(cmd))
    env = os.environ.copy()
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    env.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")
    res = subprocess.run(cmd, cwd=cwd, env=env)
    if check and res.returncode != 0:
        print(f"Erro ao executar: {' '.join(cmd)}")
        sys.exit(res.returncode)
    return res.returncode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--colmap", default=None, help="caminho do executavel COLMAP")
    ap.add_argument("--cpu", action="store_true", help="forcar CPU")
    ap.add_argument("--gpu", action="store_true", help="forcar GPU (COLMAP com CUDA)")
    ap.add_argument("--max-image-size", type=int, default=0,
                    help="limita a resolucao usada no COLMAP (0 = padrao)")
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

    db = p["colmap_database"]
    sparse = p["colmap_sparse"]
    dense = p["colmap_dense"]
    # comeca limpo (evita modelos/database antigos de runs anteriores)
    shutil.rmtree(os.path.dirname(db), ignore_errors=True)
    os.makedirs(dense, exist_ok=True)
    os.makedirs(sparse, exist_ok=True)
    os.makedirs(os.path.dirname(db), exist_ok=True)

    if args.gpu:
        use_gpu_bool = True
    elif args.cpu:
        use_gpu_bool = False
    else:
        use_gpu_bool = gpu_available() and colmap_has_cuda(colmap)
    use_gpu = "1" if use_gpu_bool else "0"

    print(f"Usando COLMAP: {colmap}")
    print(f"Imagens de entrada: {images}")
    print(f"SIFT na GPU: {use_gpu_bool}")

    feat_cmd = [
        colmap, "feature_extractor",
        "--database_path", db,
        "--image_path", images,
        "--ImageReader.camera_model", "OPENCV",
        "--ImageReader.single_camera", "1",
        "--SiftExtraction.use_gpu", use_gpu,
    ]
    if args.max_image_size and args.max_image_size > 0:
        feat_cmd += ["--SiftExtraction.max_image_size", str(args.max_image_size)]
    cam_json = p.get("camera_json")
    if cam_json and os.path.exists(cam_json):
        try:
            cam = json.load(open(cam_json))
            K = cam["camera_matrix"]
            d = cam.get("dist_coeffs", [0, 0, 0, 0, 0])
            dflat = ([float(v) for row in d for v in row]
                     if d and isinstance(d[0], list) else [float(v) for v in d])
            while len(dflat) < 5:
                dflat.append(0.0)
            params = [K[0][0], K[1][1], K[0][2], K[1][2],
                      dflat[0], dflat[1], dflat[2], dflat[3]]
            feat_cmd += ["--ImageReader.camera_params",
                         ",".join(f"{float(v):.6f}" for v in params)]
            print("Intrinsecos: usando camera.json (calibracao ArUco)")
        except Exception as e:
            print(f"AVISO: nao usei camera.json no COLMAP: {e}")
    run(feat_cmd)

    run([colmap, "exhaustive_matcher",
         "--database_path", db,
         "--SiftMatching.use_gpu", use_gpu])

    run([colmap, "mapper",
         "--database_path", db,
         "--image_path", images,
         "--output_path", sparse])

    # o mapper pode gerar varios modelos (sparse/0, sparse/1...): escolhe o maior
    models = [
        d for d in sorted(os.listdir(sparse))
        if os.path.isfile(os.path.join(sparse, d, "images.bin"))
    ]
    if not models:
        print("O mapper nao gerou nenhum modelo. Verifique as imagens.")
        sys.exit(1)
    best = max(models, key=lambda d: os.path.getsize(os.path.join(sparse, d, "images.bin")))
    if len(models) > 1:
        print(f"AVISO: mapper gerou {len(models)} modelos; usando o maior (sparse/{best}).")
    sparse0 = os.path.join(sparse, best)

    sparse0_txt = os.path.join(sparse, "0_txt")
    os.makedirs(sparse0_txt, exist_ok=True)
    run([colmap, "model_converter",
         "--input_path", sparse0,
         "--output_path", sparse0_txt,
         "--output_type", "TXT"])

    try:
        img_txt = os.path.join(sparse0_txt, "images.txt")
        n_reg = 0
        for line in open(img_txt):
            parts = line.strip().split()
            if (len(parts) >= 10 and parts[0].isdigit() and parts[8].isdigit()
                    and parts[9].lower().endswith((".jpg", ".jpeg", ".png", ".bmp"))):
                n_reg += 1
        print(f"COLMAP: {n_reg} imagens registradas (modelo sparse/{best})")
    except Exception:
        pass

    undist_cmd = [colmap, "image_undistorter",
                  "--image_path", images,
                  "--input_path", sparse0,
                  "--output_path", dense,
                  "--output_type", "COLMAP"]
    if args.max_image_size and args.max_image_size > 0:
        undist_cmd += ["--max_image_size", str(args.max_image_size)]
    run(undist_cmd)

    pms_cmd = [colmap, "patch_match_stereo",
               "--workspace_path", dense,
               "--workspace_format", "COLMAP",
               "--PatchMatchStereo.geom_consistency", "true"]
    if args.max_image_size and args.max_image_size > 0:
        pms_cmd += ["--PatchMatchStereo.max_image_size", str(args.max_image_size)]
    print(f"Resolucao COLMAP: {args.max_image_size or 'padrao'}")
    rc = run(pms_cmd, check=False)
    if rc != 0:
        print("AVISO: a reconstrucao densa (patch_match_stereo) falhou.")
        if not use_gpu_bool:
            print("       Ela precisa de COLMAP compilado com CUDA + GPU. O colmap do")
            print("       apt (Debian) e CPU-only. O modelo esparso (sparse/0) foi gerado.")
        sys.exit(2)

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
