#!/usr/bin/env bash
# Sobe o backend GPU como container (Docker ou Podman), SEM instalar nada no host.
# Uso: ./gpu-node.sh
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

IMAGE=scanner3d-backend-gpu:latest
NAME=scanner3d-backend
PORT="${PORT:-8000}"
BOARD_MODE="${BOARD_MODE:-grid}"
LAYOUT_PATH="${LAYOUT_PATH:-}"

echo ">> container engine: $ENGINE"
"$ENGINE" build -t "$IMAGE" -f backend/Dockerfile.gpu .

"$ENGINE" rm -f "$NAME" >/dev/null 2>&1 || true

if [ "$ENGINE" = "docker" ]; then
  GPU_ARGS="--gpus all"
else
  # Bazzite: CDI + SELinux pode bloquear acesso aos /dev/nvidia* (rootless)
  GPU_ARGS="--device nvidia.com/gpu=all --security-opt label=disable"
fi

echo ">> subindo container com GPU"
"$ENGINE" run -d --name "$NAME" --restart unless-stopped \
  -p "${PORT}:8000" \
  $GPU_ARGS \
  -e "BOARD_MODE=${BOARD_MODE}" \
  -e "LAYOUT_PATH=${LAYOUT_PATH}" \
  "$IMAGE"

echo ">> checando GPU dentro do container:"
"$ENGINE" exec "$NAME" python3 -c "import sys; sys.path.insert(0,'/app'); from backend import app; print('gpu=', app._gpu_available(), 'colmap_cuda=', app._colmap_has_cuda(), 'dense=', app._dense_available())" || true

echo "Backend GPU rodando em http://localhost:${PORT}"
