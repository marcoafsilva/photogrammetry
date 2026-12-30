import { useEffect, useRef, useState } from 'react'
import {
  BOARD,
  boardSizeMm,
  buildBoardCanvas,
  downloadBoardPng,
  downloadMarkerPng,
  downloadMarkerStl,
  downloadMarkerStlParts,
  MARKER_GRIDS,
} from '../lib/aruco'
import { downloadMarker3mf, downloadTags3mf, computeBedLayout } from '../lib/three_mf'
import { PRINTERS } from '../lib/printers'

export function TagsView() {
  const boardRef = useRef<HTMLCanvasElement>(null)
  const markerRef = useRef<HTMLCanvasElement>(null)
  const [markerId, setMarkerId] = useState(0)
  const [sizeMm, setSizeMm] = useState(40)
  const [downloading, setDownloading] = useState<'board' | 'tag' | null>(null)
  const [printerId, setPrinterId] = useState(PRINTERS[0].id)
  const [bedW, setBedW] = useState(PRINTERS[0].widthMm)
  const [bedH, setBedH] = useState(PRINTERS[0].heightMm)

  const bedLayout = computeBedLayout(sizeMm, bedW, bedH)

  function handlePrinterChange(id: string) {
    setPrinterId(id)
    const p = PRINTERS.find((x) => x.id === id)
    if (p) {
      setBedW(p.widthMm)
      setBedH(p.heightMm)
    }
  }

  const { widthMm, heightMm } = boardSizeMm()

  useEffect(() => {
    const canvas = boardRef.current
    if (!canvas) return
    const src = buildBoardCanvas(2.2)
    canvas.width = src.width
    canvas.height = src.height
    const ctx = canvas.getContext('2d')!
    ctx.drawImage(src, 0, 0)
  }, [])

  useEffect(() => {
    const canvas = markerRef.current
    if (!canvas) return
    const grid = MARKER_GRIDS[markerId]
    const size = 300
    canvas.width = size
    canvas.height = size
    const ctx = canvas.getContext('2d')!
    ctx.fillStyle = '#ffffff'
    ctx.fillRect(0, 0, size, size)
    const cell = size / 6
    ctx.fillStyle = '#000000'
    for (let r = 0; r < 6; r++) {
      for (let c = 0; c < 6; c++) {
        if (grid[r * 6 + c] === '0') {
          ctx.fillRect(c * cell, r * cell, cell + 0.5, cell + 0.5)
        }
      }
    }
  }, [markerId])

  async function handleDownloadPng(kind: 'board' | 'tag') {
    setDownloading(kind)
    try {
      if (kind === 'board') await downloadBoardPng()
      else await downloadMarkerPng(markerId, sizeMm)
    } finally {
      setDownloading(null)
    }
  }

  return (
    <div className="space-y-5">
      <div className="rounded-2xl bg-white/[0.03] p-5">
        <h3 className="text-base font-bold text-white">Como funciona</h3>
        <ul className="mt-3 space-y-2 text-sm text-slate-400">
          <li className="flex gap-2">
            <span className="text-indigo-400">1.</span>
            <span>Cada tag é um quadrado preto-e-branco com um <strong className="text-slate-200">ID único</strong> codificado no centro.</span>
          </li>
          <li className="flex gap-2">
            <span className="text-indigo-400">2.</span>
            <span>O tamanho físico da tag é conhecido, então o software calcula a <strong className="text-slate-200">distância e a posição</strong> da câmera.</span>
          </li>
          <li className="flex gap-2">
            <span className="text-indigo-400">3.</span>
            <span>Isso dá a <strong className="text-slate-200">escala real (em metros)</strong> ao modelo 3D.</span>
          </li>
          <li className="flex gap-2">
            <span className="text-indigo-400">4.</span>
            <span>Coloque as tags <strong className="text-slate-200">planas e em volta da peça</strong>, com a mesma distância entre elas registrada no layout.</span>
          </li>
        </ul>
      </div>

      <div className="rounded-2xl bg-white/[0.03] p-5">
        <h3 className="text-base font-bold text-white">Imprimir várias tags (mesa inteira)</h3>
        <p className="mt-2 text-sm text-slate-400">
          Escolha a impressora: o sistema calcula quantas tags cabem na mesa e gera{' '}
          <strong className="text-slate-200">um único 3MF</strong> com todas, já em 2
          cores e com os IDs preenchidos automaticamente.
        </p>

        <div className="mt-4 grid grid-cols-2 gap-3">
          <label className="col-span-2 block">
            <span className="text-xs font-medium text-slate-400">Impressora</span>
            <select
              value={printerId}
              onChange={(e) => handlePrinterChange(e.target.value)}
              className="mt-1 w-full rounded-xl border border-white/10 bg-slate-900 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
            >
              {PRINTERS.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>

          <label className="block">
            <span className="text-xs font-medium text-slate-400">Mesa — largura (mm)</span>
            <input
              type="number"
              min={50}
              max={1000}
              value={bedW}
              disabled={printerId !== 'custom'}
              onChange={(e) => setBedW(Math.max(50, Math.min(1000, Number(e.target.value) || 0)))}
              className="mt-1 w-full rounded-xl border border-white/10 bg-slate-900 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none disabled:opacity-60"
            />
          </label>
          <label className="block">
            <span className="text-xs font-medium text-slate-400">Mesa — altura (mm)</span>
            <input
              type="number"
              min={50}
              max={1000}
              value={bedH}
              disabled={printerId !== 'custom'}
              onChange={(e) => setBedH(Math.max(50, Math.min(1000, Number(e.target.value) || 0)))}
              className="mt-1 w-full rounded-xl border border-white/10 bg-slate-900 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none disabled:opacity-60"
            />
          </label>

          <label className="col-span-2 block">
            <span className="text-xs font-medium text-slate-400">Tamanho da tag (mm)</span>
            <input
              type="number"
              min={20}
              max={150}
              value={sizeMm}
              onChange={(e) => setSizeMm(Math.max(20, Math.min(150, Number(e.target.value) || 40)))}
              className="mt-1 w-full rounded-xl border border-white/10 bg-slate-900 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
            />
          </label>
        </div>

        <div className="mt-4 rounded-xl bg-white/[0.04] p-4 text-center">
          {bedLayout.count > 0 ? (
            <>
              <p className="text-2xl font-extrabold text-white">{bedLayout.count} tags</p>
              <p className="mt-1 text-xs text-slate-400">
                grade {bedLayout.cols}×{bedLayout.rows} · placa {bedLayout.plateMm.toFixed(1)} mm
                {bedLayout.cappedByDictionary ? ' · limitado a 50 (dicionário)' : ''}
              </p>
            </>
          ) : (
            <p className="text-sm text-slate-400">Não cabe nenhuma tag com esse tamanho nesta mesa.</p>
          )}
        </div>

        <button
          onClick={() => downloadTags3mf(sizeMm, bedW, bedH)}
          disabled={bedLayout.count === 0}
          className="mt-4 w-full rounded-xl bg-gradient-to-r from-amber-500 to-orange-600 px-4 py-3 text-sm font-bold text-white shadow-lg shadow-orange-500/25 transition-transform active:scale-[0.98] disabled:opacity-50"
        >
          Baixar 3MF ({bedLayout.count} tags, 2 cores)
        </button>
      </div>

      <div className="rounded-2xl bg-white/[0.03] p-5">
        <h3 className="text-base font-bold text-white">Tag individual</h3>
        <p className="mt-2 text-sm text-slate-400">
          Imprima várias (IDs diferentes) e coloque ao redor da peça. No papel ou
          na impressora 3D (pinte o relevo de preto).
        </p>

        <div className="mt-4 flex justify-center rounded-xl bg-white p-3">
          <canvas ref={markerRef} className="max-h-40 w-auto max-w-full rounded" />
        </div>

        <div className="mt-4 grid grid-cols-2 gap-3">
          <label className="block">
            <span className="text-xs font-medium text-slate-400">ID do marcador</span>
            <input
              type="number"
              min={0}
              max={MARKER_GRIDS.length - 1}
              value={markerId}
              onChange={(e) => {
                const v = Math.max(0, Math.min(MARKER_GRIDS.length - 1, Number(e.target.value) || 0))
                setMarkerId(v)
              }}
              className="mt-1 w-full rounded-xl border border-white/10 bg-slate-900 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
            />
          </label>
          <label className="block">
            <span className="text-xs font-medium text-slate-400">Tamanho (mm)</span>
            <input
              type="number"
              min={20}
              max={150}
              value={sizeMm}
              onChange={(e) => {
                const v = Math.max(20, Math.min(150, Number(e.target.value) || 40))
                setSizeMm(v)
              }}
              className="mt-1 w-full rounded-xl border border-white/10 bg-slate-900 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
            />
          </label>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-3">
          <button
            onClick={() => handleDownloadPng('tag')}
            disabled={downloading !== null}
            className="rounded-xl bg-gradient-to-r from-indigo-500 to-violet-600 px-4 py-3 text-sm font-bold text-white shadow-lg shadow-indigo-500/25 transition-transform active:scale-[0.98] disabled:opacity-60"
          >
            {downloading === 'tag' ? 'Gerando…' : 'Baixar PNG'}
          </button>
          <button
            onClick={() => downloadMarkerStl(markerId, sizeMm)}
            className="rounded-xl bg-gradient-to-r from-emerald-500 to-teal-600 px-4 py-3 text-sm font-bold text-white shadow-lg shadow-emerald-500/25 transition-transform active:scale-[0.98]"
          >
            Baixar STL
          </button>
        </div>

        <button
          onClick={() => downloadMarker3mf(markerId, sizeMm)}
          className="mt-3 w-full rounded-xl bg-gradient-to-r from-amber-500 to-orange-600 px-4 py-3 text-sm font-bold text-white shadow-lg shadow-orange-500/25 transition-transform active:scale-[0.98]"
        >
          Baixar 3MF (2 cores, p/ Bambu Lab)
        </button>

        <button
          onClick={() => downloadMarkerStlParts(markerId, sizeMm)}
          className="mt-3 w-full rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm font-bold text-emerald-200 transition-transform hover:bg-emerald-500/20 active:scale-[0.98]"
        >
          Baixar 2 cores (base branca + preto em STL)
        </button>

        <p className="mt-3 text-xs leading-relaxed text-slate-500">
          PNG: papel · STL: impressora 3D (relevo = preto).{' '}
          <strong className="text-slate-400">3MF</strong>: já vem com as duas cores
          (Bambu Studio com AMS imprime automático; sem AMS, troque o filamento a{' '}
          <strong className="text-slate-400">1,5 mm</strong>).
        </p>
      </div>

      <div className="rounded-2xl bg-white/[0.03] p-5">
        <h3 className="text-base font-bold text-white">Tapete completo</h3>
        <p className="mt-2 text-sm text-slate-400">
          Grade fixa ({BOARD.markersX}×{BOARD.markersY}). Imprima em{' '}
          <strong className="text-slate-200">tamanho real (100%)</strong> e coloque a peça no centro.
        </p>

        <div className="mt-4 flex justify-center rounded-xl bg-white p-3">
          <canvas ref={boardRef} className="max-h-40 w-auto max-w-full rounded" />
        </div>

        <p className="mt-3 text-center text-xs text-slate-500">
          {(widthMm / 10).toFixed(1)} × {(heightMm / 10).toFixed(1)} cm · 300 dpi
        </p>

        <button
          onClick={() => handleDownloadPng('board')}
          disabled={downloading !== null}
          className="mt-4 w-full rounded-xl bg-gradient-to-r from-indigo-500 to-violet-600 px-4 py-3 text-sm font-bold text-white shadow-lg shadow-indigo-500/25 transition-transform active:scale-[0.98] disabled:opacity-60"
        >
          {downloading === 'board' ? 'Gerando…' : 'Baixar PNG (papel)'}
        </button>
      </div>
    </div>
  )
}
