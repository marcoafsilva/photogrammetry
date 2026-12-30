"""Configuracao central do projeto.

Ajuste os valores aqui conforme o tapete que voce imprimir.
Todas as medidas fisicas estao em METROS.
"""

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
    "min_markers_pose": 4,          # minimo de marcadores para estimar pose
    "min_markers_mask": 10,         # minimo para considerar o quadro completo e mascarar
    "mask_dilate_px": 30,           # quantos px dilatar a mascara do tapete
}

# ---------------------------------------------------------------------------
# Extracao de frames
# ---------------------------------------------------------------------------
FRAMES = {
    "stride": 3,                    # usa 1 frame a cada N (reduz frames quase iguais)
    "max_frames": 200,              # limite de frames (0 = sem limite)
}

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
