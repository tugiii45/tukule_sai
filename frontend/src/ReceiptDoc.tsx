import { useState } from 'react'
import { kes } from './format'
import { dateLabel, isSaved, removeReceipt, saveReceipt, saveReceiptImage, stayLabel, timeLabel } from './receipt'
import type { ReceiptData } from './receipt'

/** The itemised receipt itself. Shown on the printer paper and on the saved receipts page. */
export function ReceiptBody({ r }: { r: ReceiptData }) {
  return (
    <>
      <h1>{r.restaurant}</h1>
      <p className="muted small">Asante sana for dining with us.</p>
      <hr />
      <div className="row"><span>Receipt no.</span><span>{r.receiptNo}</span></div>
      <div className="row"><span>Table</span><span>{r.table}</span></div>
      <div className="row"><span>Date</span><span>{dateLabel(r.closed)}</span></div>
      <div className="row"><span>Time</span><span>{timeLabel(r.opened)} to {timeLabel(r.closed)}</span></div>
      <div className="row"><span>Stayed</span><span>{stayLabel(r)}</span></div>
      <hr />
      {r.lines.map((l) => (
        <div key={`${l.name}|${l.price}`}>
          <div className="row"><span>{l.qty}× {l.name}</span><span>{kes(l.price * l.qty)}</span></div>
          {l.qty > 1 && <div className="row each"><span>{kes(l.price)} each</span><span /></div>}
        </div>
      ))}
      <div className="row total"><span>Total</span><span>{kes(r.total)}</span></div>
      {r.method && <div className="row"><span>Paid with</span><span>{r.method}</span></div>}
      {r.mpesaCode && <div className="row"><span>M-Pesa code</span><strong>{r.mpesaCode}</strong></div>}
      {r.phoneLast3 && <div className="row"><span>Phone</span><span>***{r.phoneLast3}</span></div>}
      {r.guests.length > 1 && (
        <>
          <hr />
          <p className="small"><strong>Who ordered what</strong></p>
          {r.guests.map((g) => (
            <div className="row" key={g.name}><span>{g.name}</span><span>{kes(g.total)}</span></div>
          ))}
        </>
      )}
      <hr />
      <p className="muted small center">Karibu tena!</p>
    </>
  )
}

/** Save as picture, print or save as PDF, and keep a copy on this phone. */
export function ReceiptActions({ r, onNote }: { r: ReceiptData; onNote?: (m: string) => void }) {
  const [saved, setSaved] = useState(() => isSaved(r.id))
  const [busy, setBusy] = useState(false)
  const note = (m: string) => onNote?.(m)

  const picture = async () => {
    setBusy(true)
    try {
      const how = await saveReceiptImage(r)
      note(how === 'downloaded' ? 'Receipt picture saved to your downloads.' : 'Receipt shared.')
    } catch (e) {
      note((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const keep = () => {
    if (saved) removeReceipt(r.id)
    else saveReceipt(r)
    setSaved(!saved)
    note(saved ? 'Removed from this phone.' : 'Kept on this phone. Find it on the start page under My receipts.')
  }

  return (
    <div className="receipt-actions">
      <button className="primary sm" onClick={picture} disabled={busy}>Save as picture</button>
      <button className="ghost-btn" onClick={() => window.print()}>Print or PDF</button>
      <button className={`ghost-btn ${saved ? 'on' : ''}`} onClick={keep}>{saved ? '✓ Kept on this phone' : 'Keep on this phone'}</button>
    </div>
  )
}
