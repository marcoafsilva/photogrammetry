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

## Docker — site no homelab + backend GPU no Bazzite (opção B)

Arquitetura dividida:

- **Homelab** (`docker-compose.yml`):
  - **scanner3d** — frontend React/nginx atrás do Traefik (`scanner3d.homelab`).
  - **gateway** — pequeno serviço (rede host) que responde o status do Bazzite,
    manda **Wake-on-LAN** e faz proxy de `/api` para o backend GPU.
- **Bazzite (PC com a RTX 3050, Podman)** (`docker-compose.gpu-node.yml`):
  - **backend** — FastAPI + COLMAP **compilado com CUDA** + PyTorch CUDA + IA
    (SAM + Depth Anything). Porta 8000, GPU via CDI (`nvidia.com/gpu=all`).

Por que dividir: a reconstrução densa (3D de vídeo) do COLMAP exige CUDA. O
homelab é só CPU (gera relevo 2.5D) e a GPU fica no Bazzite.

### 1) Homelab

No `docker-compose.yml`, serviço `gateway`, configure:
- `GPU_BACKEND_URL=http://<ip-do-bazzite>:8000`
- `WOL_MAC=<MAC da placa de rede do Bazzite>`
- `WOL_BROADCAST=192.168.x.255` (broadcast da sua rede)

```bash
docker network create dev   # uma vez
docker compose up -d --build
```

### 2) Bazzite (Podman)

```bash
./gpu-node.sh
```

Usa `podman build` + `podman run` direto (não precisa de compose). Equivalente com compose, se você tiver `podman-compose`/plugin de compose:

```bash
podman compose -f docker-compose.gpu-node.yml up -d --build
```

O primeiro build compila o COLMAP com CUDA (~30–40 min) e gera uma imagem grande.
Para o container continuar rodando após logout (rootless), rode uma vez:
`loginctl enable-linger $USER`.

O site mostra **GPU (Bazzite) offline** + botão **Ligar (Wake-on-LAN)** quando o
Bazzite está desligado; ao ligar, mostra **IA ativa · GPU · vídeo: 3D (GPU)**.
O Wake-on-LAN precisa estar habilitado na BIOS/placa de rede do Bazzite.

Configuração do backend: `BOARD_MODE` (`grid`/`layout`) e `LAYOUT_PATH`
(ex.: `test_data/layout_ring9.json`). `SCAN3D_AI=0` desliga a IA.

### Adaptação automática ao hardware

O backend detecta os recursos e o tipo de entrada sozinho e escolhe o melhor caminho:

- **1 foto** → **3D por IA (TripoSR)** com escala pelas tags; se a IA 3D
  não estiver disponível/falhar, cai no **relevo 2.5D** (SAM + Depth).
- **várias fotos** ou **vídeo** → **3D multi-view (COLMAP)**; a reconstrução
  densa usa a GPU (CUDA). Sem GPU/CUDA, cai no relevo 2.5D (melhor frame).
- **tags** (grid/anel/livre) são detectadas automaticamente em todos os casos.
- As **fotos** podem ser 1 ou várias no mesmo campo de upload.

## Limitações / próximos passos

- A malha pode incluir sobras do fundo; recorte em um slicer ou no Blender.
- A segmentação (remover o tapete) é simples; objetos com base larga podem
  perder a parte de baixo.
- Para resultados profissionais, avalie o **OpenMVS** no lugar do
  `poisson_mesher`, ou o **Gaussian Splatting** para cenas mais complexas.
