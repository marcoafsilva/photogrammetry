"""Backend FastAPI do Scan3D.

Recebe foto ou video (POST /api/upload), roda o pipeline Python
(07_photo_relief para foto; 02..06 para video), devolve o STL e as
"verificacoes" (checagens) para o site mostrar como status.

Endpoints:
  GET  /api/status         -> saude do backend (IA, CUDA, colmap)
  POST /api/upload         -> processa e responde { stlUrl, checks, kind }
  GET  /api/result/{name}  -> baixa o STL gerado
"""

import os
import re
import shutil
import subprocess
import sys
import threading
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "output"
INPUT = ROOT / "input"
RESULTS = OUTPUT / "results"
RESULTS.mkdir(parents=True, exist_ok=True)
INPUT.mkdir(parents=True, exist_ok=True)

BOARD_MODE = os.environ.get("BOARD_MODE", "grid")
LAYOUT_PATH = os.environ.get("LAYOUT_PATH", "layout.json")

LOCK = threading.Lock()
app = FastAPI(title="Scan3D backend")

IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
VID_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm"}


def _run(args, timeout=1800):
    cmd = [sys.executable] + [str(a) for a in args]
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def _grab(pattern, text, default=None):
    m = re.search(pattern, text)
    return m.group(1) if m else default


@app.get("/api/status")
def status():
    ai = {"torch": None, "cuda": False, "transformers": None}
    try:
        import torch
        ai["torch"] = torch.__version__
        ai["cuda"] = bool(torch.cuda.is_available())
    except Exception:
        pass
    try:
        import transformers
        ai["transformers"] = transformers.__version__
    except Exception:
        pass
    return {
        "ok": ai["torch"] is not None and ai["transformers"] is not None,
        "ai": ai,
        "colmap": bool(shutil.which("colmap")),
        "boardMode": BOARD_MODE,
        "layoutPath": LAYOUT_PATH,
        "samModel": os.environ.get("SAM_MODEL", "facebook/sam-vit-base"),
        "depthModel": os.environ.get("DEPTH_MODEL", "depth-anything/Depth-Anything-V2-Small-hf"),
    }


def _photo_checks(out):
    checks = []
    n = _grab(r"Tags detectadas:\s*(\d+)", out)
    if n is not None:
        checks.append({"label": "Tags detectadas", "value": n, "ok": int(n) >= 4})
    seg = _grab(r"Segmentacao:\s*(\w+)", out)
    if seg is not None:
        checks.append({"label": "Segmentação", "value": seg, "ok": seg.upper() == "SAM"})
    if "Relevo por profundidade" in out:
        checks.append({"label": "Relevo", "value": "profundidade (Depth Anything)", "ok": True})
    elif "Relevo plano" in out:
        checks.append({"label": "Relevo", "value": "plano (fallback)", "ok": False})
    return checks


def _video_checks(log):
    checks = []
    frames = _grab(r"(\d+) frames salvos", log)
    if frames is not None:
        checks.append({"label": "Frames", "value": frames, "ok": int(frames) > 0})
    proj = _grab(r"Erro de reprojecao:\s*([\d.]+)", log)
    if proj is not None:
        checks.append({"label": "Calibração", "value": f"erro {proj} px", "ok": float(proj) < 2.0})
    poses = _grab(r"Pose estimada em (\d+)/(\d+) frames", log)
    if poses is not None:
        ok_n = int(poses) >= 4
        checks.append({"label": "Pose (ArUco)", "value": f"{poses} frames", "ok": ok_n})
    masked = _grab(r"Frames mascarados:\s*(\d+)", log)
    if masked is not None:
        checks.append({"label": "Máscara", "value": f"{masked} frames", "ok": int(masked) > 0})
    if "STL salvo em" in log:
        checks.append({"label": "STL", "value": "gerado", "ok": True})
    return checks


def _process_photo(in_path, job):
    stl = RESULTS / f"{job}.stl"
    rc, out = _run([
        "scripts/07_photo_relief.py", in_path,
        "--board-mode", BOARD_MODE, "--layout-path", LAYOUT_PATH,
        "--out", stl,
    ])
    if rc != 0 or not stl.exists():
        raise HTTPException(status_code=500, detail=f"Falha no processamento da foto: {out[-800:]}")
    return stl, _photo_checks(out)


def _process_video(in_path, job):
    stl = RESULTS / f"{job}.stl"
    steps = [
        (["scripts/02_extract_frames.py", in_path], "extrair frames"),
        (["scripts/03_calibrate.py", "--board-mode", BOARD_MODE, "--layout-path", LAYOUT_PATH], "calibrar"),
        (["scripts/04_detect_aruco.py", "--board-mode", BOARD_MODE, "--layout-path", LAYOUT_PATH], "detectar tags"),
        (["scripts/05_colmap.py"], "COLMAP"),
        (["scripts/06_export_stl.py", "--out", stl], "exportar STL"),
    ]
    log = ""
    for args, name in steps:
        try:
            rc, out = _run(args)
        except subprocess.TimeoutExpired:
            raise HTTPException(status_code=500, detail=f"Tempo esgotado em: {name}")
        log += f"\n== {name} ==\n{out}"
        if rc != 0:
            raise HTTPException(status_code=500, detail=f"Falha em '{name}': {out[-800:]}")
    if not stl.exists():
        raise HTTPException(status_code=500, detail="STL nao foi gerado.")
    return stl, _video_checks(log)


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    name = file.filename or ""
    ctype = (file.content_type or "").lower()
    ext = os.path.splitext(name)[1].lower()
    is_image = ctype.startswith("image/") or ext in IMG_EXTS
    is_video = ctype.startswith("video/") or ext in VID_EXTS
    if not (is_image or is_video):
        raise HTTPException(status_code=400, detail="Envie uma foto ou um video.")

    job = uuid.uuid4().hex[:12]
    if not ext:
        ext = ".jpg" if is_image else ".mp4"
    in_path = INPUT / f"upload_{job}{ext}"
    in_path.write_bytes(await file.read())

    with LOCK:
        if is_image:
            stl, checks = _process_photo(in_path, job)
        else:
            stl, checks = _process_video(in_path, job)

    return {
        "stlUrl": f"/api/result/{stl.name}",
        "checks": checks,
        "kind": "image" if is_image else "video",
    }


@app.get("/api/result/{name}")
def result(name: str):
    p = (RESULTS / name).resolve()
    if p.parent != RESULTS.resolve() or not p.exists():
        raise HTTPException(status_code=404, detail="Arquivo nao encontrado.")
    return FileResponse(str(p), media_type="model/stl", filename=name)
