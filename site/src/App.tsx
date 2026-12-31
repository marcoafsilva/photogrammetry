import { useCallback, useEffect, useRef, useState } from 'react'
import { UploadZone } from './components/UploadZone'
import { TagsView } from './components/TagsView'
import { StlViewer } from './components/StlViewer'
import { formatBytes, fetchStatus, sendWol, uploadMedia, type BackendStatus, type Check, type JobStep, type PipelineStatus } from './lib/api'

function revoke(url: string | null) {
  if (url && url.startsWith('blob:')) URL.revokeObjectURL(url)
}

function StepIcon({ state }: { state: JobStep['state'] }) {
  if (state === 'done') {
    return (
      <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-emerald-500 text-[10px] font-bold text-white">
        ✓
      </span>
    )
  }
  if (state === 'active') {
    return (
      <span className="h-4 w-4 shrink-0 animate-spin rounded-full border-2 border-indigo-400 border-t-transparent" />
    )
  }
  if (state === 'error') {
    return (
      <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-rose-500 text-[10px] font-bold text-white">
        !
      </span>
    )
  }
  return <span className="h-4 w-4 shrink-0 rounded-full border border-white/20" />
}

const STEPS = [
  { n: 1, label: 'Enviar arquivo' },
  { n: 2, label: 'Processar' },
  { n: 3, label: 'Baixar STL' },
]

export default function App() {
  const [tab, setTab] = useState<'scan' | 'tags'>('scan')
  const [files, setFiles] = useState<File[]>([])
  const [quality, setQuality] = useState<'fast' | 'balanced' | 'high'>('balanced')
  const [previewUrls, setPreviewUrls] = useState<string[]>([])
  const [status, setStatus] = useState<PipelineStatus>('idle')
  const [progress, setProgress] = useState(0)
  const [stage, setStage] = useState('')
  const [resultUrl, setResultUrl] = useState<string | null>(null)
  const [checks, setChecks] = useState<Check[]>([])
  const [steps, setSteps] = useState<JobStep[]>([])
  const [stepProgress, setStepProgress] = useState(0)
  const [detail, setDetail] = useState('')
  const [logLines, setLogLines] = useState<string[]>([])
  const [backendStatus, setBackendStatus] = useState<BackendStatus | null | undefined>(undefined)
  const [waking, setWaking] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const runningRef = useRef(false)

  useEffect(() => {
    let alive = true
    const load = () => {
      fetchStatus().then((s) => {
        if (alive) setBackendStatus(s)
      })
    }
    load()
    const id = setInterval(load, 10000)
    return () => {
      alive = false
      clearInterval(id)
    }
  }, [])

  async function handleWake() {
    setWaking(true)
    try {
      await sendWol()
    } catch {
      /* ignore */
    }
    const t0 = Date.now()
    while (Date.now() - t0 < 120000) {
      await new Promise((r) => setTimeout(r, 3000))
      const s = await fetchStatus()
      if (s && s.gpu_online) {
        setBackendStatus(s)
        setWaking(false)
        return
      }
    }
    setWaking(false)
  }

  useEffect(() => {
    return () => {
      previewUrls.forEach(revoke)
      revoke(resultUrl)
    }
  }, [previewUrls, resultUrl])

  function handleFiles(next: File[]) {
    if (runningRef.current || next.length === 0) return
    previewUrls.forEach(revoke)
    revoke(resultUrl)
    setFiles(next)
    setPreviewUrls(next.map((f) => URL.createObjectURL(f)))
    setStatus('ready')
    setProgress(0)
    setStage('')
    setResultUrl(null)
    setChecks([])
    setSteps([])
    setStepProgress(0)
    setDetail('')
    setLogLines([])
    setError(null)
  }

  const start = useCallback(async () => {
    if (files.length === 0 || runningRef.current) return
    runningRef.current = true
    setError(null)
    setStatus('uploading')
    setProgress(0)
    setSteps([])
    setStepProgress(0)
    setDetail('')
    setLogLines([])
    try {
      const res = await uploadMedia(files, {
        onProgress: setProgress,
        onStage: setStage,
        onSteps: (s, d, p) => {
          setSteps(s)
          setDetail(d)
          setStepProgress(p ?? 0)
        },
        onLog: setLogLines,
      }, { preset: quality })
      setResultUrl(res.stlUrl)
      setChecks(res.checks ?? [])
      setStatus('done')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro inesperado.')
      setStatus('error')
    } finally {
      runningRef.current = false
    }
  }, [files, quality])

  function reset() {
    previewUrls.forEach(revoke)
    revoke(resultUrl)
    setFiles([])
    setPreviewUrls([])
    setResultUrl(null)
    setChecks([])
    setSteps([])
    setStepProgress(0)
    setDetail('')
    setLogLines([])
    setStatus('idle')
    setProgress(0)
    setStage('')
    setError(null)
  }

  const isVideo = files.length === 1 && files[0].type.startsWith('video/')
  const stlName = `${(files[0]?.name ?? 'modelo').replace(/\.[^.]+$/, '')}.stl`
  const stepIndex = status === 'idle' || status === 'ready' ? 0 : status === 'done' ? 2 : 1

  return (
    <div className="relative min-h-dvh overflow-hidden bg-slate-950 text-slate-100">
      <div className="pointer-events-none absolute inset-0">
        <div className="absolute -top-40 left-1/2 h-96 w-96 -translate-x-1/2 rounded-full bg-indigo-600/20 blur-3xl" />
        <div className="absolute -bottom-40 left-0 h-72 w-72 rounded-full bg-violet-600/10 blur-3xl" />
      </div>

      <div className="relative mx-auto flex min-h-dvh w-full max-w-lg flex-col px-5 py-8">
        <header className="mb-8 flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 shadow-lg shadow-indigo-500/30">
            <svg className="h-6 w-6 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.8}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M21 7.5l-9-5.25L3 7.5m18 0l-9 5.25m9-5.25v9l-9 5.25M3 7.5l9 5.25M3 7.5v9l9 5.25m0-9v9" />
            </svg>
          </div>
          <div>
            <h1 className="text-lg font-extrabold tracking-tight text-white">Scan3D</h1>
            <p className="text-xs text-slate-400">do vídeo ou foto ao STL</p>
          </div>
        </header>

        <div className="mb-6 flex rounded-2xl bg-white/[0.04] p-1">
          <button
            onClick={() => setTab('scan')}
            className={[
              'flex-1 rounded-xl px-4 py-2.5 text-sm font-semibold transition-colors',
              tab === 'scan'
                ? 'bg-indigo-500 text-white shadow'
                : 'text-slate-400 hover:text-white',
            ].join(' ')}
          >
            Escanear
          </button>
          <button
            onClick={() => setTab('tags')}
            className={[
              'flex-1 rounded-xl px-4 py-2.5 text-sm font-semibold transition-colors',
              tab === 'tags'
                ? 'bg-indigo-500 text-white shadow'
                : 'text-slate-400 hover:text-white',
            ].join(' ')}
          >
            Baixar tags
          </button>
        </div>

        {tab === 'scan' && (
        <main className="flex flex-1 flex-col">
          <h2 className="text-2xl font-bold leading-tight text-white sm:text-3xl">
            Transforme seu objeto em <span className="text-indigo-400">modelo 3D</span>
          </h2>
          <p className="mt-2 text-sm text-slate-400">
            Envie um <strong className="text-slate-200">vídeo</strong> (modelo 3D) ou uma{' '}
            <strong className="text-slate-200">foto</strong> (relevo 2.5D) do objeto sobre o
            tapete de ArUco e receba o STL com escala real.
          </p>

          <div className="mt-4 flex flex-wrap items-center gap-2 text-xs">
            {backendStatus === undefined ? (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/5 px-2.5 py-1 text-slate-500">
                <span className="h-1.5 w-1.5 rounded-full bg-slate-500" />
                Verificando backend…
              </span>
            ) : backendStatus === null ? (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-rose-500/10 px-2.5 py-1 text-rose-300">
                <span className="h-1.5 w-1.5 rounded-full bg-rose-400" />
                Backend offline
              </span>
            ) : backendStatus.gpu_online === false ? (
              <>
                <span className="inline-flex items-center gap-1.5 rounded-full bg-rose-500/10 px-2.5 py-1 text-rose-300">
                  <span className="h-1.5 w-1.5 rounded-full bg-rose-400" />
                  GPU (Bazzite) offline
                </span>
                <button
                  onClick={handleWake}
                  disabled={waking}
                  className="rounded-full bg-indigo-500/20 px-3 py-1 font-semibold text-indigo-200 transition-colors hover:bg-indigo-500/30 disabled:opacity-60"
                >
                  {waking ? 'Acordando…' : 'Ligar (Wake-on-LAN)'}
                </button>
              </>
            ) : backendStatus.ok ? (
              <>
                <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/10 px-2.5 py-1 text-emerald-300">
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                  IA ativa · SAM + Depth Anything
                </span>
                <span className="rounded-full bg-white/5 px-2.5 py-1 text-slate-400">
                  {backendStatus.ai.cuda ? 'GPU' : 'CPU'}
                </span>
                <span className="rounded-full bg-white/5 px-2.5 py-1 text-slate-400">
                  vídeo: {backendStatus.dense ? '3D (GPU)' : 'relevo 2.5D (CPU)'}
                </span>
                {backendStatus.single3d && (
                  <span className="rounded-full bg-white/5 px-2.5 py-1 text-slate-400">
                    foto única: 3D (IA)
                  </span>
                )}
              </>
            ) : (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-500/10 px-2.5 py-1 text-amber-300">
                <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
                Backend online · sem IA (modo clássico)
              </span>
            )}
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2 text-xs">
            <span className="text-slate-500">Qualidade:</span>
            {(['fast', 'balanced', 'high'] as const).map((q) => (
              <button
                key={q}
                onClick={() => setQuality(q)}
                className={[
                  'rounded-full px-3 py-1 font-semibold transition-colors',
                  quality === q
                    ? 'bg-indigo-500 text-white'
                    : 'bg-white/5 text-slate-400 hover:text-white',
                ].join(' ')}
              >
                {q === 'fast' ? 'Rápido' : q === 'balanced' ? 'Equilibrado' : 'Alta'}
              </button>
            ))}
            <span className="text-slate-500">
              {quality === 'fast'
                ? 'menos frames / menor resolução (mais leve)'
                : quality === 'balanced'
                  ? 'padrão'
                  : 'mais frames / maior resolução (mais lento)'}
            </span>
          </div>

          <div className="mt-4 mb-6 flex items-center gap-2">
            {STEPS.map((s, i) => (
              <div key={s.n} className="flex flex-1 items-center gap-2">
                <div
                  className={[
                    'flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-bold transition-colors',
                    i < stepIndex
                      ? 'bg-emerald-500 text-white'
                      : i === stepIndex
                        ? 'bg-indigo-500 text-white'
                        : 'bg-white/10 text-slate-400',
                  ].join(' ')}
                >
                  {i < stepIndex ? '✓' : s.n}
                </div>
                <span
                  className={[
                    'hidden text-xs sm:block',
                    i === stepIndex ? 'text-white' : 'text-slate-500',
                  ].join(' ')}
                >
                  {s.label}
                </span>
                {i < STEPS.length - 1 && (
                  <div className="h-px flex-1 bg-white/10" />
                )}
              </div>
            ))}
          </div>

          {status === 'idle' && <UploadZone onFiles={handleFiles} />}

          {status === 'ready' && files.length > 0 && (
            <div className="space-y-4">
              {isVideo ? (
                <video
                  src={previewUrls[0]}
                  controls
                  playsInline
                  className="aspect-video w-full rounded-2xl bg-black object-contain"
                />
              ) : (
                <div className="grid grid-cols-4 gap-2">
                  {previewUrls.slice(0, 8).map((u, i) => (
                    <img
                      key={i}
                      src={u}
                      alt=""
                      className="aspect-square w-full rounded-lg bg-black object-cover"
                    />
                  ))}
                  {previewUrls.length > 8 && (
                    <div className="flex aspect-square items-center justify-center rounded-lg bg-white/5 text-xs text-slate-400">
                      +{previewUrls.length - 8}
                    </div>
                  )}
                </div>
              )}
              <div className="flex items-center justify-between rounded-2xl bg-white/[0.03] px-4 py-3">
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold text-white">
                    {files.length === 1 ? files[0].name : `${files.length} fotos`}
                  </p>
                  <p className="text-xs text-slate-400">
                    {formatBytes(files.reduce((s, f) => s + f.size, 0))}
                  </p>
                </div>
                <button
                  onClick={reset}
                  className="text-xs font-medium text-slate-400 hover:text-white"
                >
                  Trocar
                </button>
              </div>
              <button
                onClick={start}
                className="w-full rounded-2xl bg-gradient-to-r from-indigo-500 to-violet-600 px-5 py-3.5 text-sm font-bold text-white shadow-lg shadow-indigo-500/30 transition-transform active:scale-[0.98]"
              >
                Iniciar processamento
              </button>
            </div>
          )}

          {(status === 'uploading' || status === 'processing') && (
            <div className="space-y-4">
              <div className="rounded-2xl bg-white/[0.03] p-5">
                <div className="flex items-center justify-between">
                  <p className="text-sm font-semibold text-white">{stage || 'Processando...'}</p>
                  <p className="text-sm font-bold text-indigo-300">{Math.round(progress)}%</p>
                </div>
                <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-white/10">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-violet-500 transition-[width] duration-200"
                    style={{ width: `${progress}%` }}
                  />
                </div>
                {detail && (
                  <p className="mt-2 truncate text-xs text-slate-500">{detail}</p>
                )}
              </div>
              {steps.length > 0 && (
                <ul className="space-y-2 rounded-2xl border border-white/10 bg-white/[0.02] p-4">
                  {steps.map((s, i) => (
                    <li key={i} className="flex items-center gap-2.5 text-sm">
                      <StepIcon state={s.state} />
                      <span
                        className={
                          s.state === 'active'
                            ? 'font-medium text-white'
                            : s.state === 'done'
                              ? 'text-slate-300'
                              : s.state === 'error'
                                ? 'text-rose-300'
                                : 'text-slate-500'
                        }
                      >
                        {s.label}
                        {s.state === 'active' && stepProgress > 0 ? ` — ${stepProgress}%` : ''}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
              {logLines.length > 0 && (
                <div className="rounded-2xl border border-white/10 bg-slate-950/80 p-3">
                  <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                    Log
                  </p>
                  <pre className="max-h-36 overflow-auto whitespace-pre-wrap break-all font-mono text-[10px] leading-snug text-slate-400">
                    {logLines.slice(-14).join('\n')}
                  </pre>
                </div>
              )}
              <div className="shimmer h-20 rounded-2xl" />
            </div>
          )}

          {status === 'done' && resultUrl && (
            <div className="space-y-4">
              <div className="flex items-center gap-3 rounded-2xl border border-emerald-500/30 bg-emerald-500/10 p-4">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-emerald-500 text-white">
                  <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M4.5 12.75l6 6 9-13.5" />
                  </svg>
                </div>
                <div>
                  <p className="text-sm font-semibold text-white">
                    Modelo pronto!
                  </p>
                  <p className="text-xs text-emerald-200/80">{stlName}</p>
                </div>
              </div>
              <StlViewer url={resultUrl} />
              {checks.length > 0 && (
                <div className="rounded-2xl border border-white/10 bg-white/[0.03] p-4">
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-400">
                    Verificações
                  </p>
                  <ul className="space-y-1.5">
                    {checks.map((c, i) => (
                      <li key={i} className="flex items-center gap-2 text-sm">
                        <span className={c.ok ? 'text-emerald-400' : 'text-amber-400'}>
                          {c.ok ? '✓' : '!'}
                        </span>
                        <span className="text-slate-300">{c.label}:</span>
                        <span className={c.ok ? 'text-emerald-200' : 'text-amber-200'}>
                          {c.value}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <a
                href={resultUrl}
                download={stlName}
                className="block w-full rounded-2xl bg-gradient-to-r from-indigo-500 to-violet-600 px-5 py-3.5 text-center text-sm font-bold text-white shadow-lg shadow-indigo-500/30 transition-transform active:scale-[0.98]"
              >
                Baixar STL
              </a>
              <button
                onClick={reset}
                className="w-full rounded-2xl border border-white/10 px-5 py-3.5 text-sm font-medium text-slate-300 hover:bg-white/5"
              >
                Escanear outro objeto
              </button>
            </div>
          )}

          {status === 'error' && (
            <div className="space-y-4">
              <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 p-4">
                <p className="text-sm font-semibold text-rose-300">Algo deu errado</p>
                <p className="mt-1 text-sm text-rose-200/80">{error}</p>
              </div>
              {logLines.length > 0 && (
                <div className="rounded-2xl border border-white/10 bg-slate-950/80 p-3">
                  <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                    Log
                  </p>
                  <pre className="max-h-36 overflow-auto whitespace-pre-wrap break-all font-mono text-[10px] leading-snug text-slate-400">
                    {logLines.slice(-14).join('\n')}
                  </pre>
                </div>
              )}
              <button
                onClick={start}
                className="w-full rounded-2xl bg-white/10 px-5 py-3.5 text-sm font-bold text-white hover:bg-white/15"
              >
                Tentar novamente
              </button>
              <button
                onClick={reset}
                className="w-full text-center text-xs text-slate-400 hover:text-white"
              >
                Enviar outro vídeo
              </button>
            </div>
          )}
        </main>
        )}

        {tab === 'tags' && <TagsView />}

        <footer className="mt-8 text-center text-xs text-slate-600">
          Feito com React · Fotogrametria com marcadores ArUco
        </footer>
      </div>
    </div>
  )
}
