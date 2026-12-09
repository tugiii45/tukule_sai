import { useEffect, useRef, useState } from 'react'
import { ageLabel, kes, useNow } from '../format'
import type { CallReason, FloorTable, ItemStatus, PaymentMethod, StaffProps, TableState } from '../types'
import { LiveBadge } from '../ui'
import { useStaffData } from '../useStaff'

const STATE_LABEL: Record<TableState, string> = {
  free: 'Free',
  seated: 'Seated',
  new_order: 'New order',
  cooking: 'Cooking',
  ready: 'Food ready',
  served: 'Served',
  help: 'Needs help',
  bill: 'Wants the bill',
  paying: 'Paying (M-Pesa)',
}

const CALL_LABEL: Record<CallReason, string> = {
  assistance: 'Needs help',
  water: 'Wants water',
  problem: 'Problem with order',
  other: 'Needs something',
  bill: 'Wants the bill',
}

const ITEM_LABEL: Record<ItemStatus, string> = {
  placed: 'New',
  accepted: 'Accepted',
  preparing: 'Cooking',
  ready: 'Ready',
  served: 'Served',
  cancelled: 'Cancelled',
}

const PAYMENTS: { id: PaymentMethod; label: string }[] = [
  { id: 'cash', label: 'Cash' },
  { id: 'card', label: 'Card' },
  { id: 'mpesa', label: 'M-Pesa' },
  { id: 'airtel', label: 'Airtel Money' },
]

function beep() {
  try {
    const ctx = new AudioContext()
    const osc = ctx.createOscillator()
    const gain = ctx.createGain()
    osc.connect(gain)
    gain.connect(ctx.destination)
    osc.frequency.value = 880
    gain.gain.value = 0.08
    osc.start()
    osc.stop(ctx.currentTime + 0.18)
    osc.onended = () => ctx.close()
  } catch {
    /* sound is a nice-to-have; browsers may block it until the page is tapped */
  }
}

export default function Floor(props: StaffProps) {
  const { data, online } = useStaffData(props, (a) => a.floor())
  const [selected, setSelected] = useState<number | null>(null)
  const now = useNow()

  const tables = data?.tables
  const counts = { new_order: 0, help: 0, bill: 0, ready: 0 }
  tables?.forEach((t) => {
    if (t.state in counts) counts[t.state as keyof typeof counts] += 1
  })
  const attention = counts.new_order + counts.help + counts.bill

  // Beep when something new needs attention (but not for what was already waiting at page load).
  const prev = useRef(0)
  const first = useRef(true)
  const loaded = data !== null
  useEffect(() => {
    if (!loaded) return
    if (!first.current && attention > prev.current) beep()
    first.current = false
    prev.current = attention
  }, [attention, loaded])

  useEffect(() => {
    document.title = attention > 0 ? `(${attention}) Tukule Sai` : 'Tukule Sai'
    return () => {
      document.title = 'Tukule Sai'
    }
  }, [attention])

  return (
    <main className="s-main">
      <div className="bar">
        <div className="summary">
          <Stat n={counts.new_order} label="New orders" state="new_order" />
          <Stat n={counts.help} label="Need help" state="help" />
          <Stat n={counts.bill} label="Want the bill" state="bill" />
          <Stat n={counts.ready} label="Food ready" state="ready" />
        </div>
        <LiveBadge online={online} />
      </div>

      {!tables ? (
        <p className="muted">Loading the floor…</p>
      ) : tables.length === 0 ? (
        <div className="card"><p>No tables yet. Add tables in the Django admin and they will appear here.</p></div>
      ) : (
        <div className="floor-grid">
          {tables.map((t) => (
            <Tile key={t.number} t={t} now={now} onClick={() => setSelected(t.number)} />
          ))}
        </div>
      )}

      <div className="legend">
        {(Object.keys(STATE_LABEL) as TableState[]).map((s) => (
          <span key={s} className={`legend-item st-${s}`}>{STATE_LABEL[s]}</span>
        ))}
      </div>

      {selected !== null && <TableDrawer props={props} number={selected} onClose={() => setSelected(null)} />}
    </main>
  )
}

function Stat({ n, label, state }: { n: number; label: string; state: TableState }) {
  return (
    <div className={`stat ${n > 0 ? `st-${state} active` : ''}`}>
      <strong>{n}</strong>
      <span>{label}</span>
    </div>
  )
}

function Tile({ t, now, onClick }: { t: FloorTable; now: number; onClick: () => void }) {
  return (
    <button className={`tile st-${t.state}`} onClick={onClick}>
      <div className="tile-top">
        <span className="tile-no">{t.number}</span>
        <span className="tile-state">{STATE_LABEL[t.state]}</span>
      </div>
      {t.session_id !== null && t.opened_at && (
        <>
          <div className="tile-meta">
            {t.guests > 0 ? `${t.guests} guest${t.guests === 1 ? '' : 's'} · ` : ''}seated {ageLabel(t.opened_at, now)}
          </div>
          <div className="tile-total">{kes(t.total)}</div>
        </>
      )}
      {t.calls.map((c) => (
        <div key={c.id} className="tile-call">🔔 {CALL_LABEL[c.reason]} · {ageLabel(c.created_at, now)}</div>
      ))}
      {t.pending > 0 && <span className="tile-badge">{t.pending} new</span>}
      {t.ready > 0 && <span className="tile-badge ready">{t.ready} ready</span>}
    </button>
  )
}

function TableDrawer({ props, number, onClose }: { props: StaffProps; number: number; onClose: () => void }) {
  const { data, online, sapi, reload } = useStaffData(props, (a) => a.table(number), String(number))
  const now = useNow()
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [method, setMethod] = useState<PaymentMethod | null>(null)

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true)
    setActionError(null)
    try {
      await fn()
      await reload()
    } catch (e) {
      setActionError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const s = data?.session

  return (
    <div className="overlay right" onClick={onClose}>
      <aside className="drawer" onClick={(e) => e.stopPropagation()} aria-label={`Table ${number}`}>
        <div className="sheet-head">
          <h2>Table {number}</h2>
          <button className="ghost" onClick={onClose} aria-label="Close">✕</button>
        </div>
        {!online && <div className="offline">No connection. Reconnecting…</div>}
        {actionError && <div className="banner err">{actionError}</div>}

        {!data ? (
          <p className="muted">Loading…</p>
        ) : !s ? (
          <div className="card"><p>No guests at this table right now.</p></div>
        ) : (
          <>
            <p className="muted">
              Seated {ageLabel(s.opened_at, now)}
              {ageLabel(s.opened_at, now) === 'just now' ? '' : ' ago'}
            </p>

            {s.calls.map((c) => (
              <div key={c.id} className="call-row">
                <span>
                  🔔 {CALL_LABEL[c.reason]} <span className="muted">· {ageLabel(c.created_at, now)}</span>
                </span>
                <button className="primary sm" disabled={busy} onClick={() => act(() => sapi.resolveCall(c.id))}>
                  On my way
                </button>
              </div>
            ))}

            {s.orders.length === 0 && <div className="card"><p className="muted">No orders yet.</p></div>}
            {[...s.orders].reverse().map((o) => {
              const waiting = o.items.some((i) => i.status === 'placed')
              return (
                <section key={o.id} className={`card order ${waiting ? 'new' : ''}`}>
                  <div className="row">
                    <h3>{o.nickname}</h3>
                    <span className="muted">{ageLabel(o.created_at, now)}</span>
                  </div>
                  {o.items.map((i) => (
                    <div key={i.id} className={`line ${i.status === 'cancelled' ? 'struck' : ''}`}>
                      <div>
                        <strong>{i.qty}×</strong> {i.name} <span className="muted small">({i.station})</span>
                        {i.note && <div className="note">“{i.note}”</div>}
                      </div>
                      <div className="line-actions">
                        <span className={`pill st-${i.status}`}>{ITEM_LABEL[i.status]}</span>
                        {(i.status === 'placed' || i.status === 'accepted') && (
                          <button
                            className="link-btn"
                            disabled={busy}
                            onClick={() => {
                              if (window.confirm(`Cancel ${i.qty}× ${i.name}?`)) act(() => sapi.setItemStatus(i.id, 'cancelled'))
                            }}
                          >
                            Cancel
                          </button>
                        )}
                        {i.status === 'ready' && (
                          <button className="primary sm" disabled={busy} onClick={() => act(() => sapi.setItemStatus(i.id, 'served'))}>
                            Served
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                  {waiting && (
                    <button className="primary" disabled={busy} onClick={() => act(() => sapi.acceptOrder(o.id))}>
                      Accept order and send to kitchen/bar
                    </button>
                  )}
                </section>
              )
            })}

            <section className="card bill">
              <div className="row total"><span>Total</span><span>{kes(s.total)}</span></div>
              {s.payment?.status === 'pending' && (
                <div className="banner ok">📲 M-Pesa prompt sent to a guest ({kes(s.payment.amount)}). Waiting for the PIN.</div>
              )}
              {s.payment?.status === 'review' && (
                <div className="banner err">⚠️ M-Pesa payment {s.payment.receipt ?? ''} needs your review: check the amount, then close the table below.</div>
              )}
              {s.payment && ['failed', 'cancelled'].includes(s.payment.status) && (
                <div className="banner">Last M-Pesa attempt: {s.payment.message}</div>
              )}
              {s.bill_requested_at && <div className="banner ok">🧾 Bill requested {ageLabel(s.bill_requested_at, now)} ago</div>}
              <h3>Close table</h3>
              <div className="chips">
                {PAYMENTS.map((p) => (
                  <button key={p.id} className={`chip ${method === p.id ? 'on' : ''}`} onClick={() => setMethod(p.id)}>
                    {p.label}
                  </button>
                ))}
              </div>
              {method && (
                <button
                  className="primary"
                  disabled={busy}
                  onClick={() => {
                    if (s.payment?.status === 'pending' && !window.confirm('An M-Pesa prompt is still waiting. Close the table anyway?')) return
                    act(async () => {
                      await sapi.closeSession(s.session_id, method)
                      onClose()
                    })
                  }}
                >
                  Confirm {kes(s.total)} paid by {PAYMENTS.find((p) => p.id === method)?.label}
                </button>
              )}
              <p className="muted small">
                This records the payment and frees the table. When a guest pays with M-Pesa from their phone, the table closes by itself.
              </p>
            </section>
          </>
        )}
      </aside>
    </div>
  )
}
