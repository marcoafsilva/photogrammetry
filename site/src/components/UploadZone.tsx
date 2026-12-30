import { useRef, useState } from 'react'

interface UploadZoneProps {
  onFiles: (files: File[]) => void
  disabled?: boolean
}

export function UploadZone({ onFiles, disabled }: UploadZoneProps) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)

  function pickFiles(list: FileList | null) {
    if (!list) return
    const files = Array.from(list).filter(
      (f) => f.type.startsWith('video/') || f.type.startsWith('image/'),
    )
    if (files.length) onFiles(files)
  }

  return (
    <div
      role="button"
      tabIndex={0}
      aria-disabled={disabled}
      onClick={() => inputRef.current?.click()}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') inputRef.current?.click()
      }}
      onDragOver={(e) => {
        e.preventDefault()
        if (!disabled) setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault()
        setDragging(false)
        if (!disabled) pickFiles(e.dataTransfer.files)
      }}
      className={[
        'group relative flex w-full cursor-pointer flex-col items-center justify-center',
        'rounded-3xl border-2 border-dashed px-6 py-14 text-center transition-all',
        'focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500',
        disabled
          ? 'cursor-not-allowed opacity-50'
          : 'cursor-pointer hover:border-indigo-400/60 hover:bg-white/[0.03]',
        dragging
          ? 'border-indigo-400 bg-indigo-500/10'
          : 'border-white/15 bg-white/[0.02]',
      ].join(' ')}
    >
      <input
        ref={inputRef}
        type="file"
        accept="image/*,video/*"
        multiple
        className="hidden"
        onChange={(e) => pickFiles(e.target.files)}
      />

      <div
        className={[
          'mb-5 flex h-16 w-16 items-center justify-center rounded-2xl',
          'bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-lg',
          'shadow-indigo-500/30 transition-transform group-hover:scale-105',
        ].join(' ')}
      >
        <svg
          className="h-8 w-8"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={1.8}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M12 16.5V9.75m0 0l3 3m-3-3l-3 3M6.75 19.5a4.5 4.5 0 01-1.41-8.775 5.25 5.25 0 0110.233-2.33 3 3 0 013.758 3.848A3.752 3.752 0 0118 19.5H6.75z"
          />
        </svg>
      </div>

      <p className="text-base font-semibold text-white">
        Toque para enviar fotos ou vídeo
      </p>
      <p className="mt-1 text-sm text-slate-400">
        ou arraste e solte aqui (1 vídeo ou várias fotos)
      </p>
      <p className="mt-4 text-xs text-slate-500">
        1 foto → 3D por IA · várias fotos/vídeo → 3D multi-view · tags automáticas
      </p>
    </div>
  )
}
