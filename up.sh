#!/usr/bin/env bash
# Sobe o projeto detectando se ha GPU NVIDIA acessivel pelo Docker.
#   - com GPU (driver + NVIDIA Container Toolkit): compila com CUDA e usa a GPU
#   - sem GPU: compila com torch CPU (imagem bem menor)
set -euo pipefail
cd "$(dirname "$0")"

has_nvidia_gpu() {
  command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1
}

docker_has_nvidia() {
  docker info 2>/dev/null | grep -qi nvidia
}

if has_nvidia_gpu && docker_has_nvidia; then
  echo "GPU NVIDIA + runtime detectados: compilando com CUDA (imagem maior)."
  export TORCH_INDEX="${TORCH_INDEX:-https://download.pytorch.org/whl/cu124}"
  docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
else
  echo "Sem GPU NVIDIA acessivel pelo Docker: usando torch CPU (imagem menor)."
  if has_nvidia_gpu; then
    echo "  (GPU detectada, mas falta o NVIDIA Container Toolkit no Docker.)"
  fi
  export TORCH_INDEX="${TORCH_INDEX:-https://download.pytorch.org/whl/cpu}"
  docker compose up -d --build
fi
