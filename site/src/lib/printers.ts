export interface PrinterBed {
  id: string
  name: string
  widthMm: number
  heightMm: number
}

export const PRINTERS: PrinterBed[] = [
  { id: 'bambu-a1-mini', name: 'Bambu Lab A1 Mini', widthMm: 180, heightMm: 180 },
  { id: 'bambu-a1', name: 'Bambu Lab A1', widthMm: 256, heightMm: 256 },
  { id: 'bambu-p1s', name: 'Bambu Lab P1S / P1P', widthMm: 256, heightMm: 256 },
  { id: 'bambu-x1c', name: 'Bambu Lab X1C / X1E', widthMm: 256, heightMm: 256 },
  { id: 'prusa-mini', name: 'Prusa MINI / MINI+', widthMm: 180, heightMm: 180 },
  { id: 'prusa-mk3s', name: 'Prusa MK3S+', widthMm: 250, heightMm: 210 },
  { id: 'prusa-mk4', name: 'Prusa MK4', widthMm: 250, heightMm: 210 },
  { id: 'ender3', name: 'Creality Ender 3 (V2/Pro)', widthMm: 220, heightMm: 220 },
  { id: 'custom', name: 'Outro (personalizado)', widthMm: 220, heightMm: 220 },
]
