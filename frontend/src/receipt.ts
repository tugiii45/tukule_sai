// Everything about a guest's receipt that is not a screen: building it from the session, drawing it
// as a picture, and keeping copies on the guest's own phone (localStorage, nothing leaves the device).

import { kes } from './format'
import type { SessionView } from './types'

export interface ReceiptData {
  id: string
  restaurant: string
  receiptNo: string
  table: number
  opened: string
  closed: string
  lines: { name: string; qty: number; price: number }[]
  guests: { name: string; total: number }[]
  total: number
  method: string | null
  mpesaCode: string | null
  phoneLast3: string | null
  savedAt?: string
}

export function buildReceipt(s: SessionView, slug: string, methodLabel: string | null): ReceiptData {
  const lines = new Map<string, { name: string; qty: number; price: number }>()
  const guests = new Map<string, number>()
  for (const o of s.orders) {
    for (const i of o.items) {
      if (i.status === 'cancelled') continue
      const key = `${i.name}|${i.price}`
      const cur = lines.get(key)
      if (cur) cur.qty += i.qty
      else lines.set(key, { name: i.name, qty: i.qty, price: i.price })
      guests.set(o.nickname, (guests.get(o.nickname) ?? 0) + i.price * i.qty)
    }
  }
  const paid = s.payment?.status === 'succeeded' ? s.payment : null
  return {
    id: `${slug}-${s.session_id}`,
    restaurant: s.restaurant_name ?? 'Restaurant',
    receiptNo: `TS-${String(s.session_id).padStart(5, '0')}`,
    table: s.table_number,
    opened: s.opened_at,
    closed: s.closed_at ?? new Date().toISOString(),
    lines: [...lines.values()],
    guests: [...guests.entries()].map(([name, total]) => ({ name, total })),
    total: s.total,
    method: methodLabel,
    mpesaCode: paid?.receipt ?? null,
    phoneLast3: paid?.phone_last3 ?? null,
  }
}

export const dateLabel = (iso: string) =>
  new Date(iso).toLocaleDateString('en-KE', { day: 'numeric', month: 'short', year: 'numeric' })
export const timeLabel = (iso: string) =>
  new Date(iso).toLocaleTimeString('en-KE', { hour: '2-digit', minute: '2-digit' })

export function stayLabel(r: ReceiptData): string {
  const mins = Math.max(0, Math.round((Date.parse(r.closed) - Date.parse(r.opened)) / 60000))
  return mins < 60 ? `${mins} min` : `${Math.floor(mins / 60)}h ${mins % 60}m`
}

// ---------- saved on this phone ----------

const KEY = 'tukule.receipts'
const MAX_SAVED = 40

export function savedReceipts(): ReceiptData[] {
  try {
    const list = JSON.parse(localStorage.getItem(KEY) ?? '[]')
    return Array.isArray(list) ? list : []
  } catch {
    return []
  }
}

function write(list: ReceiptData[]) {
  try { localStorage.setItem(KEY, JSON.stringify(list.slice(0, MAX_SAVED))) } catch { /* storage full or blocked */ }
}

export const isSaved = (id: string) => savedReceipts().some((r) => r.id === id)

export function saveReceipt(r: ReceiptData) {
  write([{ ...r, savedAt: new Date().toISOString() }, ...savedReceipts().filter((x) => x.id !== r.id)])
}

export function removeReceipt(id: string) {
  write(savedReceipts().filter((r) => r.id !== id))
}

// ---------- as a picture ----------

export function drawReceipt(r: ReceiptData): HTMLCanvasElement {
  const W = 520, PAD = 32, SCALE = 2
  const mono = 'ui-monospace, Consolas, "Courier New", monospace'
  const rows: { text: string; right?: string; size?: number; bold?: boolean; gap?: number; rule?: boolean; center?: boolean; muted?: boolean }[] = []
  const add = (text: string, o: Partial<(typeof rows)[number]> = {}) => rows.push({ text, ...o })
  const rule = () => rows.push({ text: '', rule: true, gap: 8 })

  add(r.restaurant, { size: 22, bold: true, center: true })
  add('Tukule Sai · receipt', { center: true, muted: true, size: 13 })
  rule()
  add('Receipt no.', { right: r.receiptNo })
  add('Table', { right: String(r.table) })
  add('Date', { right: dateLabel(r.closed) })
  add('Time', { right: `${timeLabel(r.opened)} to ${timeLabel(r.closed)} (${stayLabel(r)})` })
  rule()
  for (const l of r.lines) {
    add(`${l.qty} × ${l.name}`, { right: kes(l.price * l.qty) })
    if (l.qty > 1) add(`   @ ${kes(l.price)} each`, { muted: true, size: 12 })
  }
  rule()
  add('Total', { right: kes(r.total), size: 20, bold: true })
  if (r.method) add('Paid with', { right: r.method })
  if (r.mpesaCode) add('M-Pesa code', { right: r.mpesaCode, bold: true })
  if (r.phoneLast3) add('Phone', { right: `***${r.phoneLast3}` })
  if (r.guests.length > 1) {
    rule()
    add('Who ordered what', { bold: true })
    for (const g of r.guests) add(g.name, { right: kes(g.total) })
  }
  rule()
  add('Asante sana! Karibu tena.', { center: true })

  const heightOf = (row: (typeof rows)[number]) => (row.rule ? 16 : (row.size ?? 15) + 12) + (row.gap ?? 0)
  const H = PAD * 2 + rows.reduce((n, row) => n + heightOf(row), 0)
  const canvas = document.createElement('canvas')
  canvas.width = W * SCALE
  canvas.height = H * SCALE
  const c = canvas.getContext('2d')!
  c.scale(SCALE, SCALE)
  c.fillStyle = '#fffdf8'
  c.fillRect(0, 0, W, H)
  c.fillStyle = '#e8a91e'
  c.fillRect(0, 0, W, 6)

  let y = PAD
  for (const row of rows) {
    const h = heightOf(row)
    if (row.rule) {
      c.strokeStyle = '#cfc7b4'
      c.setLineDash([5, 4])
      c.beginPath()
      c.moveTo(PAD, y + 8)
      c.lineTo(W - PAD, y + 8)
      c.stroke()
    } else {
      const size = row.size ?? 15
      c.font = `${row.bold ? '700 ' : ''}${size}px ${mono}`
      c.fillStyle = row.muted ? '#6b7a71' : '#1c2b22'
      c.textBaseline = 'alphabetic'
      const base = y + size + 2
      if (row.center) {
        c.textAlign = 'center'
        c.fillText(row.text, W / 2, base)
      } else {
        c.textAlign = 'left'
        let left = row.text
        const room = row.right ? W - PAD * 2 - c.measureText(row.right).width - 12 : W - PAD * 2
        while (left.length > 3 && c.measureText(left).width > room) left = left.slice(0, -2)
        if (left !== row.text) left += '…'
        c.fillText(left, PAD, base)
        if (row.right) {
          c.textAlign = 'right'
          c.fillText(row.right, W - PAD, base)
        }
      }
    }
    y += h
  }
  return canvas
}

/** Shares the picture (WhatsApp etc.) where the phone supports it, otherwise downloads it. */
export async function saveReceiptImage(r: ReceiptData): Promise<'shared' | 'downloaded'> {
  const blob: Blob = await new Promise((resolve, reject) =>
    drawReceipt(r).toBlob((b) => (b ? resolve(b) : reject(new Error('Could not make the picture'))), 'image/png'),
  )
  const name = `receipt-${r.receiptNo}.png`
  const file = new File([blob], name, { type: 'image/png' })
  if (navigator.canShare?.({ files: [file] })) {
    try {
      await navigator.share({ files: [file], title: `${r.restaurant} receipt` })
      return 'shared'
    } catch (e) {
      if ((e as Error).name === 'AbortError') return 'shared'
    }
  }
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 4000)
  return 'downloaded'
}
