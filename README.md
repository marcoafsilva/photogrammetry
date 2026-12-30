# Fotogrametria com ArUco

Reconstrução 3D de objetos reais usando um tapete de marcadores ArUco como
referência de **escala real** e de **posição da câmera**. Você filma o objeto
girando sobre o tapete, e o pipeline gera um arquivo **STL** pronto para
impressão 3D.

## Como funciona (resumo)

```
vídeo ──► frames ──► detecta ArUco + estima pose da câmera (em metros)
                         │
                         ├──► mascara o tapete (fundo)
                         │
                         └──► COLMAP (SfM + reconstrução densa + malha)
                                        │
                                        └──► aplica a escala real ──► STL
```

Os marcadores têm tamanho físico conhecido (ex.: 35 mm). Com isso, o pipeline
sabe a distância exata entre a câmera e o tapete em cada frame, o que dá a
**escala em metros** ao modelo final.

## Foto única (relevo 2.5D)

Fotogrametria precisa de múltiplos pontos de vista, então **uma foto não gera
volume real**. Mas dá pra gerar um **relevo 2.5D** (silhueta extrudada) em
escala métrica:

```bash
python scripts/07_photo_relief.py foto.jpg
python scripts/07_photo_relief.py foto.jpg --board-mode layout \
    --layout-path test_data/layout_ring9.json --thickness-mm 3
```

O script detecta as tags, estima pose/escala (e o foco a partir da homografia,
ou use `--focal-px N` / `--camera camera.json`), retifica a foto para a vista de
cima em escala métrica, segmenta o objeto e gera `output/relief.stl`. Salva
`output/photo_topdown.png` e `output/photo_mask.png` para conferência.

### IA opcional (SAM + Depth Anything)

Se instalar as dependências de IA, o script usa automaticamente:

- **SAM** para segmentar o objeto (substitui o GrabCut);
- **Depth Anything V2** para o relevo ter **altura real** (placa em relevo) em
  vez de extrusão plana.

```bash
pip install -r requirements-ai.txt   # torch (+CUDA), transformers, pillow
python scripts/07_photo_relief.py foto.jpg
```

Flags: `--no-ai` (força o modo clássico), `--flat` (força relevo plano),
`--relief-height-mm 8`, `--depth-grid-mm 2`, `--invert-depth`,
`--sam-model`, `--depth-model`. Sem as libs de IA, cai automaticamente no
método clássico (GrabCut + extrusão).

Serve para peças "chapadas". Para volumes reais, use o fluxo de vídeo (COLMAP).

## Dois modos: tapete (grade) ou tags livres

- **`grid`** (padrão): um tapete único com os marcadores em grade fixa.
- **`layout`**: tags **individuais em posições livres**, cada uma com sua
  posição (x, y) medida e registrada em `layout.json`.

Para usar o modo `layout`:

```bash
python scripts/00_generate_layout.py --preset ring --count 10 --radius-mm 150
```

Isso gera `layout.json` (posições em metros) e `output/layout_sheet.png`
(folha imprimível com as tags já posicionadas). Depois, em `config.py`:

```python
BOARD_MODE = "layout"
```

As tags individuais (PNG ou STL) podem ser baixadas pelo site (aba
"Baixar tags"), e o `layout.json` pode ser editado à mão se você quiser
posicionar as tags em qualquer lugar, medindo a distância de cada uma.

## Requisitos

- **Python 3.10–3.12** (Windows, Mac ou Linux)
- **COLMAP 3.7+** (com o comando `poisson_mesher`) — [download das versões pré-compiladas](https://github.com/colmap/colmap/releases)
- **Impressora** (para imprimir o tapete) e um **celular** para filmar

### Instalando o Python e as bibliotecas

```bash
pip install -r requirements.txt
```

### Instalando o COLMAP (Windows)

1. Baixe o `.zip` da última release do COLMAP.
2. Extraia para uma pasta (ex.: `C:\colmap`).
3. Adicione a pasta ao `PATH` (o executável é o `COLMAP.bat`).
   - Ou passe o caminho na hora de rodar: `--colmap C:\colmap\COLMAP.bat`.

> Se o COLMAP não usar a GPU, use `--cpu` (mais lento, mas funciona).

## Uso (passo a passo)

### 1. Gerar e imprimir o tapete

```bash
python scripts/01_generate_board.py
```

- Imprima `output/board.png` em **tamanho real (100%)**, sem redimensionar.
- As medidas ficam em `output/board_info.json` (confira com uma régua).
- Ajuste `BOARD` no `config.py` se mudar o tamanho dos marcadores.

### 2. Filmar o objeto

- Coloque o objeto **em cima do tapete**.
- Filme girando o celular **em volta do objeto** (ou gire o objeto), mantendo
  o tapete visível no enquadramento na maior parte do tempo.
- Grave um segundo trecho (10–20 s) só do **tapete vazio**, movendo o celular
  em vários ângulos — serve para calibrar a câmera.
- Salve como `input/video.mp4` e `input/calib.mp4` (ou ajuste em `config.py`).

> **Importante:** o objeto precisa de textura. Se ele for liso (sem detalhes),
> borrife levemente uma "pintura" de pontos ou use um objeto texturizado.

### 3. Extrair frames

```bash
python scripts/02_extract_frames.py input/video.mp4
```

### 4. Calibrar a câmera

```bash
python scripts/03_calibrate.py --frames-dir output/frames
```

> Para calibrar, use frames com o tapete bem visível. Se filmou o tapete vazio
> num vídeo separado, extraia os frames dele e aponte `--frames-dir` para eles.

### 5. Detectar o tapete + estimar pose + mascarar

```bash
python scripts/04_detect_aruco.py
```

Gera `output/poses.json` (pose por frame, em metros) e
`output/frames_masked/` (frames com o tapete apagado).

### 6. Reconstruir com COLMAP

```bash
python scripts/05_colmap.py
```

### 7. Aplicar escala e exportar o STL

```bash
python scripts/06_export_stl.py
```

O resultado fica em `output/model.stl`, em **metros**.

## Dicas para bons resultados

- **Iluminação** uniforme e sem sombras fortes.
- **Foco** no tapete/objeto; evite tremor e motion blur.
- Gire devagar e cubra todos os ângulos (inclusive de cima).
- Quanto mais marcadores do tapete visíveis, melhor a escala e a pose.
- Se o objeto for liso, adicione textura (tinta spray levemente, pontos, etc.).

## Estrutura do projeto

```
config.py               # configurações (tamanho do tapete, pastas, etc.)
src/aruco.py            # funções compartilhadas de ArUco
src/relief.py           # geometria do relevo (extrusão / heightmap) + STL
src/ai.py               # integração opcional de IA (SAM + Depth Anything)
src/synthetic.py        # utilidades de cenas sintéticas (testes)
scripts/
  00_generate_layout.py # gera layout livre (layout.json + folha)
  01_generate_board.py  # gera o tapete para impressão
  02_extract_frames.py  # vídeo -> frames
  03_calibrate.py       # calibração da câmera
  04_detect_aruco.py    # detecção + pose + máscara
  05_colmap.py          # COLMAP (SfM + denso + malha)
  06_export_stl.py      # escala real + STL
  07_photo_relief.py    # foto única -> relevo 2.5D (STL)
```

## Docker (site + backend com IA)

O `docker-compose.yml` sobe dois serviços (rede interna + Traefik no `scanner3d.homelab`):

- **scanner3d** — frontend React servido por nginx (faz proxy de `/api` → backend).
- **backend** — FastAPI com Python + OpenCV + **PyTorch/transformers (SAM + Depth Anything)**,
  instala `requirements.txt`/`requirements-ai.txt` na imagem. Roda o pipeline
  (`07_photo_relief.py` para foto; `02..06` para vídeo) e devolve o STL + as
  **verificações** exibidas no site.

```bash
docker network create dev   # uma vez
./up.sh                     # detecta GPU NVIDIA e compila com CUDA ou CPU
```

O `./up.sh` verifica se há **GPU NVIDIA acessível pelo Docker** (driver +
NVIDIA Container Toolkit):
- **com GPU**: compila com torch CUDA e usa a GPU (`docker-compose.gpu.yml`);
- **sem GPU**: compila com torch **CPU** (imagem bem menor, ~1,5 GB).

CUDA **não é obrigatório** — o código já usa a GPU quando disponível e cai no
CPU sozinho (`torch.cuda.is_available()`); o site mostra GPU/CPU no status.
O build manual é `docker compose up -d --build` (CPU por padrão); para forçar
CUDA: `TORCH_INDEX=https://download.pytorch.org/whl/cu124 docker compose -f
docker-compose.yml -f docker-compose.gpu.yml up -d --build`.

Configuração do backend por variáveis de ambiente (no compose):
`BOARD_MODE` (`grid`/`layout`) e `LAYOUT_PATH` (ex.: `test_data/layout_ring9.json`).

O site mostra um **status** (IA ativa · SAM + Depth Anything · GPU/CPU) e, ao
finalizar, as **verificações** do processamento (Segmentação: SAM, Relevo:
Depth Anything, Tags detectadas, etc.).

### Adaptação automática ao hardware

O backend detecta os recursos sozinho e escolhe o melhor caminho:

- **GPU/CUDA disponível** → IA na GPU e vídeo em 3D (COLMAP denso).
- **Só CPU** → IA roda em CPU (torch CPU) e, como o COLMAP denso exige CUDA,
  o **vídeo cai automaticamente num relevo 2.5D** (melhor frame + SAM/Depth).
  A **foto** sempre funciona (relevo 2.5D com SAM + Depth).

## Limitações / próximos passos

- A malha pode incluir sobras do fundo; recorte em um slicer ou no Blender.
- A segmentação (remover o tapete) é simples; objetos com base larga podem
  perder a parte de baixo.
- Para resultados profissionais, avalie o **OpenMVS** no lugar do
  `poisson_mesher`, ou o **Gaussian Splatting** para cenas mais complexas.
