import { useEffect, useRef, useState } from 'react'

interface Tri {
  v: number[]
  n: number[]
  c: number[]
}

function parseStl(buffer: ArrayBuffer): Tri[] {
  const dv = new DataView(buffer)
  const bytes = new Uint8Array(buffer)
  const raw: number[] = []

  let binary = false
  if (buffer.byteLength >= 84) {
    const count = dv.getUint32(80, true)
    if (84 + count * 50 === buffer.byteLength) {
      binary = true
      let off = 84
      for (let i = 0; i < count; i++) {
        off += 12
        for (let k = 0; k < 9; k++) {
          raw.push(dv.getFloat32(off, true))
          off += 4
        }
        off += 2
      }
    }
  }

  if (!binary) {
    const text = new TextDecoder().decode(bytes)
    const re = /vertex\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)/g
    let m: RegExpExecArray | null
    while ((m = re.exec(text))) {
      raw.push(parseFloat(m[1]), parseFloat(m[2]), parseFloat(m[3]))
    }
  }

  let minX = Infinity, minY = Infinity, minZ = Infinity
  let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity
  for (let i = 0; i + 2 < raw.length; i += 3) {
    const x = raw[i], y = raw[i + 1], z = raw[i + 2]
    if (x < minX) minX = x
    if (x > maxX) maxX = x
    if (y < minY) minY = y
    if (y > maxY) maxY = y
    if (z < minZ) minZ = z
    if (z > maxZ) maxZ = z
  }
  if (!isFinite(minX)) return []

  const cx = (minX + maxX) / 2
  const cy = (minY + maxY) / 2
  const cz = (minZ + maxZ) / 2
  let radius = 0
  for (let i = 0; i + 2 < raw.length; i += 3) {
    const d = Math.hypot(raw[i] - cx, raw[i + 1] - cy, raw[i + 2] - cz)
    if (d > radius) radius = d
  }
  if (radius <= 0) radius = 1
  const s = 1 / radius

  const tris: Tri[] = []
  for (let i = 0; i + 8 < raw.length; i += 9) {
    const v: number[] = []
    for (let k = 0; k < 9; k += 3) {
      v.push(
        (raw[i + k] - cx) * s,
        (raw[i + k + 1] - cy) * s,
        (raw[i + k + 2] - cz) * s,
      )
    }
    const e1x = v[3] - v[0], e1y = v[4] - v[1], e1z = v[5] - v[2]
    const e2x = v[6] - v[0], e2y = v[7] - v[1], e2z = v[8] - v[2]
    let nx = e1y * e2z - e1z * e2y
    let ny = e1z * e2x - e1x * e2z
    let nz = e1x * e2y - e1y * e2x
    const nl = Math.hypot(nx, ny, nz) || 1
    nx /= nl
    ny /= nl
    nz /= nl
    tris.push({
      v,
      n: [nx, ny, nz],
      c: [(v[0] + v[3] + v[6]) / 3, (v[1] + v[4] + v[7]) / 3, (v[2] + v[5] + v[8]) / 3],
    })
  }
  return tris
}

export function StlViewer({ url }: { url: string }) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    let raf = 0
    let disposed = false
    let tris: Tri[] = []
    const rot = { x: -0.35, y: 0.6 }
    let dragging = false
    let userInteracted = false
    let lastX = 0
    let lastY = 0

    function resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2)
      const w = canvas!.clientWidth || 300
      const h = canvas!.clientHeight || 300
      canvas!.width = Math.round(w * dpr)
      canvas!.height = Math.round(h * dpr)
      ctx!.setTransform(dpr, 0, 0, dpr, 0, 0)
    }
    resize()
    const ro = new ResizeObserver(resize)
    ro.observe(canvas)

    function render() {
      const w = canvas!.clientWidth || 300
      const h = canvas!.clientHeight || 300
      ctx!.clearRect(0, 0, w, h)
      if (tris.length === 0) return

      const cxp = w / 2
      const cyp = h / 2
      const S = Math.min(w, h) * 0.32
      const D = 4
      const cosX = Math.cos(rot.x), sinX = Math.sin(rot.x)
      const cosY = Math.cos(rot.y), sinY = Math.sin(rot.y)

      const Lx = 0.4, Ly = 0.6, Lz = 0.7
      const Ll = Math.hypot(Lx, Ly, Lz)
      const lx = Lx / Ll, ly = Ly / Ll, lz = Lz / Ll

      const draws: { z: number; pts: number[]; shade: number }[] = []
      for (const t of tris) {
        const nx1 = t.n[0] * cosY + t.n[2] * sinY
        const nz1 = -t.n[0] * sinY + t.n[2] * cosY
        const ny2 = t.n[1] * cosX - nz1 * sinX
        const nz2 = t.n[1] * sinX + nz1 * cosX
        if (nz2 <= 0) continue
        const shade = 0.25 + 0.75 * Math.max(0, nx1 * lx + ny2 * ly + nz2 * lz)

        const pts: number[] = []
        for (let k = 0; k < 9; k += 3) {
          const x0 = t.v[k], y0 = t.v[k + 1], z0 = t.v[k + 2]
          const x1 = x0 * cosY + z0 * sinY
          const z1 = -x0 * sinY + z0 * cosY
          const y2 = y0 * cosX - z1 * sinX
          const z2 = y0 * sinX + z1 * cosX
          const persp = D / (D - z2)
          pts.push(cxp + x1 * persp * S, cyp - y2 * persp * S)
        }

        const ccz1 = -t.c[0] * sinY + t.c[2] * cosY
        const ccz2 = t.c[1] * sinX + ccz1 * cosX
        draws.push({ z: ccz2, pts, shade })
      }

      draws.sort((a, b) => a.z - b.z)

      const baseR = 124, baseG = 150, baseB = 255
      for (const d of draws) {
        const r = Math.round(baseR * d.shade)
        const g = Math.round(baseG * d.shade)
        const b = Math.round(baseB * d.shade)
        ctx!.fillStyle = `rgb(${r},${g},${b})`
        ctx!.strokeStyle = ctx!.fillStyle
        ctx!.lineWidth = 0.6
        ctx!.beginPath()
        ctx!.moveTo(d.pts[0], d.pts[1])
        ctx!.lineTo(d.pts[2], d.pts[3])
        ctx!.lineTo(d.pts[4], d.pts[5])
        ctx!.closePath()
        ctx!.fill()
        ctx!.stroke()
      }
    }

    function loop() {
      raf = requestAnimationFrame(loop)
      if (!dragging && !userInteracted) rot.y += 0.008
      render()
    }

    const onDown = (e: PointerEvent) => {
      dragging = true
      userInteracted = true
      lastX = e.clientX
      lastY = e.clientY
      canvas!.setPointerCapture(e.pointerId)
    }
    const onMove = (e: PointerEvent) => {
      if (!dragging) return
      const dx = e.clientX - lastX
      const dy = e.clientY - lastY
      lastX = e.clientX
      lastY = e.clientY
      rot.y += dx * 0.01
      rot.x = Math.max(-1.5, Math.min(1.5, rot.x + dy * 0.01))
    }
    const onUp = () => {
      dragging = false
    }
    canvas.addEventListener('pointerdown', onDown)
    canvas.addEventListener('pointermove', onMove)
    canvas.addEventListener('pointerup', onUp)
    canvas.addEventListener('pointercancel', onUp)

    fetch(url)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`)
        return res.arrayBuffer()
      })
      .then((buf) => {
        if (disposed) return
        tris = parseStl(buf)
        if (tris.length === 0) {
          setError('STL vazio ou inválido.')
          setLoading(false)
          return
        }
        setLoading(false)
        loop()
      })
      .catch(() => {
        if (!disposed) {
          setError('Não consegui carregar o STL.')
          setLoading(false)
        }
      })

    return () => {
      disposed = true
      cancelAnimationFrame(raf)
      ro.disconnect()
      canvas.removeEventListener('pointerdown', onDown)
      canvas.removeEventListener('pointermove', onMove)
      canvas.removeEventListener('pointerup', onUp)
      canvas.removeEventListener('pointercancel', onUp)
    }
  }, [url])

  return (
    <div className="relative aspect-square w-full overflow-hidden rounded-2xl border border-white/10 bg-slate-900/60">
      <canvas ref={canvasRef} className="h-full w-full touch-none select-none" />
      {loading && !error && (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center text-xs text-slate-400">
          Carregando STL…
        </div>
      )}
      {error && (
        <div className="absolute inset-0 flex items-center justify-center px-4 text-center text-xs text-rose-300">
          {error}
        </div>
      )}
      <div className="pointer-events-none absolute bottom-2 right-3 text-[10px] text-slate-500">
        arraste para girar
      </div>
    </div>
  )
}
