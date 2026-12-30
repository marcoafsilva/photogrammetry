import { useCallback, useEffect, useRef, useState } from 'react'
import { UploadZone } from './components/UploadZone'
import { TagsView } from './components/TagsView'
import { StlViewer } from './components/StlViewer'
import { formatBytes, uploadVideo, type PipelineStatus } from './lib/api'

const STEPS = [
  { n: 1, label: 'Enviar vídeo' },
  { n: 2, label: 'Processar' },
  { n: 3, label: 'Baixar STL' },
]

export default function App() {
  const [tab, setTab] = useState<'scan' | 'tags'>('scan')
  const [file, setFile] = useState<File | null>(null)
  const [videoUrl, setVideoUrl] = useState<string | null>(null)
  const [status, setStatus] = useState<PipelineStatus>('idle')
  const [progress, setProgress] = useState(0)
  const [stage, setStage] = useState('')
  const [resultUrl, setResultUrl] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const runningRef = useRef(false)

  useEffect(() => {
    return () => {
      if (videoUrl) URL.revokeObjectURL(videoUrl)
      if (resultUrl) URL.revokeObjectURL(resultUrl)
    }
  }, [videoUrl, resultUrl])

  function handleFile(next: File) {
    if (runningRef.current) return
    if (videoUrl) URL.revokeObjectURL(videoUrl)
    if (resultUrl) URL.revokeObjectURL(resultUrl)
    setFile(next)
    setVideoUrl(URL.createObjectURL(next))
    setStatus('ready')
    setProgress(0)
    setStage('')
    setResultUrl(null)
    setError(null)
  }

  const start = useCallback(async () => {
    if (!file || runningRef.current) return
    runningRef.current = true
    setError(null)
    setStatus('uploading')
    setProgress(0)
    try {
      const url = await uploadVideo(file, {
        onProgress: setProgress,
        onStage: setStage,
      })
      setResultUrl(url)
      setStatus('done')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro inesperado.')
      setStatus('error')
    } finally {
      runningRef.current = false
    }
  }, [file])

  function reset() {
    if (videoUrl) URL.revokeObjectURL(videoUrl)
    if (resultUrl) URL.revokeObjectURL(resultUrl)
    setFile(null)
    setVideoUrl(null)
    setResultUrl(null)
    setStatus('idle')
    setProgress(0)
    setStage('')
    setError(null)
  }

  const stlName = `${(file?.name ?? 'modelo').replace(/\.[^.]+$/, '')}.stl`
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
            <p className="text-xs text-slate-400">do vídeo ao STL em minutos</p>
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
            Envie o vídeo do objeto filmado sobre o tapete de ArUco e receba o
            arquivo STL com escala real.
          </p>

          <div className="mt-6 mb-6 flex items-center gap-2">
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

          {status === 'idle' && <UploadZone onFile={handleFile} />}

          {status === 'ready' && file && videoUrl && (
            <div className="space-y-4">
              <video
                src={videoUrl}
                controls
                playsInline
                className="aspect-video w-full rounded-2xl bg-black object-contain"
              />
              <div className="flex items-center justify-between rounded-2xl bg-white/[0.03] px-4 py-3">
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold text-white">{file.name}</p>
                  <p className="text-xs text-slate-400">{formatBytes(file.size)}</p>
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
                  <p className="text-sm font-semibold text-white">{stage}</p>
                  <p className="text-sm font-bold text-indigo-300">{Math.round(progress)}%</p>
                </div>
                <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-white/10">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-violet-500 transition-[width] duration-200"
                    style={{ width: `${progress}%` }}
                  />
                </div>
              </div>
              <div className="shimmer h-28 rounded-2xl" />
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
                  <p className="text-sm font-semibold text-white">Modelo pronto!</p>
                  <p className="text-xs text-emerald-200/80">{stlName}</p>
                </div>
              </div>
              <StlViewer url={resultUrl} />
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
