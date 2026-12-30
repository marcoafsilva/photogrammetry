FROM python:3.11-slim

# libs de sistema; colmap e opcional (melhor esforco) para o fluxo de video
RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 \
    && (apt-get install -y --no-install-recommends colmap || echo "colmap nao instalado via apt") \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt ./backend/requirements.txt
COPY requirements-ai.txt ./

# Torch: CPU por padrao (imagem bem menor). Para GPU, compile com:
#   --build-arg TORCH_INDEX=https://download.pytorch.org/whl/cu124
ARG TORCH_INDEX=https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir torch --index-url ${TORCH_INDEX} \
    && pip install --no-cache-dir \
        numpy opencv-contrib-python-headless trimesh \
        -r backend/requirements.txt \
        -r requirements-ai.txt

COPY . .

ENV QT_QPA_PLATFORM=offscreen

EXPOSE 8000
CMD ["uvicorn", "backend.app:app", "--host", "0.0.0.0", "--port", "8000"]
