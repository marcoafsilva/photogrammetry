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
scripts/
  00_generate_layout.py # gera layout livre (layout.json + folha)
  01_generate_board.py  # gera o tapete para impressão
  02_extract_frames.py  # vídeo -> frames
  03_calibrate.py       # calibração da câmera
  04_detect_aruco.py    # detecção + pose + máscara
  05_colmap.py          # COLMAP (SfM + denso + malha)
  06_export_stl.py      # escala real + STL
```

## Limitações / próximos passos

- A malha pode incluir sobras do fundo; recorte em um slicer ou no Blender.
- A segmentação (remover o tapete) é simples; objetos com base larga podem
  perder a parte de baixo.
- Para resultados profissionais, avalie o **OpenMVS** no lugar do
  `poisson_mesher`, ou o **Gaussian Splatting** para cenas mais complexas.
