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
BOARD_MODE="${BOARD_MODE:-layout}"
LAYOUT_PATH="${LAYOUT_PATH:-test_data/layout_ring9.json}"

echo ">> container engine: $ENGINE"
"$ENGINE" build -t "$IMAGE" -f backend/Dockerfile.gpu .

"$ENGINE" rm -f "$NAME" >/dev/null 2>&1 || true

if [ "$ENGINE" = "docker" ]; then
  GPU_ARGS="--gpus all"
else
  GPU_ARGS="--device nvidia.com/gpu=all"
fi

echo ">> subindo container com GPU"
"$ENGINE" run -d --name "$NAME" --restart unless-stopped \
  -p "${PORT}:8000" \
  $GPU_ARGS \
  -e "BOARD_MODE=${BOARD_MODE}" \
  -e "LAYOUT_PATH=${LAYOUT_PATH}" \
  "$IMAGE"

echo "Backend GPU rodando em http://localhost:${PORT}"
