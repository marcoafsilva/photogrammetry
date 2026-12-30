"""Stub do `rembg`.

O TripoSR importa `rembg` no topo de `tsr/utils.py`, mas nos nao usamos o corte
de fundo dele (usamos a mascara do SAM/GrabCut). Este modulo satisfaz o import
sem carregar o onnxruntime (que causava crash nativo).
"""


def remove(*args, **kwargs):
    raise RuntimeError("rembg desabilitado (usando mascara propria)")


def new_session(*args, **kwargs):
    raise RuntimeError("rembg desabilitado (usando mascara propria)")
