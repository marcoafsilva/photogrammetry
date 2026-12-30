"""Single-image -> 3D com TripoSR (opcional; precisa do pacote `tsr`)."""

import importlib.util

import numpy as np

_model = None


def triposr_available():
    try:
        return importlib.util.find_spec("tsr") is not None
    except Exception:
        return False


def _get_model():
    global _model
    if _model is None:
        import torch
        from tsr.system import TSR
        device = "cuda" if torch.cuda.is_available() else "cpu"
        model = TSR.from_pretrained(
            "stabilityai/TripoSR", config_name="config.yaml", weight_name="model.ckpt"
        )
        model.renderer.set_chunk_size(8192)
        model.to(device)
        _model = (model, device)
    return _model


def image_to_mesh(image_path, mask=None, resolution=256):
    """Gera uma malha (trimesh.Trimesh) a partir de uma unica imagem.

    mask: mascara bool (H,W) do objeto na imagem original (opcional). Se dada,
    o fundo fica transparente sem precisar de rembg/onnxruntime.
    """
    import torch
    from PIL import Image

    model, device = _get_model()
    rgb = np.array(Image.open(image_path).convert("RGB"))
    if mask is not None and mask.shape[:2] == rgb.shape[:2]:
        alpha = mask.astype(np.uint8) * 255
        image = Image.fromarray(np.dstack([rgb, alpha]), mode="RGBA")
    else:
        image = Image.fromarray(rgb)

    try:
        from tsr.utils import resize_foreground
        image = resize_foreground(image, 0.85)
    except Exception:
        pass

    arr = np.array(image).astype(np.float32) / 255.0
    if arr.shape[2] == 4:
        arr = arr[:, :, :3] * arr[:, :, 3:4] + (1.0 - arr[:, :, 3:4]) * 0.5
    image = Image.fromarray((arr * 255.0).astype(np.uint8))

    with torch.no_grad():
        scene_codes = model([image], device=device)

    res = int(resolution)
    last_err = None
    for _ in range(4):
        if device == "cuda":
            torch.cuda.empty_cache()
        try:
            meshes = model.extract_mesh(scene_codes, False, resolution=res)
            return meshes[0]
        except RuntimeError as e:
            if "out of memory" in str(e).lower() and res > 64:
                last_err = e
                res = max(64, res // 2)
                continue
            raise
    raise last_err if last_err else RuntimeError("Falha ao extrair a malha")
