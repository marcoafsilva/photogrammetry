export type PipelineStatus =
  | 'idle'
  | 'ready'
  | 'uploading'
  | 'processing'
  | 'done'
  | 'error'

export type StepState = 'pending' | 'active' | 'done' | 'error'

export interface JobStep {
  label: string
  state: StepState
}

export interface UploadHandlers {
  /** progresso de 0 a 100 */
  onProgress: (progress: number) => void
  /** etapa atual (texto amigável) */
  onStage: (stage: string) => void
  /** lista de etapas + detalhe (opcional) */
  onSteps?: (steps: JobStep[], detail: string, stepProgress?: number) => void
  onLog?: (lines: string[]) => void
}

export interface Check {
  label: string
  value: string
  ok: boolean
}

export interface UploadResult {
  stlUrl: string
  checks: Check[]
  kind?: 'image' | 'video'
}

export interface BackendStatus {
  ok: boolean
  gpu_online?: boolean
  ai: { torch: string | null; cuda: boolean; transformers: string | null }
  colmap: boolean
  dense: boolean
  single3d?: boolean
  videoMode: string
  gpu: boolean
  boardMode: string
  layoutPath: string
  samModel: string
  depthModel: string
}

export async function sendWol(): Promise<boolean> {
  try {
    const res = await fetch('/api/wol', { method: 'POST' })
    return res.ok
  } catch {
    return false
  }
}

interface JobState {
  id?: string
  kind?: string
  status: 'running' | 'done' | 'error'
  steps: JobStep[]
  detail?: string
  progress: number
  stepProgress?: number
  log?: string[]
  stlUrl?: string | null
  checks?: Check[]
  error?: string | null
}

/**
 * Em producao (docker) o backend real roda em /api.
 * Mude para `true` para simular sem backend (desenvolvimento local).
 */
const DEMO_MODE: boolean = false

export async function fetchStatus(): Promise<BackendStatus | null> {
  try {
    const res = await fetch('/api/status')
    if (!res.ok) return null
    return (await res.json()) as BackendStatus
  } catch {
    return null
  }
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

export type QualityPreset = 'fast' | 'balanced' | 'high'

export async function uploadMedia(
  files: File[],
  handlers: UploadHandlers,
  options: { preset?: QualityPreset } = {},
): Promise<UploadResult> {
  if (DEMO_MODE) {
    return simulatePipeline(files[0], handlers)
  }

  const formData = new FormData()
  for (const f of files) formData.append('files', f)
  formData.append('options', JSON.stringify({ preset: options.preset ?? 'balanced' }))
  handlers.onStage('Enviando arquivo...')
  handlers.onProgress(0)

  const res = await fetch('/api/upload', {
    method: 'POST',
    body: formData,
  })
  if (!res.ok) {
    let detail = `HTTP ${res.status}`
    try {
      const body = (await res.json()) as { detail?: string }
      if (body.detail) detail = body.detail
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  const { jobId } = (await res.json()) as { jobId: string }

  while (true) {
    const r = await fetch(`/api/job/${jobId}`)
    if (!r.ok) throw new Error(`HTTP ${r.status}`)
    const job = (await r.json()) as JobState

    handlers.onProgress(job.progress ?? 0)
    handlers.onSteps?.(job.steps ?? [], job.detail ?? '', job.stepProgress ?? 0)
    handlers.onLog?.(job.log ?? [])
    const active = job.steps?.find((s) => s.state === 'active')
    if (active) handlers.onStage(active.label)

    if (job.status === 'done') {
      handlers.onProgress(100)
      if (!job.stlUrl) throw new Error('Resposta do servidor sem o link do STL.')
      return { stlUrl: job.stlUrl, checks: job.checks ?? [] }
    }
    if (job.status === 'error') {
      throw new Error(job.error || 'Falha no processamento.')
    }
    await sleep(700)
  }
}

// ---------------------------------------------------------------------------
// Modo demo (sem backend) — usado apenas se DEMO_MODE = true
// ---------------------------------------------------------------------------

const VIDEO_STAGES = [
  'Detectando marcadores ArUco...',
  'Estimando posição da câmera...',
  'Reconstruindo a nuvem de pontos...',
  'Gerando a malha 3D...',
  'Aplicando escala real...',
  'Exportando STL...',
]

const PHOTO_STAGES = [
  'Detectando marcadores ArUco...',
  'Estimando pose e escala...',
  'Retificando a imagem...',
  'Segmentando o objeto...',
  'Extrudando o relevo...',
  'Exportando STL...',
]

async function simulatePipeline(
  file: File,
  handlers: UploadHandlers,
): Promise<UploadResult> {
  const isImage = file.type.startsWith('image/')
  const stages = isImage ? PHOTO_STAGES : VIDEO_STAGES
  const steps: JobStep[] = stages.map((label) => ({ label, state: 'pending' }))

  for (let p = 0; p <= 40; p += 2) {
    handlers.onStage('Enviando arquivo...')
    handlers.onProgress(p)
    await sleep(40)
  }

  const stageSpan = 60 / stages.length
  for (let i = 0; i < stages.length; i++) {
    steps.forEach((s, k) => {
      s.state = k < i ? 'done' : k === i ? 'active' : 'pending'
    })
    handlers.onStage(stages[i])
    handlers.onSteps?.(steps, '')
    const from = 40 + i * stageSpan
    const to = 40 + (i + 1) * stageSpan
    for (let p = from; p <= to; p += 2) {
      handlers.onProgress(p)
      await sleep(50)
    }
  }
  steps.forEach((s) => (s.state = 'done'))

  handlers.onProgress(100)
  handlers.onStage('Concluído!')
  await sleep(400)

  const stlUrl = createDemoStl(file)
  const checks: Check[] = isImage
    ? [
        { label: 'Segmentação', value: 'SAM', ok: true },
        { label: 'Relevo', value: 'profundidade (Depth Anything)', ok: true },
      ]
    : [{ label: 'Reconstrução', value: '3D (COLMAP)', ok: true }]
  return { stlUrl, checks, kind: isImage ? 'image' : 'video' }
}

function createDemoStl(file: File): string {
  const isImage = file.type.startsWith('image/')
  const stl = isImage ? buildBoxStl(0.06, 0.04, 0.003) : buildBoxStl(0.05, 0.05, 0.05)
  const blob = new Blob([stl], { type: 'model/stl' })
  return URL.createObjectURL(blob)
}

function buildBoxStl(sx: number, sy: number, sz: number): string {
  const hx = sx / 2, hy = sy / 2, hz = sz / 2
  const v = [
    [-hx, -hy, -hz], [hx, -hy, -hz], [hx, hy, -hz], [-hx, hy, -hz],
    [-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz],
  ]
  const faces = [
    [0, 2, 1], [0, 3, 2],
    [4, 5, 6], [4, 6, 7],
    [0, 1, 5], [0, 5, 4],
    [2, 3, 7], [2, 7, 6],
    [1, 2, 6], [1, 6, 5],
    [3, 0, 4], [3, 4, 7],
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
