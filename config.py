"""Configuracao central do projeto.

Ajuste os valores aqui conforme o tapete que voce imprimir.
Todas as medidas fisicas estao em METROS.
"""

import os


def _env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except Exception:
        return default


def _env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except Exception:
        return default


def _env_bool(name, default):
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on", "sim")


# ---------------------------------------------------------------------------
# Perfis de processamento (qualidade x velocidade)
# ---------------------------------------------------------------------------
# Escolha com a env SCAN3D_PROFILE = fast | balanced | high
PROFILE = os.environ.get("SCAN3D_PROFILE", "balanced").strip().lower()

PROFILES = {
    "fast": {
        "frame_stride": 6,      # 1 frame a cada 6 (menos frames = matching muito mais rapido)
        "max_frames": 50,
        "matcher": "sequential",
        "matcher_overlap": 10,
        "dense_max_size": 640,  # densa em resolucao menor (mais rapida/menos VRAM)
        "geom_consistency": False,
        "triposr_resolution": 96,
        "depth_grid_mm": 3.0,
    },
    "balanced": {
        "frame_stride": 4,
        "max_frames": 80,
        "matcher": "sequential",
        "matcher_overlap": 15,
        "dense_max_size": 800,
        "geom_consistency": True,
        "triposr_resolution": 128,
        "depth_grid_mm": 2.0,
    },
    "high": {
        "frame_stride": 2,
        "max_frames": 200,
        "matcher": "exhaustive",
        "matcher_overlap": 20,
        "dense_max_size": 1200,
        "geom_consistency": True,
        "triposr_resolution": 160,
        "depth_grid_mm": 1.5,
    },
}

_P = dict(PROFILES.get(PROFILE, PROFILES["balanced"]))
# overrides individuais por variavel de ambiente
_P["frame_stride"] = _env_int("FRAME_STRIDE", _P["frame_stride"])
_P["max_frames"] = _env_int("MAX_FRAMES", _P["max_frames"])
_P["matcher"] = os.environ.get("COLMAP_MATCHER", _P["matcher"]).strip().lower()
_P["matcher_overlap"] = _env_int("COLMAP_MATCHER_OVERLAP", _P["matcher_overlap"])
_P["dense_max_size"] = _env_int("COLMAP_DENSE_MAX_SIZE", _P["dense_max_size"])
_P["geom_consistency"] = _env_bool("COLMAP_GEOM_CONSISTENCY", _P["geom_consistency"])
_P["triposr_resolution"] = _env_int("TRIPOSR_RESOLUTION", _P["triposr_resolution"])
_P["depth_grid_mm"] = _env_float("DEPTH_GRID_MM", _P["depth_grid_mm"])

# ---------------------------------------------------------------------------
# Modo do tabuleiro/tags
# ---------------------------------------------------------------------------
# "grid"   -> tapete unico com marcadores em grade fixa (usa BOARD abaixo)
# "layout" -> tags individuais em posicoes livres (usa LAYOUT_PATH)
BOARD_MODE = "grid"
LAYOUT_PATH = "layout.json"

# ---------------------------------------------------------------------------
# Tapete de ArUco (o "alvo" impresso que fica em volta do objeto)
# ---------------------------------------------------------------------------
BOARD = {
    "dictionary": "DICT_4X4_50",   # dicionario de marcadores
    "markers_x": 5,                 # marcadores na horizontal
    "markers_y": 7,                 # marcadores na vertical
    "marker_length_m": 0.035,       # tamanho fisico de UM marcador (inclui a borda preta)
    "marker_separation_m": 0.0175,  # espaco entre um marcador e outro
    "dpi": 300,                     # resolucao da imagem gerada para impressao
    "margin_mm": 15,                # margem branca em volta do tapete
}

# ---------------------------------------------------------------------------
# Deteccao
# ---------------------------------------------------------------------------
DETECTION = {
    "min_markers_pose": 4,
    "min_markers_mask": 10,
    "mask_dilate_px": 30,
}

# ---------------------------------------------------------------------------
# Extracao de frames (derivado do perfil)
# ---------------------------------------------------------------------------
FRAMES = {
    "stride": _P["frame_stride"],
    "max_frames": _P["max_frames"],
}

# ---------------------------------------------------------------------------
# COLMAP / reconstrucao multipla (derivado do perfil)
# ---------------------------------------------------------------------------
COLMAP = {
    "matcher": _P["matcher"],
    "overlap": _P["matcher_overlap"],
    "dense_max_size": _P["dense_max_size"],
    "geom_consistency": _P["geom_consistency"],
}

# TripoSR (foto unica -> 3D)
TRIPOSR = {"resolution": _P["triposr_resolution"]}

# Relevo 2.5D (foto/video fallback)
RELIEF = {"depth_grid_mm": _P["depth_grid_mm"]}

# ---------------------------------------------------------------------------
# Pastas do projeto (relativas a raiz do projeto)
# ---------------------------------------------------------------------------
PATHS = {
    "input_video": "input/video.mp4",
    "frames": "output/frames",
    "frames_masked": "output/frames_masked",
    "calib_video": "input/calib.mp4",
    "camera_json": "output/camera.json",
    "poses_json": "output/poses.json",
    "board_png": "output/board.png",
    "board_info_json": "output/board_info.json",
    "colmap_database": "output/colmap/database.db",
    "colmap_sparse": "output/colmap/sparse",
    "colmap_dense": "output/colmap/dense",
    "fused_ply": "output/colmap/dense/fused.ply",
    "mesh_ply": "output/mesh.ply",
    "stl": "output/model.stl",
}
