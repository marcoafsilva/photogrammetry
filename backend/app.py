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
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from typing import List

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
    "Gerando modelo 3D",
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
    "Gerando modelo 3D",
    "Exportando STL",
]

JOBS = {}
JOBS_LOCK = threading.Lock()
WORK_LOCK = threading.Lock()
COLMAP_TIMEOUT = int(os.environ.get("COLMAP_TIMEOUT", "7200"))

PRESETS = {
    "fast": {"target_frames": 50, "colmap_max_size": 800, "triposr_resolution": 96},
    "balanced": {"target_frames": 100, "colmap_max_size": 1200, "triposr_resolution": 128},
    "high": {"target_frames": 160, "colmap_max_size": 2000, "triposr_resolution": 192},
}


def _resolve_options(raw):
    try:
        o = json.loads(raw or "{}")
        if not isinstance(o, dict):
            o = {}
    except Exception:
        o = {}
    preset = str(o.get("preset", "balanced"))
    base = dict(PRESETS.get(preset, PRESETS["balanced"]))
    for k in ("target_frames", "colmap_max_size", "triposr_resolution"):
        if o.get(k) is not None:
            try:
                base[k] = int(o[k])
            except Exception:
                pass
    return base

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


def _single3d_available():
    try:
        import importlib.util
        return importlib.util.find_spec("tsr") is not None
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Controle dos jobs
# ---------------------------------------------------------------------------

def _new_job(kind, dense=True):
    if kind == "image":
        steps = list(PHOTO_STEPS)
    else:
        steps = list(VIDEO_STEPS if dense else VIDEO_FALLBACK_STEPS)
        if kind == "photos":
            steps[0] = "Preparando fotos"
    return {
        "id": uuid.uuid4().hex[:12],
        "kind": kind,
        "dense": bool(dense),
        "status": "running",
        "steps": [{"label": s, "state": "pending"} for s in steps],
        "detail": "",
        "progress": 0,
        "stepProgress": 0,
        "stlUrl": None,
        "checks": [],
        "error": None,
        "log": [],
        "_phase": None,
    }


def _job_log(job, line):
    s = line.strip()
    if not s:
        return
    if len(s) > 200:
        s = s[:200] + "..."
    with JOBS_LOCK:
        lg = job.setdefault("log", [])
        lg.append(s)
        if len(lg) > 200:
            del lg[:-200]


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
        job["stepProgress"] = 0
        job["_phase"] = None
        if detail is not None:
            job["detail"] = detail


def _set_phase(job, step, base, weight, tau, detail=None):
    with JOBS_LOCK:
        job["_phase"] = {
            "step": step, "base": base, "w": weight, "tau": tau,
            "frac": 0.0, "started": time.time(),
        }
        total = len(job["steps"])
        for i, st in enumerate(job["steps"]):
            if i < step:
                st["state"] = "done"
            elif i == step:
                st["state"] = "active"
            else:
                st["state"] = "pending"
        job["stepProgress"] = int(round(base * 100))
        job["progress"] = int(round(100.0 * (step + base) / max(1, total)))
        if detail is not None:
            job["detail"] = detail


def _set_phase_frac(job, frac):
    with JOBS_LOCK:
        ph = job.get("_phase")
        if ph:
            ph["frac"] = max(float(ph.get("frac", 0.0)), min(0.98, float(frac)))


def _complete(job, stl_url, checks):
    with JOBS_LOCK:
        for st in job["steps"]:
            st["state"] = "done"
        job["progress"] = 100
        job["stepProgress"] = 100
        job["status"] = "done"
        job["stlUrl"] = stl_url
        job["checks"] = checks
        job["detail"] = ""
        job["_phase"] = None


def _fail(job, message):
    with JOBS_LOCK:
        for st in job["steps"]:
            if st["state"] == "active":
                st["state"] = "error"
        job["status"] = "error"
        job["error"] = message
        job["_phase"] = None
        try:
            logs_dir = OUTPUT / "logs"
            logs_dir.mkdir(parents=True, exist_ok=True)
            with open(logs_dir / f"{job['id']}.log", "w") as f:
                f.write(message + "\n\n" + "\n".join(job.get("log") or []))
        except Exception:
            pass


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
        _reset_workdirs()
        try:
            stl = RESULTS / f"{job['id']}.stl"
            steps = PHOTO_STEPS

            def on_line(line):
                _job_log(job, line)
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


def _single3d_worker(job, in_path):
    with WORK_LOCK:
        _reset_workdirs()
        try:
            stl = RESULTS / f"{job['id']}.stl"

            def on_line(line):
                _job_log(job, line)
                m = re.search(r"STEP:\s*(.+)", line)
                if m:
                    label = m.group(1).strip()
                    labels = [st["label"] for st in job["steps"]]
                    if label in labels:
                        _set_step(job, labels.index(label))

            # 1) tenta 3D por IA (TripoSR)
            opt = job.get("options") or {}
            res = int(opt.get("triposr_resolution") or 128)
            rc, out = _run_stream([
                "scripts/08_photo_to_3d.py", in_path,
                "--board-mode", BOARD_MODE, "--layout-path", LAYOUT_PATH,
                "--resolution", str(res),
                "--out", stl,
            ], on_line)
            if rc == 0 and stl.exists():
                checks = [{"label": "Modo", "value": "3D IA (TripoSR, foto unica)", "ok": True}]
                checks += _photo_checks(out)
                if "TripoSR" in out:
                    checks.append({"label": "3D (IA)", "value": "TripoSR", "ok": True})
                _complete(job, f"/api/result/{stl.name}", checks)
                return

            # 2) fallback: relevo 2.5D (07)
            _set_step(job, 0)
            rc2, out2 = _run_stream([
                "scripts/07_photo_relief.py", in_path,
                "--board-mode", BOARD_MODE, "--layout-path", LAYOUT_PATH,
                "--out", stl,
            ], on_line)
            if rc2 != 0 or not stl.exists():
                _fail(job, f"Falha no 3D IA e no relevo: {out2[-800:]}")
                return
            checks = [{"label": "Modo", "value": "relevo 2.5D (fallback)", "ok": True}]
            err_lines = [ln.strip() for ln in out.strip().splitlines() if ln.strip()]
            err = err_lines[-1] if err_lines else f"rc={rc}"
            for ln in reversed(err_lines):
                low = ln.lower()
                if any(k in low for k in ("error", "traceback", "cuda", "out of memory",
                                          "killed", "exception", "panic", "segfault")):
                    err = ln
                    break
            checks.append({"label": "3D (IA)", "value": f"falhou: {err[:220]}", "ok": False})
            print("08_photo_to_3d falhou:", out[-1500:])
            checks += _photo_checks(out2)
            _complete(job, f"/api/result/{stl.name}", checks)
        except Exception as e:  # noqa: BLE001
            _fail(job, f"Erro: {e}")


def _reset_workdirs():
    """Limpa pastas de trabalho entre jobs (evita misturar frames/colmap antigos)."""
    try:
        for name in ("frames", "frames_masked", "colmap"):
            shutil.rmtree(OUTPUT / name, ignore_errors=True)
        for name in ("poses.json", "camera.json", "mesh.ply", "photo_topdown.png",
                     "photo_mask.png"):
            try:
                (OUTPUT / name).unlink()
            except FileNotFoundError:
                pass
    except Exception:
        pass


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
        _reset_workdirs()
        try:
            stl = RESULTS / f"{job['id']}.stl"
            log = ""

            _set_step(job, 0)
            photos = job.get("photos")
            if photos:
                frames_dir = OUTPUT / "frames"
                shutil.rmtree(frames_dir, ignore_errors=True)
                frames_dir.mkdir(parents=True, exist_ok=True)
                for i, ph in enumerate(photos):
                    ext = os.path.splitext(str(ph))[1].lower() or ".jpg"
                    shutil.copyfile(str(ph), frames_dir / f"photo_{i:05d}{ext}")
                out = f"{len(photos)} fotos prontas em {frames_dir}"
                rc = 0
                n_frames = len(photos)
            else:
                opt = job.get("options") or {}
                cmd02 = ["scripts/02_extract_frames.py", in_path]
                tf = int(opt.get("target_frames") or 0)
                if tf > 0:
                    cmd02 += ["--target-frames", str(tf)]
                rc, out = _run_stream(cmd02, lambda l: _job_log(job, l))
                if rc != 0:
                    _fail(job, f"Falha ao extrair frames: {out[-800:]}")
                    return
                m = re.search(r"(\d+) frames salvos", out)
                n_frames = int(m.group(1)) if m else 0
            log += out

            _set_step(job, 1)
            rc, out = _run_stream(["scripts/03_calibrate.py",
                                   "--board-mode", BOARD_MODE, "--layout-path", LAYOUT_PATH],
                                  lambda l: _job_log(job, l))
            log += out
            if rc != 0:
                _fail(job, f"Falha na calibração: {out[-800:]}")
                return

            _set_step(job, 2)
            rc, out = _run_stream(["scripts/04_detect_aruco.py",
                                   "--board-mode", BOARD_MODE, "--layout-path", LAYOUT_PATH],
                                  lambda l: _job_log(job, l))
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
                labelmap = {"Segmentando objeto": 4, "Gerando modelo 3D": 5, "Exportando STL": 6}

                def on_photo(line):
                    _job_log(job, line)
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

            # sub-etapas do COLMAP: (palavra-chave, step, base, peso, tau_seg)
            COLMAP_PHASES = [
                ("feature_extractor", 3, 0.00, 0.15, 8.0),
                ("exhaustive_matcher", 3, 0.15, 0.30, 8.0),
                ("mapper", 3, 0.45, 0.40, 20.0),
                ("model_converter", 3, 0.85, 0.08, 5.0),
                ("image_undistorter", 3, 0.93, 0.07, 8.0),
                ("patch_match_stereo", 4, 0.00, 0.80, 45.0),
                ("stereo_fusion", 4, 0.80, 0.20, 15.0),
                ("poisson_mesher", 5, 0.00, 1.00, 15.0),
            ]
            cur = {"kw": None}
            cnt = {"n": 0}

            def on_colmap(line):
                _job_log(job, line)
                if line.startswith(">"):
                    low = line.lower()
                    txt = line.strip()
                    for kw, step, base, w, tau in COLMAP_PHASES:
                        if kw in low:
                            cur["kw"] = kw
                            cnt["n"] = 0
                            _set_phase(job, step, base, w, tau, txt)
                            return
                    return
                kw = cur["kw"]
                if kw == "exhaustive_matcher":
                    mm = re.search(r"Matching block \[(\d+)/(\d+), (\d+)/(\d+)\]", line)
                    if mm:
                        a, A, b, B = map(int, mm.groups())
                        _set_phase_frac(job, ((a - 1) * B + b) / max(1, A * B))
                elif kw == "mapper":
                    if "Registering image" in line:
                        cnt["n"] += 1
                        if n_frames:
                            _set_phase_frac(job, min(0.95, cnt["n"] / n_frames))
                elif kw == "stereo_fusion":
                    if "Fusing" in line and n_frames:
                        cnt["n"] += 1
                        _set_phase_frac(job, min(0.95, cnt["n"] / n_frames))
                elif kw in ("feature_extractor", "image_undistorter", "patch_match_stereo"):
                    mm = re.search(r"\[(\d+)/(\d+)\]", line)
                    if mm:
                        _set_phase_frac(job, int(mm.group(1)) / max(1, int(mm.group(2))))

            opt = job.get("options") or {}
            cmd05 = ["scripts/05_colmap.py"]
            mis = int(opt.get("colmap_max_size") or 0)
            if mis > 0:
                cmd05 += ["--max-image-size", str(mis)]
            rc, out = _run_stream(cmd05, on_colmap, timeout=COLMAP_TIMEOUT)
            log += out
            if rc != 0:
                hint = ""
                if "patch_match_stereo" in out and "CUDA" in out:
                    hint = " (reconstrução densa precisa de COLMAP com CUDA + GPU)"
                _fail(job, f"Falha no COLMAP: {out[-800:]}{hint}")
                return

            _set_step(job, 6)
            rc, out = _run_stream(["scripts/06_export_stl.py", "--out", stl], lambda l: _job_log(job, l))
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
        "single3d": _single3d_available(),
        "gpu": _gpu_available(),
        "boardMode": BOARD_MODE,
        "layoutPath": LAYOUT_PATH,
        "samModel": os.environ.get("SAM_MODEL", "facebook/sam-vit-base"),
        "depthModel": os.environ.get("DEPTH_MODEL", "depth-anything/Depth-Anything-V2-Small-hf"),
    }


@app.post("/api/upload")
async def upload(files: List[UploadFile] = File(...), options: str = Form("{}")):
    if not files:
        raise HTTPException(status_code=400, detail="Nenhum arquivo enviado.")
    saved = []
    for f in files:
        name = f.filename or ""
        ctype = (f.content_type or "").lower()
        ext = os.path.splitext(name)[1].lower()
        is_image = ctype.startswith("image/") or ext in IMG_EXTS
        is_video = ctype.startswith("video/") or ext in VID_EXTS
        if not (is_image or is_video):
            raise HTTPException(status_code=400, detail="Envie fotos ou um video.")
        saved.append((ext, is_image, is_video, f))

    if len(saved) == 1 and saved[0][2]:
        kind = "video"
    elif all(s[1] for s in saved):
        kind = "image" if len(saved) == 1 else "photos"
    else:
        raise HTTPException(status_code=400, detail="Envie um video OU uma ou mais fotos.")

    job = _new_job(kind, dense=_dense_available())
    job["options"] = _resolve_options(options)
    paths = []
    for i, (ext, is_image, _is_video, f) in enumerate(saved):
        if not ext:
            ext = ".jpg" if is_image else ".mp4"
        p = INPUT / f"upload_{job['id']}_{i}{ext}"
        p.write_bytes(await f.read())
        paths.append(p)

    if kind == "photos":
        job["photos"] = [str(p) for p in paths]

    with JOBS_LOCK:
        JOBS[job["id"]] = job

    if kind == "image":
        target = _single3d_worker if _single3d_available() else _photo_worker
    else:
        target = _video_worker
    threading.Thread(target=target, args=(job, paths[0]), daemon=True).start()
    return {"jobId": job["id"]}


@app.get("/api/job/{job_id}")
def job_status(job_id: str):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job nao encontrado.")
        out = copy.deepcopy(job)
    if out.get("status") == "running" and out.get("_phase"):
        ph = out["_phase"]
        elapsed = max(0.0, time.time() - float(ph.get("started", time.time())))
        tau = float(ph.get("tau", 30.0)) or 30.0
        frac = max(float(ph.get("frac", 0.0)), 1.0 - math.exp(-elapsed / tau))
        frac = min(0.98, frac)
        sub = float(ph.get("base", 0.0)) + float(ph.get("w", 0.0)) * frac
        total = max(1, len(out.get("steps", [])))
        out["stepProgress"] = int(round(max(0.0, min(1.0, sub)) * 100))
        out["progress"] = int(round(100.0 * (float(ph.get("step", 0)) + sub) / total))
    out.pop("_phase", None)
    return out


@app.get("/api/result/{name}")
def result(name: str):
    p = (RESULTS / name).resolve()
    if p.parent != RESULTS.resolve() or not p.exists():
        raise HTTPException(status_code=404, detail="Arquivo nao encontrado.")
    return FileResponse(str(p), media_type="model/stl", filename=name)
