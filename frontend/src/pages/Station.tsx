import { useState } from 'react'
import { ageLabel, minutesSince, useNow } from '../format'
import type { ItemStatus, KitchenItem, Station as StationName, StaffProps } from '../types'
import { LiveBadge } from '../ui'
import { useStaffData } from '../useStaff'

interface Ticket {
  orderId: number
  table: number
  since: string
  items: KitchenItem[]
}

export default function Station(props: StaffProps & { station: StationName }) {
  const { station } = props
  const { data, online, sapi, reload } = useStaffData(props, (a) => a.station(station), station)
  const now = useNow(10000)
  const [error, setError] = useState<string | null>(null)

  const advance = async (id: number, status: ItemStatus) => {
    setError(null)
    try {
      await sapi.setItemStatus(id, status)
      await reload()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  // One ticket per order, oldest first (the server already sorts oldest first).
  const tickets: Ticket[] = []
  for (const i of data?.items ?? []) {
    let t = tickets.find((x) => x.orderId === i.order_id)
    if (!t) {
      t = { orderId: i.order_id, table: i.table_number, since: i.created_at, items: [] }
      tickets.push(t)
    }
    t.items.push(i)
  }

  return (
    <main className="s-main">
      <div className="bar">
        <h1 className="screen-title">{station === 'kitchen' ? '🍳 Kitchen' : '🍹 Bar'}</h1>
        <LiveBadge online={online} />
      </div>
      {error && <div className="banner err">{error}</div>}

      {!data ? (
        <p className="muted">Loading tickets…</p>
      ) : tickets.length === 0 ? (
        <div className="card"><p>No tickets right now. New orders appear here as soon as a waiter accepts them.</p></div>
      ) : (
        <div className="tickets">
          {tickets.map((t) => {
            const mins = minutesSince(t.since, now)
            return (
              <section key={t.orderId} className={`ticket ${mins >= 20 ? 'very-late' : mins >= 10 ? 'late' : ''}`}>
                <div className="ticket-head">
                  <strong>Table {t.table}</strong>
                  <span>{ageLabel(t.since, now)}</span>
                </div>
                {t.items.map((i) => (
                  <div key={i.id} className="ticket-line">
                    <div>
                      <strong>{i.qty}×</strong> {i.name}
                      {i.note && <div className="note">“{i.note}”</div>}
                    </div>
                    {i.status === 'accepted' && (
                      <button className="primary sm" onClick={() => advance(i.id, 'preparing')}>Start</button>
                    )}
                    {i.status === 'preparing' && (
                      <button className="done sm" onClick={() => advance(i.id, 'ready')}>Ready</button>
                    )}
                    {i.status === 'ready' && <span className="pill st-ready">Ready, waiting for pickup</span>}
                  </div>
                ))}
              </section>
            )
          })}
        </div>
      )}
    </main>
  )
}
