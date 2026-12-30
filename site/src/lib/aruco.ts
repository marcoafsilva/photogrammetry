// Dicionário DICT_4X4_50 (OpenCV) — 50 marcadores, padrão 6x6 (borda + 4x4 dados).
// Cada marcador é uma string de 36 chars, linha por linha: '1' = branco, '0' = preto.
export const MARKER_GRIDS: string[] = [
  '000000010110001010000110000100000000',
  '000000000000011110010010010100000000',
  '000000000110000110000100011010000000',
  '000000010010010010001000001100000000',
  '000000001010001000010010011100000000',
  '000000001110010010011000011010000000',
  '000000010010011100000100011100000000',
  '000000011000001000011110000100000000',
  '000000011110011100011010010100000000',
  '000000011000011110001010001100000000',
  '000000011110010010010010000010000000',
  '000000000010000010010100001110000000',
  '000000000000011100010110001110000000',
  '000000000100010100000000011110000000',
  '000000000100001000010110000010000000',
  '000000000100001100000110011100000000',
  '000000001000001100001100001010000000',
  '000000001100001100000000000000000000',
  '000000001100011000001010011100000000',
  '000000001110001100010100011110000000',
  '000000010000001100010000010110000000',
  '000000010110000000000100010110000000',
  '000000011000011000011010001010000000',
  '000000011010011010010000000100000000',
  '000000011110011100001000001110000000',
  '000000010010001000001110000010000000',
  '000000010100011000011100001000000000',
  '000000010100001010001010001000000000',
  '000000000100000010000100000110000000',
  '000000000110001000001100011110000000',
  '000000001000001000000010001010000000',
  '000000001010001110010110000100000000',
  '000000010010011100011000011110000000',
  '000000011110000000011000010110000000',
  '000000000000010000010100011100000000',
  '000000000000010010000100010010000000',
  '000000000010010000001110001010000000',
  '000000000000001000011110011110000000',
  '000000000000011010011110001100000000',
  '000000000010011000001010010100000000',
  '000000000010001110000010010000000000',
  '000000000100010100000100010000000000',
  '000000000110000100010000011000000000',
  '000000000110010000010110000100000000',
  '000000000100001000011100010000000000',
  '000000000100011100011100010110000000',
  '000000000100011010000110011110000000',
  '000000001000010110001100001000000000',
  '000000001010000000000100011100000000',
  '000000001010000000000010000110000000',
]

// Configuração do tapete — deve bater com config.py do backend.
export const BOARD = {
  dictionary: 'DICT_4X4_50',
  markersX: 5,
  markersY: 7,
  markerLengthMm: 35,
  markerSeparationMm: 17.5,
  marginMm: 15,
  dpi: 300,
}

const MM_PER_INCH = 25.4

// ---------------------------------------------------------------------------
// Renderização em canvas
// ---------------------------------------------------------------------------

function renderMarkerCanvas(id: number, sizePx: number): HTMLCanvasElement {
  const grid = MARKER_GRIDS[id]
  const canvas = document.createElement('canvas')
  canvas.width = sizePx
  canvas.height = sizePx
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = '#ffffff'
  ctx.fillRect(0, 0, sizePx, sizePx)
  const cell = sizePx / 6
  ctx.fillStyle = '#000000'
  for (let r = 0; r < 6; r++) {
    for (let c = 0; c < 6; c++) {
      if (grid[r * 6 + c] === '0') {
        ctx.fillRect(c * cell, r * cell, cell + 0.5, cell + 0.5)
      }
    }
  }
  return canvas
}

export function buildBoardCanvas(pxPerMm: number): HTMLCanvasElement {
  const markerPx = Math.round(BOARD.markerLengthMm * pxPerMm)
  const sepPx = Math.round(BOARD.markerSeparationMm * pxPerMm)
  const marginPx = Math.round(BOARD.marginMm * pxPerMm)

  const w = marginPx * 2 + BOARD.markersX * markerPx + (BOARD.markersX - 1) * sepPx
  const h = marginPx * 2 + BOARD.markersY * markerPx + (BOARD.markersY - 1) * sepPx

  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = '#ffffff'
  ctx.fillRect(0, 0, w, h)

  let id = 0
  for (let j = 0; j < BOARD.markersY; j++) {
    for (let i = 0; i < BOARD.markersX; i++) {
      const marker = renderMarkerCanvas(id, markerPx)
      ctx.drawImage(marker, marginPx + i * (markerPx + sepPx), marginPx + j * (markerPx + sepPx))
      id++
    }
  }
  return canvas
}

export function boardSizeMm(): { widthMm: number; heightMm: number } {
  const w = BOARD.markersX * BOARD.markerLengthMm + (BOARD.markersX - 1) * BOARD.markerSeparationMm
  const h = BOARD.markersY * BOARD.markerLengthMm + (BOARD.markersY - 1) * BOARD.markerSeparationMm
  return { widthMm: w, heightMm: h }
}

// ---------------------------------------------------------------------------
// Geração de STL (impressora 3D)
// ---------------------------------------------------------------------------

type Vec3 = [number, number, number]

export interface Triangle {
  n: Vec3
  v: [Vec3, Vec3, Vec3]
}

function sub(a: Vec3, b: Vec3): Vec3 {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

function cross(a: Vec3, b: Vec3): Vec3 {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ]
}

function normalize(a: Vec3): Vec3 {
  const len = Math.hypot(a[0], a[1], a[2]) || 1
  return [a[0] / len, a[1] / len, a[2] / len]
}

function addTriangle(tris: Triangle[], a: Vec3, b: Vec3, c: Vec3) {
  tris.push({ n: normalize(cross(sub(b, a), sub(c, a))), v: [a, b, c] })
}

function addBox(tris: Triangle[], x0: number, y0: number, z0: number, x1: number, y1: number, z1: number) {
  const v: Vec3[] = [
    [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
    [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
  ]
  const faces: [number, number, number][] = [
    [0, 2, 1], [0, 3, 2],
    [4, 5, 6], [4, 6, 7],
    [0, 1, 5], [0, 5, 4],
    [2, 3, 7], [2, 7, 6],
    [1, 2, 6], [1, 6, 5],
    [3, 0, 4], [3, 4, 7],
  ]
  for (const [a, b, c] of faces) addTriangle(tris, v[a], v[b], v[c])
}

function encodeBinaryStl(tris: Triangle[]): ArrayBuffer {
  const buf = new ArrayBuffer(84 + tris.length * 50)
  const dv = new DataView(buf)
  dv.setUint32(80, tris.length, true)
  let off = 84
  for (const t of tris) {
    dv.setFloat32(off, t.n[0], true); off += 4
    dv.setFloat32(off, t.n[1], true); off += 4
    dv.setFloat32(off, t.n[2], true); off += 4
    for (const p of t.v) {
      dv.setFloat32(off, p[0], true); off += 4
      dv.setFloat32(off, p[1], true); off += 4
      dv.setFloat32(off, p[2], true); off += 4
    }
    dv.setUint16(off, 0, true); off += 2
  }
  return buf
}

export interface MarkerStlOptions {
  baseThicknessMm?: number
  cellHeightMm?: number
  quietZoneMm?: number
}

export interface MarkerStlGeometry {
  base: Triangle[]
  black: Triangle[]
  baseThicknessMm: number
  cellHeightMm: number
}

export function buildMarkerGeometry(id: number, sizeMm: number, opts: MarkerStlOptions = {}): MarkerStlGeometry {
  const grid = MARKER_GRIDS[id]
  const base = opts.baseThicknessMm ?? 1.5
  const cellH = opts.cellHeightMm ?? 1.2
  const qz = opts.quietZoneMm ?? sizeMm / 6
  const plate = sizeMm + qz * 2
  const cell = sizeMm / 6

  const baseTris: Triangle[] = []
  addBox(baseTris, 0, 0, 0, plate, plate, base)

  const blackTris: Triangle[] = []
  for (let r = 0; r < 6; r++) {
    for (let c = 0; c < 6; c++) {
      if (grid[r * 6 + c] === '0') {
        // Y invertido: no slicer a mesa é vista de cima com Y para cima,
        // então a linha 0 precisa ficar no lado de Y maior (topo da tela)
        // para bater com o preview/canônico (sem espelhar).
        const y0 = qz + (5 - r) * cell
        addBox(
          blackTris,
          qz + c * cell, y0, base,
          qz + (c + 1) * cell, y0 + cell, base + cellH,
        )
      }
    }
  }

  return { base: baseTris, black: blackTris, baseThicknessMm: base, cellHeightMm: cellH }
}

export function buildMarkerStl(id: number, sizeMm: number, opts: MarkerStlOptions = {}): ArrayBuffer {
  const g = buildMarkerGeometry(id, sizeMm, opts)
  return encodeBinaryStl([...g.base, ...g.black])
}

export function buildMarkerPartsStl(
  id: number,
  sizeMm: number,
  opts: MarkerStlOptions = {},
): { base: ArrayBuffer; black: ArrayBuffer; swapHeightMm: number } {
  const g = buildMarkerGeometry(id, sizeMm, opts)
  return {
    base: encodeBinaryStl(g.base),
    black: encodeBinaryStl(g.black),
    swapHeightMm: g.baseThicknessMm,
  }
}

// ---------------------------------------------------------------------------
// Download
// ---------------------------------------------------------------------------

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function downloadBoardPng(): Promise<void> {
  return new Promise((resolve, reject) => {
    const canvas = buildBoardCanvas(BOARD.dpi / MM_PER_INCH)
    canvas.toBlob((blob) => {
      if (!blob) {
        reject(new Error('Falha ao gerar o PNG.'))
        return
      }
      saveBlob(blob, `tapete-aruco-${BOARD.markersX}x${BOARD.markersY}.png`)
      resolve()
    }, 'image/png')
  })
}

export function buildMarkerPngCanvas(
  id: number,
  sizeMm: number,
  dpi = 300,
  quietZoneMm?: number,
): HTMLCanvasElement {
  const pxPerMm = dpi / MM_PER_INCH
  const markerPx = Math.round(sizeMm * pxPerMm)
  const qz = quietZoneMm ?? sizeMm / 6
  const qzPx = Math.round(qz * pxPerMm)
  const labelPx = Math.round(12 * pxPerMm)

  const w = markerPx + qzPx * 2
  const h = markerPx + qzPx * 2 + labelPx

  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = '#ffffff'
  ctx.fillRect(0, 0, w, h)

  const marker = renderMarkerCanvas(id, markerPx)
  ctx.drawImage(marker, qzPx, qzPx)

  ctx.fillStyle = '#000000'
  ctx.font = `600 ${Math.round(labelPx * 0.55)}px Inter, sans-serif`
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(`id ${id} · ${sizeMm} mm`, w / 2, markerPx + qzPx + labelPx / 2)

  return canvas
}

export function downloadMarkerPng(id: number, sizeMm: number): Promise<void> {
  return new Promise((resolve, reject) => {
    const canvas = buildMarkerPngCanvas(id, sizeMm)
    canvas.toBlob((blob) => {
      if (!blob) {
        reject(new Error('Falha ao gerar o PNG.'))
        return
      }
      saveBlob(blob, `aruco-id${id}-${sizeMm}mm.png`)
      resolve()
    }, 'image/png')
  })
}

export function downloadMarkerStl(id: number, sizeMm: number, opts: MarkerStlOptions = {}) {
  const buf = buildMarkerStl(id, sizeMm, opts)
  const blob = new Blob([buf], { type: 'model/stl' })
  saveBlob(blob, `aruco-id${id}-${sizeMm}mm.stl`)
}

export function downloadMarkerStlParts(id: number, sizeMm: number, opts: MarkerStlOptions = {}) {
  const parts = buildMarkerPartsStl(id, sizeMm, opts)
  const baseBlob = new Blob([parts.base], { type: 'model/stl' })
  const blackBlob = new Blob([parts.black], { type: 'model/stl' })
  saveBlob(baseBlob, `aruco-id${id}-${sizeMm}mm-branco-base.stl`)
  setTimeout(() => {
    saveBlob(blackBlob, `aruco-id${id}-${sizeMm}mm-preto-detalhes.stl`)
  }, 400)
}
