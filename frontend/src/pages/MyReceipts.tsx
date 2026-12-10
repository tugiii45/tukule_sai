import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ReceiptActions, ReceiptBody } from '../ReceiptDoc'
import { kes } from '../format'
import { dateLabel, savedReceipts } from '../receipt'

export default function MyReceipts() {
  const [list, setList] = useState(savedReceipts)
  const [open, setOpen] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const refresh = (m: string) => { setNote(m); setList(savedReceipts()); setOpen(null) }
  const current = list.find((r) => r.id === open)

  return (
    <div className="home">
      <header className="home-hero">
        <h1>My receipts</h1>
        <p>Receipts you kept on this phone. They are not stored anywhere else.</p>
      </header>
      <main className="home-body">
        {note && <p className="banner" role="status">{note}</p>}
        {current ? (
          <>
            <button className="link" onClick={() => setOpen(null)}>← All receipts</button>
            <article className="printer-paper receipt-doc"><ReceiptBody r={current} /></article>
            <ReceiptActions r={current} onNote={refresh} />
          </>
        ) : list.length === 0 ? (
          <p className="muted center">Nothing kept yet. After you pay, choose "Keep on this phone" on your receipt.</p>
        ) : (
          <div className="stack">
            {list.map((r) => (
              <button key={r.id} className="card saved-row" onClick={() => setOpen(r.id)}>
                <span><strong>{r.restaurant}</strong><small>{dateLabel(r.closed)} · Table {r.table} · {r.receiptNo}</small></span>
                <strong>{kes(r.total)}</strong>
              </button>
            ))}
          </div>
        )}
        <Link to="/" className="link center">Back to start</Link>
      </main>
    </div>
  )
}
