"""Integracao opcional com IA: segmentacao (SAM) e profundidade (Depth Anything).

Dependencias opcionais (ver requirements-ai.txt):
    torch  (de preferencia com CUDA)
    transformers
    pillow

Tudo e importado de forma preguicosa: se nao estiver instalado, as funcoes
levantam excecao e o pipeline cai no metodo classico (GrabCut / relevo plano).
Para desligar a IA de vez, defina SCAN3D_AI=0.
"""

import os

import cv2
import numpy as np

# limites de tempo para downloads do HuggingFace (evita travar o pipeline)
os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")
os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "30")


def _torch():
    try:
        import torch
        return torch
    except Exception:
        return None


def ai_available():
    if os.environ.get("SCAN3D_AI", "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    if _torch() is None:
        return False
    try:
        import transformers  # noqa: F401
        import PIL  # noqa: F401
        return True
    except Exception:
        return False


def _device_str():
    torch = _torch()
    return "cuda" if (torch is not None and torch.cuda.is_available()) else "cpu"


_sam_state = None
_sam_failed = None
_depth_state = None
_depth_failed = None


def segment_sam(image_bgr, box, model_id=None):
    """Segmenta o objeto dentro de box=(x0,y0,x1,y1) usando SAM (transformers).

    Retorna mascara bool (H,W). Requer torch + transformers + pillow.
    """
    global _sam_state, _sam_failed
    torch = _torch()
    if torch is None:
        raise RuntimeError("torch nao instalado")
    from transformers import SamModel, SamProcessor

    mid = model_id or os.environ.get("SAM_MODEL", "facebook/sam-vit-base")
    if _sam_state is None or _sam_state[2] != mid:
        if _sam_failed == mid:
            raise RuntimeError("SAM indisponivel (falhou ao carregar antes)")
        try:
            device = _device_str()
            model = SamModel.from_pretrained(mid)
            processor = SamProcessor.from_pretrained(mid)
            model.to(device)
            model.eval()
            _sam_state = (model, processor, mid, device)
        except Exception:
            _sam_failed = mid
            raise
    model, processor, _, device = _sam_state

    image_rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
    x0, y0, x1, y1 = [float(v) for v in box]
    inputs = processor(
        images=image_rgb,
        input_boxes=[[[x0, y0, x1, y1]]],
        return_tensors="pt",
    ).to(device)
    with torch.no_grad():
        outputs = model(**inputs)

    masks = processor.image_processor.post_process_masks(
        outputs.pred_masks.cpu(),
        inputs["original_sizes"].cpu(),
        inputs["reshaped_input_sizes"].cpu(),
    )
    iou = outputs.iou_scores.cpu().numpy().reshape(-1, 3)
    best = int(np.argmax(iou))
    bi, mi = divmod(best, 3)
    m = masks[0].float().cpu().numpy()
    m = m.reshape(-1, 3, m.shape[-2], m.shape[-1])
    mask = m[bi, mi] > 0.0
    H0, W0 = image_bgr.shape[:2]
    if mask.shape != (H0, W0):
        mask = cv2.resize(mask.astype(np.uint8), (W0, H0),
                          interpolation=cv2.INTER_NEAREST) > 0
    return mask


def estimate_depth(image_bgr, model_id=None):
    """Estima profundidade relativa (Depth Anything) -> array float (H,W)."""
    global _depth_state, _depth_failed
    torch = _torch()
    if torch is None:
        raise RuntimeError("torch nao instalado")
    from transformers import pipeline
    from PIL import Image

    mid = model_id or os.environ.get("DEPTH_MODEL", "depth-anything/Depth-Anything-V2-Small-hf")
    if _depth_state is None or _depth_state[1] != mid:
        if _depth_failed == mid:
            raise RuntimeError("Depth indisponivel (falhou ao carregar antes)")
        try:
            device = 0 if torch.cuda.is_available() else -1
            pipe = pipeline("depth-estimation", model=mid, device=device)
            _depth_state = (pipe, mid)
        except Exception:
            _depth_failed = mid
            raise
    pipe, _ = _depth_state

    rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
    res = pipe(Image.fromarray(rgb))
    d = res["predicted_depth"]
    if hasattr(d, "detach"):
        d = d.detach().cpu().numpy()
    d = np.asarray(d, dtype=np.float32).squeeze()
    if d.ndim != 2:
        d = d.reshape(d.shape[-2:])
    H0, W0 = image_bgr.shape[:2]
    if d.shape != (H0, W0):
        d = cv2.resize(d, (W0, H0))
    return d
