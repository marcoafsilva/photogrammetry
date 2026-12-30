export type PipelineStatus =
  | 'idle'
  | 'ready'
  | 'uploading'
  | 'processing'
  | 'done'
  | 'error'

export interface UploadHandlers {
  /** progresso de 0 a 100 */
  onProgress: (progress: number) => void
  /** etapa atual (texto amigável) */
  onStage: (stage: string) => void
}

/**
 * Mude para `false` quando o backend estiver no ar.
 *
 * Backend esperado: `POST /api/upload` (multipart/form-data, campo `video`).
 * Resposta JSON: `{ stlUrl: string }` com o link do STL gerado.
 */
const DEMO_MODE = true

export async function uploadVideo(
  file: File,
  handlers: UploadHandlers,
): Promise<string> {
  if (DEMO_MODE) {
    return simulatePipeline(file, handlers)
  }

  const formData = new FormData()
  formData.append('video', file)

  const res = await fetch('/api/upload', {
    method: 'POST',
    body: formData,
  })

  if (!res.ok) {
    throw new Error(`Falha no processamento (HTTP ${res.status})`)
  }

  const data = (await res.json()) as { stlUrl?: string }
  if (!data.stlUrl) {
    throw new Error('Resposta do servidor sem o link do STL.')
  }

  return data.stlUrl
}

const PROCESSING_STAGES = [
  'Detectando marcadores ArUco...',
  'Estimando posição da câmera...',
  'Reconstruindo a nuvem de pontos...',
  'Gerando a malha 3D...',
  'Aplicando escala real...',
  'Exportando STL...',
]

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

async function simulatePipeline(
  file: File,
  handlers: UploadHandlers,
): Promise<string> {
  // 1) Upload (0% -> 40%)
  for (let p = 0; p <= 40; p += 2) {
    handlers.onStage('Enviando vídeo...')
    handlers.onProgress(p)
    await sleep(40)
  }

  // 2) Processamento (40% -> 100%)
  const stageSpan = 60 / PROCESSING_STAGES.length
  for (let i = 0; i < PROCESSING_STAGES.length; i++) {
    handlers.onStage(PROCESSING_STAGES[i])
    const from = 40 + i * stageSpan
    const to = 40 + (i + 1) * stageSpan
    for (let p = from; p <= to; p += 2) {
      handlers.onProgress(p)
      await sleep(50)
    }
  }

  handlers.onProgress(100)
  handlers.onStage('Concluído!')
  await sleep(400)

  return createDemoStl(file.name)
}

function createDemoStl(_originalName: string): string {
  const stl = buildCubeStl(0.05)
  const blob = new Blob([stl], { type: 'model/stl' })
  return URL.createObjectURL(blob)
}

function buildCubeStl(size: number): string {
  const s = size / 2
  const v = [
    [-s, -s, -s], [s, -s, -s], [s, s, -s], [-s, s, -s],
    [-s, -s, s], [s, -s, s], [s, s, s], [-s, s, s],
  ]
  const faces = [
    [0, 2, 1], [0, 3, 2], // baixo
    [4, 5, 6], [4, 6, 7], // cima
    [0, 1, 5], [0, 5, 4], // frente
    [2, 3, 7], [2, 7, 6], // trás
    [1, 2, 6], [1, 6, 5], // direita
    [3, 0, 4], [3, 4, 7], // esquerda
  ]
  const lines: string[] = ['solid scan3d']
  for (const [a, b, c] of faces) {
    const [ax, ay, az] = v[a]
    const [bx, by, bz] = v[b]
    const [cx, cy, cz] = v[c]
    const ux = bx - ax, uy = by - ay, uz = bz - az
    const wx = cx - ax, wy = cy - ay, wz = cz - az
    const nx = uy * wz - uz * wy
    const ny = uz * wx - ux * wz
    const nz = ux * wy - uy * wx
    const n = Math.hypot(nx, ny, nz) || 1
    lines.push(`  facet normal ${nx / n} ${ny / n} ${nz / n}`)
    lines.push('    outer loop')
    lines.push(`      vertex ${ax} ${ay} ${az}`)
    lines.push(`      vertex ${bx} ${by} ${bz}`)
    lines.push(`      vertex ${cx} ${cy} ${cz}`)
    lines.push('    endloop')
    lines.push('  endfacet')
  }
  lines.push('endsolid scan3d')
  return lines.join('\n')
}

export function formatBytes(bytes: number): string {
  if (bytes === 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  const i = Math.floor(Math.log(bytes) / Math.log(1024))
  return `${(bytes / Math.pow(1024, i)).toFixed(i === 0 ? 0 : 1)} ${units[i]}`
}
