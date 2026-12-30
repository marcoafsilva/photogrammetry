"""Backend FastAPI do Scan3D.

Job assincrono com polling:
  POST /api/upload        -> { jobId }
  GET  /api/job/{jobId}   -> { status, steps[], detail, progress, stlUrl, checks, error }
  GET  /api/result/{name} -> baixa o STL
  GET  /api/status        -> saude (IA, CUDA, colmap)
"""

import copy
import json
import math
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

IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
VID_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm"}

PHOTO_STEPS = [
    "Detectando tags ArUco",
    "Estimando pose e escala",
    "Retificando imagem",
    "Segmentando objeto",
    "Gerando relevo",
    "Exportando STL",
]

VIDEO_STEPS = [
    "Extraindo frames",
    "Calibrando câmera",
    "Detectando tags e pose",
    "COLMAP: SfM",
    "COLMAP: reconstrução densa",
    "COLMAP: malha",
    "Exportando STL",
]

# Fallback para quando nao ha GPU/CUDA (ex.: homelab so CPU): usa o melhor
# frame do video e gera um relevo 2.5D (SAM + Depth, que rodam em CPU).
VIDEO_FALLBACK_STEPS = [
    "Extraindo frames",
    "Calibrando câmera",
    "Detectando tags e pose",
    "Selecionando melhor frame",
    "Segmentando objeto",
    "Gerando relevo",
    "Exportando STL",
]

JOBS = {}
JOBS_LOCK = threading.Lock()
WORK_LOCK = threading.Lock()

app = FastAPI(title="Scan3D backend")


# ---------------------------------------------------------------------------
# Deteccao de capacidade (hardware / softwares)
# ---------------------------------------------------------------------------

def _gpu_available():
    if shutil.which("nvidia-smi"):
        try:
            if subprocess.run(["nvidia-smi", "-L"], capture_output=True).returncode == 0:
                return True
        except Exception:
            pass
    # dentro do container com CDI (podman) os dispositivos aparecem em /dev
    return os.path.exists("/dev/nvidia0") or os.path.exists("/dev/nvidiactl")


def _colmap_has_cuda():
    p = shutil.which("colmap")
    if not p:
        return False
    if os.name == "nt":
        return True
    try:
        out = subprocess.run(["ldd", p], capture_output=True, text=True).stdout
        return "cuda" in out.lower()
    except Exception:
        return False


def _dense_available():
    return _gpu_available() and _colmap_has_cuda()


def _ai_status():
    """Checa IA sem importar torch no processo da API (economiza RAM)."""
    import importlib.util
    ai = {"torch": None, "cuda": False, "transformers": None}
    try:
        if importlib.util.find_spec("torch") is not None:
            ai["torch"] = "ok"
    except Exception:
        pass
    try:
        if importlib.util.find_spec("transformers") is not None:
            ai["transformers"] = "ok"
    except Exception:
        pass
    ai["cuda"] = _gpu_available()
    return ai


# ---------------------------------------------------------------------------
# Controle dos jobs
# ---------------------------------------------------------------------------

def _new_job(kind, dense=True):
    if kind == "image":
        steps = PHOTO_STEPS
    else:
        steps = VIDEO_STEPS if dense else VIDEO_FALLBACK_STEPS
    return {
        "id": uuid.uuid4().hex[:12],
        "kind": kind,
        "dense": bool(dense),
        "status": "running",
        "steps": [{"label": s, "state": "pending"} for s in steps],
        "detail": "",
        "progress": 0,
        "stlUrl": None,
        "checks": [],
        "error": None,
    }


def _set_step(job, index, detail=None):
    with JOBS_LOCK:
        total = len(job["steps"])
        for i, st in enumerate(job["steps"]):
            if i < index:
                st["state"] = "done"
            elif i == index:
                st["state"] = "active"
            else:
                st["state"] = "pending"
        job["progress"] = int(100 * index / max(1, total))
        if detail is not None:
            job["detail"] = detail


def _complete(job, stl_url, checks):
    with JOBS_LOCK:
        for st in job["steps"]:
            st["state"] = "done"
        job["progress"] = 100
        job["status"] = "done"
        job["stlUrl"] = stl_url
        job["checks"] = checks
        job["detail"] = ""


def _fail(job, message):
    with JOBS_LOCK:
        for st in job["steps"]:
            if st["state"] == "active":
                st["state"] = "error"
        job["status"] = "error"
        job["error"] = message


# ---------------------------------------------------------------------------
# Execucao com streaming de saida
# ---------------------------------------------------------------------------

def _run_stream(args, on_line=None, timeout=1200):
    cmd = [sys.executable, "-u"] + [str(a) for a in args]
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    proc = subprocess.Popen(
        cmd, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, env=env, bufsize=1,
    )
    lines = []

    def _reader():
        try:
            for line in proc.stdout:
                lines.append(line)
                if on_line is not None:
                    try:
                        on_line(line)
                    except Exception:
                        pass
        except Exception:
            pass

    reader = threading.Thread(target=_reader, daemon=True)
    reader.start()
    try:
        rc = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        reader.join(timeout=5)
        return 124, "".join(lines) + f"\n[TIMEOUT] etapa excedeu {timeout}s"
    reader.join(timeout=5)
    return rc, "".join(lines)


def _grab(pattern, text, default=None):
    m = re.search(pattern, text)
    return m.group(1) if m else default


def _photo_checks(out):
    checks = []
    n = _grab(r"Tags detectadas:\s*(\d+)", out)
    if n is not None:
        checks.append({"label": "Tags detectadas", "value": n, "ok": int(n) >= 4})
    lay = _grab(r"Layout: auto ([^\n(]+)", out)
    if lay is not None:
        checks.append({"label": "Layout", "value": f"{lay.strip()} (auto)", "ok": True})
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
        checks.append({"label": "Pose (ArUco)", "value": f"{poses} frames", "ok": int(poses) >= 4})
    masked = _grab(r"Frames mascarados:\s*(\d+)", log)
    if masked is not None:
        checks.append({"label": "Máscara", "value": f"{masked} frames", "ok": int(masked) > 0})
    if "STL salvo em" in log:
        checks.append({"label": "STL", "value": "gerado", "ok": True})
    return checks


# ---------------------------------------------------------------------------
# Workers
# ---------------------------------------------------------------------------

def _photo_worker(job, in_path):
    with WORK_LOCK:
        try:
            stl = RESULTS / f"{job['id']}.stl"
            steps = PHOTO_STEPS

            def on_line(line):
                m = re.search(r"STEP:\s*(.+)", line)
                if m:
                    label = m.group(1).strip()
                    if label in steps:
                        _set_step(job, steps.index(label))

            rc, out = _run_stream([
                "scripts/07_photo_relief.py", in_path,
                "--board-mode", BOARD_MODE, "--layout-path", LAYOUT_PATH,
                "--out", stl,
            ], on_line)
            if rc != 0 or not stl.exists():
                _fail(job, f"Falha no processamento da foto: {out[-800:]}")
                return
            _complete(job, f"/api/result/{stl.name}", _photo_checks(out))
        except Exception as e:  # noqa: BLE001
            _fail(job, f"Erro: {e}")


def _pick_best_frame():
    """Escolhe o frame mais 'de cima' (melhor para relevo 2.5D) via poses.json."""
    frames_dir = OUTPUT / "frames"
    frames = sorted(frames_dir.glob("*.jpg")) + sorted(frames_dir.glob("*.png"))
    if not frames:
        return None
    poses_path = OUTPUT / "poses.json"
    best = None
    best_score = -1.0
    if poses_path.exists():
        try:
            poses = json.loads(poses_path.read_text())
        except Exception:
            poses = {}
        for name, info in poses.items():
            c = info.get("center_m") or []
            if len(c) < 3:
                continue
            x, y, z = c[0], c[1], c[2]
            score = abs(z) / (math.hypot(x, y) + 1e-6)
            if score > best_score:
                p = frames_dir / name
                if p.exists():
                    best_score = score
                    best = p
    if best is None:
        best = frames[len(frames) // 2]
    return best


def _video_worker(job, in_path):
    with WORK_LOCK:
        try:
            stl = RESULTS / f"{job['id']}.stl"
            log = ""

            _set_step(job, 0)
            rc, out = _run_stream(["scripts/02_extract_frames.py", in_path])
            log += out
            if rc != 0:
                _fail(job, f"Falha ao extrair frames: {out[-800:]}")
                return

            _set_step(job, 1)
            rc, out = _run_stream(["scripts/03_calibrate.py",
                                   "--board-mode", BOARD_MODE, "--layout-path", LAYOUT_PATH])
            log += out
            if rc != 0:
                _fail(job, f"Falha na calibração: {out[-800:]}")
                return

            _set_step(job, 2)
            rc, out = _run_stream(["scripts/04_detect_aruco.py",
                                   "--board-mode", BOARD_MODE, "--layout-path", LAYOUT_PATH])
            log += out
            if rc != 0:
                _fail(job, f"Falha na detecção: {out[-800:]}")
                return

            dense = bool(job.get("dense", True))

            if not dense:
                # Fallback CPU: relevo 2.5D a partir do melhor frame
                _set_step(job, 3)
                best = _pick_best_frame()
                if best is None:
                    _fail(job, "Nao encontrei frames para o relevo.")
                    return
                labelmap = {"Segmentando objeto": 4, "Gerando relevo": 5, "Exportando STL": 6}

                def on_photo(line):
                    m = re.search(r"STEP:\s*(.+)", line)
                    if m and m.group(1).strip() in labelmap:
                        _set_step(job, labelmap[m.group(1).strip()])

                rc, out = _run_stream([
                    "scripts/07_photo_relief.py", best,
                    "--board-mode", BOARD_MODE, "--layout-path", LAYOUT_PATH,
                    "--out", stl,
                ], on_photo)
                log += out
                if rc != 0 or not stl.exists():
                    _fail(job, f"Falha no relevo (fallback CPU): {out[-800:]}")
                    return
                checks = [{"label": "Modo", "value": "relevo 2.5D (CPU, sem GPU)", "ok": True}]
                checks += _photo_checks(out)
                _complete(job, f"/api/result/{stl.name}", checks)
                return

            _set_step(job, 3)

            def on_colmap(line):
                if line.startswith(">"):
                    low = line.lower()
                    txt = line.strip()
                    if "poisson_mesher" in low:
                        _set_step(job, 5, txt)
                    elif "patch_match_stereo" in low or "stereo_fusion" in low:
                        _set_step(job, 4, txt)
                    elif any(k in low for k in ("feature_extractor", "matcher", "mapper",
                                                "model_converter", "image_undistorter")):
                        _set_step(job, 3, txt)

            rc, out = _run_stream(["scripts/05_colmap.py"], on_colmap)
            log += out
            if rc != 0:
                hint = ""
                if "patch_match_stereo" in out and "CUDA" in out:
                    hint = " (reconstrução densa precisa de COLMAP com CUDA + GPU)"
                _fail(job, f"Falha no COLMAP: {out[-800:]}{hint}")
                return

            _set_step(job, 6)
            rc, out = _run_stream(["scripts/06_export_stl.py", "--out", stl])
            log += out
            if rc != 0 or not stl.exists():
                _fail(job, f"Falha ao exportar STL: {out[-800:]}")
                return

            _complete(job, f"/api/result/{stl.name}", _video_checks(log))
        except Exception as e:  # noqa: BLE001
            _fail(job, f"Erro: {e}")


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/status")
def status():
    ai = _ai_status()
    dense = _dense_available()
    return {
        "ok": ai["torch"] is not None and ai["transformers"] is not None,
        "ai": ai,
        "colmap": bool(shutil.which("colmap")),
        "dense": dense,
        "videoMode": "3d" if dense else "relief",
        "gpu": _gpu_available(),
        "boardMode": BOARD_MODE,
        "layoutPath": LAYOUT_PATH,
        "samModel": os.environ.get("SAM_MODEL", "facebook/sam-vit-base"),
        "depthModel": os.environ.get("DEPTH_MODEL", "depth-anything/Depth-Anything-V2-Small-hf"),
    }


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    name = file.filename or ""
    ctype = (file.content_type or "").lower()
    ext = os.path.splitext(name)[1].lower()
    is_image = ctype.startswith("image/") or ext in IMG_EXTS
    is_video = ctype.startswith("video/") or ext in VID_EXTS
    if not (is_image or is_video):
        raise HTTPException(status_code=400, detail="Envie uma foto ou um video.")

    job = _new_job("image" if is_image else "video", dense=_dense_available())
    if not ext:
        ext = ".jpg" if is_image else ".mp4"
    in_path = INPUT / f"upload_{job['id']}{ext}"
    in_path.write_bytes(await file.read())

    with JOBS_LOCK:
        JOBS[job["id"]] = job

    target = _photo_worker if is_image else _video_worker
    threading.Thread(target=target, args=(job, in_path), daemon=True).start()
    return {"jobId": job["id"]}


@app.get("/api/job/{job_id}")
def job_status(job_id: str):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job nao encontrado.")
        return copy.deepcopy(job)


@app.get("/api/result/{name}")
def result(name: str):
    p = (RESULTS / name).resolve()
    if p.parent != RESULTS.resolve() or not p.exists():
        raise HTTPException(status_code=404, detail="Arquivo nao encontrado.")
    return FileResponse(str(p), media_type="model/stl", filename=name)
