#!/usr/bin/env bash
# Sobe o backend GPU como container (Docker ou Podman), SEM instalar nada no host.
# Uso: ./gpu-node.sh [--prune] [--no-build]
#   --prune     limpa imagens/camadas orfas antes (libera espaco, mas perde cache)
#   --no-build  nao recompila a imagem (so recria o container)
set -euo pipefail
cd "$(dirname "$0")"

if command -v docker >/dev/null 2>&1; then
  ENGINE=docker
elif command -v podman >/dev/null 2>&1; then
  ENGINE=podman
else
  echo "nem docker nem podman encontrados" >&2
  exit 1
fi

PRUNE=0
BUILD=1
for arg in "$@"; do
  case "$arg" in
    --prune) PRUNE=1 ;;
    --no-build) BUILD=0 ;;
  esac
done

IMAGE=scanner3d-backend-gpu:latest
NAME=scanner3d-backend
PORT="${PORT:-8000}"
BOARD_MODE="${BOARD_MODE:-grid}"
LAYOUT_PATH="${LAYOUT_PATH:-}"
CACHE_DIR="${CACHE_DIR:-$HOME/.cache/scanner3d}"

echo ">> container engine: $ENGINE"
mkdir -p "$CACHE_DIR"
echo ">> cache de modelos (no host): $CACHE_DIR"

if [ "$PRUNE" = "1" ]; then
  echo ">> limpando imagens/camadas orfas (vai perder cache de build)..."
  "$ENGINE" container prune -f >/dev/null 2>&1 || true
  "$ENGINE" image prune -f >/dev/null 2>&1 || true
  df -h "$(dirname "$CACHE_DIR")" 2>/dev/null | tail -1 || true
fi

if [ "$BUILD" = "1" ]; then
  echo ">> build da imagem GPU (COLMAP CUDA + torch CUDA + TripoSR)"
  "$ENGINE" build -t "$IMAGE" -f backend/Dockerfile.gpu .
fi

"$ENGINE" rm -f "$NAME" >/dev/null 2>&1 || true

if [ "$ENGINE" = "docker" ]; then
  GPU_ARGS="--gpus all"
else
  GPU_ARGS="--device nvidia.com/gpu=all --security-opt label=disable"
fi

echo ">> subindo container com GPU"
"$ENGINE" run -d --name "$NAME" --restart unless-stopped \
  -p "${PORT}:8000" \
  $GPU_ARGS \
  -v "${CACHE_DIR}:/cache" \
  -e "BOARD_MODE=${BOARD_MODE}" \
  -e "LAYOUT_PATH=${LAYOUT_PATH}" \
  -e "HF_HOME=/cache/huggingface" \
  -e "U2NET_HOME=/cache/u2net" \
  -e "PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True" \
  -e "COLMAP_TIMEOUT=${COLMAP_TIMEOUT:-7200}" \
  "$IMAGE"

echo ">> checando GPU dentro do container:"
"$ENGINE" exec "$NAME" python3 -c "import sys; sys.path.insert(0,'/app'); from backend import app; print('gpu=', app._gpu_available(), 'colmap_cuda=', app._colmap_has_cuda(), 'dense=', app._dense_available())" || true

echo "Pronto: http://localhost:${PORT}"
echo "O 1o processamento baixa os modelos de IA para $CACHE_DIR (~2,5 GB)."
echo "Dica: so use '--prune' se faltar espaco; '--no-build' recria o container sem recompilar."
