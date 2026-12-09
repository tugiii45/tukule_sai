import { useState } from 'react'
import { api } from '../api'
import { kes } from '../format'
import type { StaffProps } from '../types'
import { LiveBadge } from '../ui'
import { useStaffData } from '../useStaff'

/** Flip an item to "sold out" the moment the kitchen runs out, so guests can't order it. */
export default function StaffMenu(props: StaffProps) {
  const { data, online, sapi, reload } = useStaffData(props, () => api.menu(props.slug))
  const [error, setError] = useState<string | null>(null)

  const toggle = async (id: number, available: boolean) => {
    setError(null)
    try {
      await sapi.setAvailability(id, available)
      await reload()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const groups = new Map<string, NonNullable<typeof data>['items']>()
  for (const item of data?.items ?? []) {
    groups.set(item.category, [...(groups.get(item.category) ?? []), item])
  }

  return (
    <main className="s-main">
      <div className="bar">
        <h1 className="screen-title">Menu availability</h1>
        <LiveBadge online={online} />
      </div>
      <p className="muted">Tap an item when it runs out. Guests see it as "Sold out" straight away. Add or edit dishes in the Django admin.</p>
      {error && <div className="banner err">{error}</div>}

      {!data ? (
        <p className="muted">Loading…</p>
      ) : (
        [...groups.entries()].map(([category, items]) => (
          <section key={category} className="card">
            <h3>{category}</h3>
            {items.map((i) => (
              <div key={i.id} className="row menu-row">
                <span>
                  {i.emoji} {i.name} <span className="muted">· {kes(i.price)}</span>
                </span>
                <button className={i.available ? 'chip on' : 'chip off'} onClick={() => toggle(i.id, !i.available)}>
                  {i.available ? 'Available' : 'Sold out'}
                </button>
              </div>
            ))}
          </section>
        ))
      )}
    </main>
  )
}
