// Gera um arquivo 3MF com duas cores (base branca + detalhes pretos) para
// impressoras multi-material (ex.: Bambu Lab com AMS) ou troca manual no slicer.
//
// O 3MF é um ZIP contendo um modelo 3D. A cor de cada parte é atribuída pelo
// Metadata/model_settings.config (extruder por parte), que é o que o Bambu
// Studio lê. A geometria é um objeto composto (id 1) com duas partes
// (id 2 = base branca -> extruder 1, id 3 = detalhes pretos -> extruder 2).

import { buildMarkerGeometry, MARKER_GRIDS, type MarkerStlOptions, type Triangle } from './aruco'

const CORE_NS = 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'

function fmt(n: number): string {
  return String(Math.round(n * 1e6) / 1e6)
}

function meshXml(tris: Triangle[]): string {
  let verts = ''
  let trisXml = ''
  tris.forEach((t, i) => {
    for (const p of t.v) {
      verts += `<vertex x="${fmt(p[0])}" y="${fmt(p[1])}" z="${fmt(p[2])}"/>\n`
    }
    const b = i * 3
    trisXml += `<triangle v1="${b}" v2="${b + 1}" v3="${b + 2}"/>\n`
  })
  return `<vertices>${verts}</vertices><triangles>${trisXml}</triangles>`
}

function modelXml(base: Triangle[], black: Triangle[]): string {
  return (
    `<?xml version="1.0" encoding="UTF-8"?>\n` +
    `<model unit="millimeter" xml:lang="en-US" xmlns="${CORE_NS}">\n` +
    `  <resources>\n` +
    `    <object id="1" type="model">\n` +
    `      <components>\n` +
    `        <component objectid="2"/>\n` +
    `        <component objectid="3"/>\n` +
    `      </components>\n` +
    `    </object>\n` +
    `    <object id="2" type="model"><mesh>${meshXml(base)}</mesh></object>\n` +
    `    <object id="3" type="model"><mesh>${meshXml(black)}</mesh></object>\n` +
    `  </resources>\n` +
    `  <build>\n` +
    `    <item objectid="1"/>\n` +
    `  </build>\n` +
    `</model>\n`
  )
}

// Lido pelo Bambu Studio: atribui o filamento (extruder) de cada parte.
const MODEL_SETTINGS =
  `<?xml version="1.0" encoding="UTF-8"?>\n` +
  `<config>\n` +
  `  <object id="1">\n` +
  `    <metadata key="name" value="aruco"/>\n` +
  `    <part id="2">\n` +
  `      <metadata key="name" value="branco"/>\n` +
  `      <metadata key="extruder" value="1"/>\n` +
  `    </part>\n` +
  `    <part id="3">\n` +
  `      <metadata key="name" value="preto"/>\n` +
  `      <metadata key="extruder" value="2"/>\n` +
  `    </part>\n` +
  `  </object>\n` +
  `</config>\n`

const CONTENT_TYPES =
  `<?xml version="1.0" encoding="UTF-8"?>\n` +
  `<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n` +
  `  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n` +
  `  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n` +
  `  <Default Extension="config" ContentType="application/octet-stream"/>\n` +
  `</Types>`

const RELS =
  `<?xml version="1.0" encoding="UTF-8"?>\n` +
  `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n` +
  `  <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n` +
  `</Relationships>`

// ---------------------------------------------------------------------------
// ZIP (método "stored", sem compressão) + CRC32
// ---------------------------------------------------------------------------

const CRC_TABLE = (() => {
  const t = new Uint32Array(256)
  for (let n = 0; n < 256; n++) {
    let c = n
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1
    t[n] = c >>> 0
  }
  return t
})()

function crc32(bytes: Uint8Array): number {
  let c = 0xffffffff
  for (let i = 0; i < bytes.length; i++) {
    c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8)
  }
  return (c ^ 0xffffffff) >>> 0
}

interface ZipEntry {
  name: string
  data: Uint8Array
}

function buildZip(entries: ZipEntry[]): Uint8Array<ArrayBuffer> {
  const enc = new TextEncoder()
  const locals: Uint8Array[] = []
  const centrals: Uint8Array[] = []
  let offset = 0

  for (const e of entries) {
    const nameBytes = enc.encode(e.name)
    const crc = crc32(e.data)

    const local = new DataView(new ArrayBuffer(30))
    local.setUint32(0, 0x04034b50, true)
    local.setUint16(4, 20, true)
    local.setUint16(6, 0, true)
    local.setUint16(8, 0, true)
    local.setUint16(10, 0, true)
    local.setUint16(12, 0, true)
    local.setUint32(14, crc, true)
    local.setUint32(18, e.data.length, true)
    local.setUint32(22, e.data.length, true)
    local.setUint16(26, nameBytes.length, true)
    local.setUint16(28, 0, true)

    const central = new DataView(new ArrayBuffer(46))
    central.setUint32(0, 0x02014b50, true)
    central.setUint16(4, 20, true)
    central.setUint16(6, 20, true)
    central.setUint16(8, 0, true)
    central.setUint16(10, 0, true)
    central.setUint16(12, 0, true)
    central.setUint16(14, 0, true)
    central.setUint32(16, crc, true)
    central.setUint32(20, e.data.length, true)
    central.setUint32(24, e.data.length, true)
    central.setUint16(28, nameBytes.length, true)
    central.setUint16(30, 0, true)
    central.setUint16(32, 0, true)
    central.setUint16(34, 0, true)
    central.setUint16(36, 0, true)
    central.setUint32(38, 0, true)
    central.setUint32(42, offset, true)

    locals.push(new Uint8Array(local.buffer), nameBytes, e.data)
    centrals.push(new Uint8Array(central.buffer), nameBytes)

    offset += 30 + nameBytes.length + e.data.length
  }

  const centralSize = centrals.reduce((s, c) => s + c.length, 0)

  const eocd = new DataView(new ArrayBuffer(22))
  eocd.setUint32(0, 0x06054b50, true)
  eocd.setUint16(4, 0, true)
  eocd.setUint16(6, 0, true)
  eocd.setUint16(8, entries.length, true)
  eocd.setUint16(10, entries.length, true)
  eocd.setUint32(12, centralSize, true)
  eocd.setUint32(16, offset, true)
  eocd.setUint16(20, 0, true)

  const parts = [...locals, ...centrals, new Uint8Array(eocd.buffer)]
  const total = parts.reduce((s, p) => s + p.length, 0)
  const out = new Uint8Array(total)
  let pos = 0
  for (const p of parts) {
    out.set(p, pos)
    pos += p.length
  }
  return out
}

// ---------------------------------------------------------------------------
// API pública
// ---------------------------------------------------------------------------

function threeMfEntries(base: Triangle[], black: Triangle[]): ZipEntry[] {
  const enc = new TextEncoder()
  return [
    { name: '[Content_Types].xml', data: enc.encode(CONTENT_TYPES) },
    { name: '_rels/.rels', data: enc.encode(RELS) },
    { name: '3D/3dmodel.model', data: enc.encode(modelXml(base, black)) },
    { name: 'Metadata/model_settings.config', data: enc.encode(MODEL_SETTINGS) },
  ]
}

export function buildMarker3mf(id: number, sizeMm: number, opts: MarkerStlOptions = {}): Blob {
  const g = buildMarkerGeometry(id, sizeMm, opts)
  return new Blob([buildZip(threeMfEntries(g.base, g.black))], { type: 'model/3mf' })
}

export function downloadMarker3mf(id: number, sizeMm: number, opts: MarkerStlOptions = {}) {
  const blob = buildMarker3mf(id, sizeMm, opts)
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `aruco-id${id}-${sizeMm}mm-2cores.3mf`
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

// ---------------------------------------------------------------------------
// Mesa inteira: maximiza a quantidade de tags que cabem na cama
// ---------------------------------------------------------------------------

export interface BedLayoutOptions extends MarkerStlOptions {
  gapMm?: number
  bedMarginMm?: number
}

export interface BedLayout {
  cols: number
  rows: number
  count: number
  /** tamanho da placa de cada tag (marcador + zona de silêncio) em mm */
  plateMm: number
  gapMm: number
  tagIds: number[]
  gridWidthMm: number
  gridHeightMm: number
  /** true se a quantidade foi limitada pelo tamanho do dicionário (50) */
  cappedByDictionary: boolean
}

export function computeBedLayout(
  sizeMm: number,
  bedWMm: number,
  bedHMm: number,
  opts: BedLayoutOptions = {},
): BedLayout {
  const qz = opts.quietZoneMm ?? sizeMm / 6
  const plate = sizeMm + qz * 2
  const gap = opts.gapMm ?? 2
  const margin = opts.bedMarginMm ?? 2
  const usableW = bedWMm - 2 * margin
  const usableH = bedHMm - 2 * margin

  const cols = usableW >= plate ? Math.floor((usableW + gap) / (plate + gap)) : 0
  const rows = usableH >= plate ? Math.floor((usableH + gap) / (plate + gap)) : 0
  const fits = cols * rows
  const count = Math.min(fits, MARKER_GRIDS.length)
  const gridWidthMm = cols > 0 ? cols * plate + (cols - 1) * gap : 0
  const gridHeightMm = rows > 0 ? rows * plate + (rows - 1) * gap : 0
  const tagIds = Array.from({ length: count }, (_, i) => i)

  return {
    cols,
    rows,
    count,
    plateMm: plate,
    gapMm: gap,
    tagIds,
    gridWidthMm,
    gridHeightMm,
    cappedByDictionary: fits > MARKER_GRIDS.length,
  }
}

function translateTriangles(tris: Triangle[], dx: number, dy: number): Triangle[] {
  return tris.map((t) => ({
    n: t.n,
    v: [
      [t.v[0][0] + dx, t.v[0][1] + dy, t.v[0][2]],
      [t.v[1][0] + dx, t.v[1][1] + dy, t.v[1][2]],
      [t.v[2][0] + dx, t.v[2][1] + dy, t.v[2][2]],
    ],
  }))
}

export function buildTags3mf(
  sizeMm: number,
  bedWMm: number,
  bedHMm: number,
  opts: BedLayoutOptions = {},
): { blob: Blob; layout: BedLayout } {
  const layout = computeBedLayout(sizeMm, bedWMm, bedHMm, opts)
  const allBase: Triangle[] = []
  const allBlack: Triangle[] = []

  const offsetX = (bedWMm - layout.gridWidthMm) / 2
  const offsetY = (bedHMm - layout.gridHeightMm) / 2

  for (let idx = 0; idx < layout.count; idx++) {
    const r = Math.floor(idx / layout.cols)
    const c = idx % layout.cols
    const x = offsetX + c * (layout.plateMm + layout.gapMm)
    const y = offsetY + r * (layout.plateMm + layout.gapMm)
    const g = buildMarkerGeometry(idx, sizeMm, opts)
    allBase.push(...translateTriangles(g.base, x, y))
    allBlack.push(...translateTriangles(g.black, x, y))
  }

  const blob = new Blob([buildZip(threeMfEntries(allBase, allBlack))], { type: 'model/3mf' })
  return { blob, layout }
}

export function downloadTags3mf(
  sizeMm: number,
  bedWMm: number,
  bedHMm: number,
  opts: BedLayoutOptions = {},
) {
  const { blob, layout } = buildTags3mf(sizeMm, bedWMm, bedHMm, opts)
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `aruco-tags-${layout.count}un-${sizeMm}mm.3mf`
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
