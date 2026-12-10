import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import type { AssistantContext, AssistantSuggestion } from '../api'
import { kes } from '../format'
import { useLiveData } from '../live'
import { ReceiptPrinter, usePrinterStage } from '../ReceiptPrinter'
import type { CallReason, ItemStatus, MenuItem, Order, PaymentMethod, SessionView } from '../types'

type Tab = 'menu' | 'table' | 'extras'
type Cart = Record<number, { qty: number; note: string }>

const STATUS_LABEL: Record<ItemStatus, string> = {
  placed: 'Waiting for confirmation',
  accepted: 'Confirmed',
  preparing: 'Being prepared',
  ready: 'Ready',
  served: 'Served',
  cancelled: 'Cancelled',
}

const PAYMENT_LABEL: Record<PaymentMethod, string> = {
  cash: 'cash',
  card: 'card',
  mpesa: 'M-Pesa',
  airtel: 'Airtel Money',
}

const CALL_OPTIONS: { id: Exclude<CallReason, 'bill'>; label: string; icon: string }[] = [
  { id: 'assistance', label: 'I need help', icon: '🙋' },
  { id: 'water', label: 'Water, please', icon: '💧' },
  { id: 'problem', label: 'Problem with my order', icon: '⚠️' },
  { id: 'other', label: 'Something else', icon: '💬' },
]

const clock = (iso: string) =>
  new Date(iso).toLocaleTimeString('en-KE', { hour: '2-digit', minute: '2-digit' })

/** Adds up identical items across every phone's orders, skipping cancelled ones. */
function receiptLines(orders: Order[]) {
  const map = new Map<string, { key: string; name: string; price: number; qty: number }>()
  for (const o of orders) {
    for (const i of o.items) {
      if (i.status === 'cancelled') continue
      const key = `${i.name}|${i.price}`
      const cur = map.get(key)
      if (cur) cur.qty += i.qty
      else map.set(key, { key, name: i.name, price: i.price, qty: i.qty })
    }
  }
  return [...map.values()]
}

function Sheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="overlay" onClick={onClose}>
      <div className="sheet" role="dialog" aria-label={title} onClick={(e) => e.stopPropagation()}>
        <div className="sheet-head">
          <h2>{title}</h2>
          <button className="ghost" onClick={onClose} aria-label="Close">✕</button>
        </div>
        {children}
      </div>
    </div>
  )
}

type ChatMsg = { from: 'bot' | 'me'; text: string; suggestions?: AssistantSuggestion[] }

function HelpChat({ slug, onAdd }: { slug: string; onAdd: (lines: AssistantSuggestion['items']) => void }) {
  const [msgs, setMsgs] = useState<ChatMsg[]>([
    { from: 'bot', text: 'Karibu! Tell me the meal and your budget, for example: lunch, 800 bob for 3 of us.' },
  ])
  const [chips, setChips] = useState<string[]>(['Breakfast', 'Lunch', 'Supper', 'Snack'])
  const [ctx, setCtx] = useState<AssistantContext>({})
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const endRef = useRef<HTMLDivElement>(null)

  useEffect(() => { endRef.current?.scrollIntoView({ block: 'end' }) }, [msgs, busy])

  const send = async (message: string) => {
    const m = message.trim()
    if (!m || busy) return
    setText('')
    setChips([])
    setMsgs((x) => [...x, { from: 'me', text: m }])
    setBusy(true)
    try {
      const r = await api.assistant(slug, m, ctx)
      setCtx(r.context)
      setChips(r.quick_replies)
      setMsgs((x) => [...x, { from: 'bot', text: r.reply, suggestions: r.suggestions }])
    } catch (e) {
      setMsgs((x) => [...x, { from: 'bot', text: (e as Error).message || 'Something went wrong. Please try again.' }])
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="chat">
      <div className="chat-log" aria-live="polite">
        {msgs.map((m, n) => (
          <div key={n} className={`bubble ${m.from}`}>
            <p>{m.text}</p>
            {m.suggestions?.map((s) => (
              <div key={s.label} className="idea">
                <ul>
                  {s.items.map((i) => (
                    <li key={i.menu_item_id}>
                      <span>{i.emoji} {i.qty > 1 ? `${i.qty} × ` : ''}{i.name}</span>
                      <span>{kes(i.price * i.qty)}</span>
                    </li>
                  ))}
                </ul>
                <button className="add wide" onClick={() => onAdd(s.items)}>Add all · {kes(s.total)}</button>
              </div>
            ))}
          </div>
        ))}
        {busy && <div className="bubble bot"><p className="muted">Thinking…</p></div>}
        <div ref={endRef} />
      </div>
      {chips.length > 0 && (
        <div className="chips quick">
          {chips.map((c) => <button key={c} className="chip" onClick={() => send(c)}>{c}</button>)}
        </div>
      )}
      <form className="chat-input" onSubmit={(e) => { e.preventDefault(); void send(text) }}>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. supper, 1,500 for 2" maxLength={300} aria-label="Your message" />
        <button className="primary sm" type="submit" disabled={busy || !text.trim()}>Send</button>
      </form>
    </div>
  )
}

function StatusPill({ status }: { status: ItemStatus }) {
  return <span className={`pill st-${status}`}>{STATUS_LABEL[status]}</span>
}

// ---------- entry: scan, join, remember ----------

export default function Guest() {
  const { slug = '', number = '' } = useParams()
  const [params] = useSearchParams()
  const key = params.get('k')
  const storeKey = `tukule.session.${slug}.${number}`
  const [token, setToken] = useState<string | null>(() => localStorage.getItem(storeKey))
  const [joinError, setJoinError] = useState<string | null>(null)

  const join = useCallback(async () => {
    if (!key) {
      setJoinError('Please scan the QR code on your table to get started.')
      return
    }
    try {
      const r = await api.join(slug, Number(number), key)
      localStorage.setItem(storeKey, r.token)
      setToken(r.token)
      setJoinError(null)
    } catch (e) {
      setJoinError((e as Error).message)
    }
  }, [key, slug, number, storeKey])

  useEffect(() => {
    if (!token) join()
  }, [token, join])

  const leave = useCallback(() => {
    localStorage.removeItem(storeKey)
    setToken(null)
  }, [storeKey])

  if (!token) {
    return (
      <div className="splash">
        <div className="logo" aria-hidden="true">🍽️</div>
        {joinError ? (
          <>
            <h1>We couldn't open your table</h1>
            <p>{joinError}</p>
            {key && <button className="primary" onClick={join}>Try again</button>}
          </>
        ) : (
          <p className="muted">Setting up your table…</p>
        )}
      </div>
    )
  }
  return <GuestApp slug={slug} token={token} onLeave={leave} />
}

// ---------- the ordering app ----------

function GuestApp({ slug, token, onLeave }: { slug: string; token: string; onLeave: () => void }) {
  const session = useLiveData(() => api.session(token), token)
  const menu = useLiveData(() => api.menu(slug), slug, 15000)
  const [tab, setTab] = useState<Tab>('menu')
  const [cart, setCart] = useState<Cart>({})
  const [sheet, setSheet] = useState<null | 'cart' | 'call' | 'pay' | 'help'>(null)
  const [toast, setToast] = useState<string | null>(null)
  const [nick, setNick] = useState(() => localStorage.getItem('tukule.nick') ?? '')
  const [cartError, setCartError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const s = session.data
  const items = menu.data?.items
  const byId = useMemo(() => new Map((items ?? []).map((i) => [i.id, i])), [items])

  // A saved token the server no longer knows (for example after a data reset): start fresh.
  const sessionStatus = session.error?.status
  useEffect(() => {
    if (sessionStatus === 404) onLeave()
  }, [sessionStatus, onLeave])

  const flash = (message: string) => {
    setToast(message)
    window.setTimeout(() => setToast(null), 3500)
  }

  const lines = Object.entries(cart).flatMap(([id, c]) => {
    const item = byId.get(Number(id))
    return item ? [{ item, qty: c.qty, note: c.note }] : []
  })
  const cartCount = lines.reduce((n, l) => n + l.qty, 0)
  const cartTotal = lines.reduce((n, l) => n + l.item.price * l.qty, 0)

  const setQty = (id: number, qty: number) =>
    setCart((c) => {
      const next = { ...c }
      if (qty <= 0) delete next[id]
      else next[id] = { qty: Math.min(qty, 20), note: c[id]?.note ?? '' }
      return next
    })
  const setNote = (id: number, note: string) => setCart((c) => ({ ...c, [id]: { ...c[id], note } }))

  const send = async () => {
    const name = nick.trim()
    if (!name) {
      setCartError('Please enter your name so we know who ordered.')
      return
    }
    setBusy(true)
    setCartError(null)
    try {
      const next = await api.order(
        token,
        name,
        lines.map((l) => ({ menu_item_id: l.item.id, qty: l.qty, note: l.note.trim() || undefined })),
      )
      session.update(next)
      localStorage.setItem('tukule.nick', name)
      setCart({})
      setSheet(null)
      setTab('table')
      flash('Order sent! A waiter will confirm it shortly.')
    } catch (e) {
      setCartError((e as Error).message)
      menu.reload()
    } finally {
      setBusy(false)
    }
  }

  const callWaiter = async (reason: Exclude<CallReason, 'bill'>) => {
    try {
      session.update(await api.call(token, reason))
      setSheet(null)
      flash('A waiter has been notified and is on the way.')
    } catch (e) {
      flash((e as Error).message)
    }
  }

  const requestBill = async () => {
    setBusy(true)
    try {
      session.update(await api.bill(token))
      flash('Bill requested. Your waiter is on the way.')
    } catch (e) {
      flash((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  // While a payment prompt is out, nudge the server to check with Safaricom if the callback is late.
  const paying = s?.payment?.status === 'pending'
  const updateSession = session.update
  useEffect(() => {
    if (!paying) return
    const id = window.setInterval(() => {
      api.checkPayment(token).then(updateSession).catch(() => undefined)
    }, 5000)
    return () => window.clearInterval(id)
  }, [paying, token, updateSession])

  if (!s) {
    return (
      <div className="splash">
        <div className="logo" aria-hidden="true">🍽️</div>
        <p className="muted">{session.error ? session.error.message : 'Loading your table…'}</p>
      </div>
    )
  }

  if (s.closed_at) return <Receipt s={s} onNew={onLeave} />

  const openCall = s.calls.find((c) => c.reason !== 'bill')
  const readyCount = s.orders.reduce((n, o) => n + o.items.filter((i) => i.status === 'ready').length, 0)

  return (
    <div className="guest">
      <header className="g-head">
        <div>
          <div className="brand">{s.restaurant_name}</div>
          <div className="sub">Table {s.table_number}</div>
        </div>
        <button className="call-btn" onClick={() => setSheet('call')} disabled={!!openCall}>
          {openCall ? '🔔 Waiter notified' : '🔔 Call waiter'}
        </button>
      </header>
      {!session.online && <div className="offline">No connection. Reconnecting…</div>}

      <main className="g-main">
        {tab === 'menu' && <MenuTab items={items} cart={cart} setQty={setQty} onHelp={() => setSheet('help')} />}
        {tab === 'table' && <TableTab s={s} onBill={requestBill} onPay={() => setSheet('pay')} busy={busy} />}
        {tab === 'extras' && <ExtrasTab s={s} onCopied={() => flash('Password copied')} />}
      </main>

      {tab === 'menu' && cartCount > 0 && (
        <button className="cart-bar" onClick={() => setSheet('cart')}>
          <span>View order · {cartCount} item{cartCount === 1 ? '' : 's'}</span>
          <strong>{kes(cartTotal)}</strong>
        </button>
      )}

      <nav className="g-nav">
        <button className={tab === 'menu' ? 'on' : ''} onClick={() => setTab('menu')}>
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M4 5.5C4 4.7 4.7 4 5.5 4H11v15H5.5C4.7 19 4 18.3 4 17.5z"/><path d="M20 5.5c0-.8-.7-1.5-1.5-1.5H13v15h5.5c.8 0 1.5-.7 1.5-1.5z"/></svg>Menu
        </button>
        <button className={tab === 'table' ? 'on' : ''} onClick={() => setTab('table')}>
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6"/></svg>My table{readyCount > 0 && <i className="dot" aria-label="Something is ready" />}
        </button>
        <button className={tab === 'extras' ? 'on' : ''} onClick={() => setTab('extras')}>
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M2.5 9a14 14 0 0 1 19 0M5.5 12.5a9.5 9.5 0 0 1 13 0M8.6 16a5 5 0 0 1 6.8 0"/><circle cx="12" cy="19" r="1" fill="currentColor"/></svg>Wi-Fi &amp; more
        </button>
      </nav>

      {sheet === 'cart' && (
        <Sheet title="Your order" onClose={() => setSheet(null)}>
          {lines.map((l) => (
            <div key={l.item.id} className="cart-line">
              <div className="row">
                <span>{l.item.name}</span>
                <div className="stepper">
                  <button onClick={() => setQty(l.item.id, l.qty - 1)} aria-label={`Remove one ${l.item.name}`}>−</button>
                  <span>{l.qty}</span>
                  <button onClick={() => setQty(l.item.id, l.qty + 1)} aria-label={`Add one ${l.item.name}`}>+</button>
                </div>
              </div>
              <input
                className="note-input"
                value={l.note}
                maxLength={200}
                placeholder="Note (e.g. no onions)"
                onChange={(e) => setNote(l.item.id, e.target.value)}
              />
            </div>
          ))}
          <label className="field">
            Your name (so the table knows who ordered)
            <input value={nick} maxLength={30} onChange={(e) => setNick(e.target.value)} placeholder="e.g. Amina" />
          </label>
          {cartError && <div className="banner err">{cartError}</div>}
          <div className="row total"><span>Total</span><span>{kes(cartTotal)}</span></div>
          <button className="primary" onClick={send} disabled={busy || lines.length === 0}>
            {busy ? 'Sending…' : 'Send order'}
          </button>
        </Sheet>
      )}

      {(sheet === 'pay' || paying) && s.mpesa_enabled && (
        <PaySheet
          token={token}
          s={s}
          onClose={() => setSheet(null)}
          onChange={updateSession}
        />
      )}

      {sheet === 'help' && (
        <Sheet title="Help me choose" onClose={() => setSheet(null)}>
          <HelpChat
            slug={slug}
            onAdd={(lines) => {
              setCart((c) => {
                const next = { ...c }
                for (const l of lines) next[l.menu_item_id] = { qty: Math.min(20, (next[l.menu_item_id]?.qty ?? 0) + l.qty), note: next[l.menu_item_id]?.note ?? '' }
                return next
              })
              setSheet(null)
              flash('Added to your order. Check it, then send.')
            }}
          />
        </Sheet>
      )}

      {sheet === 'call' && (
        <Sheet title="How can we help?" onClose={() => setSheet(null)}>
          <div className="call-grid">
            {CALL_OPTIONS.map((o) => (
              <button key={o.id} className="call-option" onClick={() => callWaiter(o.id)}>
                <span aria-hidden="true">{o.icon}</span>
                {o.label}
              </button>
            ))}
          </div>
        </Sheet>
      )}

      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  )
}

// ---------- tabs ----------

function MenuTab({ items, cart, setQty, onHelp }: { items: MenuItem[] | undefined; cart: Cart; setQty: (id: number, qty: number) => void; onHelp: () => void }) {
  const [category, setCategory] = useState('All')
  if (!items) return <p className="muted center">Loading the menu…</p>
  if (items.length === 0) return <p className="muted center">The menu is empty. Please ask your waiter.</p>

  const categories = ['All', ...new Set(items.map((i) => i.category))]
  const shown = category === 'All' ? items : items.filter((i) => i.category === category)

  return (
    <>
      <button className="help-me" onClick={onHelp}>
        <span aria-hidden="true">💬</span>
        <span><strong>Not sure what to eat?</strong><small>Tell us your budget and we'll suggest dishes.</small></span>
      </button>
      <div className="chips">
        {categories.map((c) => (
          <button key={c} className={`chip ${c === category ? 'on' : ''}`} onClick={() => setCategory(c)}>
            {c}
          </button>
        ))}
      </div>
      <div className="menu-list">
        {shown.map((i) => {
          const qty = cart[i.id]?.qty ?? 0
          return (
            <article key={i.id} className={`dish ${i.available ? '' : 'soldout'}`}>
              <div className="photo">
                {i.photo_url ? <img src={i.photo_url} alt={i.name} loading="lazy" /> : <span aria-hidden="true">{i.emoji}</span>}
              </div>
              <div className="dish-body">
                <h3>{i.name}</h3>
                {i.description && <p className="muted">{i.description}</p>}
                <div className="dish-foot">
                  <strong>{kes(i.price)}</strong>
                  {!i.available ? (
                    <span className="pill st-cancelled">Sold out</span>
                  ) : qty === 0 ? (
                    <button className="add" onClick={() => setQty(i.id, 1)}>Add</button>
                  ) : (
                    <div className="stepper">
                      <button onClick={() => setQty(i.id, qty - 1)} aria-label={`Remove one ${i.name}`}>−</button>
                      <span>{qty}</span>
                      <button onClick={() => setQty(i.id, qty + 1)} aria-label={`Add one ${i.name}`}>+</button>
                    </div>
                  )}
                </div>
              </div>
            </article>
          )
        })}
      </div>
    </>
  )
}

function TableTab({ s, onBill, onPay, busy }: { s: SessionView; onBill: () => void; onPay: () => void; busy: boolean }) {
  if (s.orders.length === 0) {
    return (
      <div className="card empty">
        <p><strong>You haven't ordered yet.</strong></p>
        <p className="muted">Pick something from the menu and it will show up here.</p>
      </div>
    )
  }
  const lines = receiptLines(s.orders)
  return (
    <>
      {[...s.orders].reverse().map((o) => (
        <section key={o.id} className="card order">
          <h3>{o.nickname}'s order <span className="muted">· {clock(o.created_at)}</span></h3>
          {o.items.map((i) => (
            <div key={i.id} className={`line ${i.status === 'cancelled' ? 'struck' : ''}`}>
              <div>
                <strong>{i.qty}×</strong> {i.name}
                {i.note && <div className="note">“{i.note}”</div>}
              </div>
              <StatusPill status={i.status} />
            </div>
          ))}
        </section>
      ))}

      <section className="card bill">
        <h3>Your table's bill</h3>
        {lines.map((l) => (
          <div className="row" key={l.key}>
            <span>{l.qty}× {l.name}</span>
            <span>{kes(l.price * l.qty)}</span>
          </div>
        ))}
        <div className="row total"><span>Total</span><span>{kes(s.total)}</span></div>
        {s.bill_requested_at ? (
          <div className="banner ok">
            🧾 Your waiter is bringing the bill. You can pay with M-Pesa, Airtel Money, card or cash, and the waiter will confirm your payment.
          </div>
        ) : (
          <button className="primary" onClick={onBill} disabled={busy || s.total === 0}>Request the bill</button>
        )}
        {s.mpesa_enabled && s.total > 0 && (
          <button className="primary mpesa" onClick={onPay} disabled={busy}>Pay {kes(s.total)} with M-Pesa</button>
        )}
        {!s.mpesa_enabled && s.total > 0 && (
          <p className="muted small">Paying from your phone isn't switched on here yet. Please pay your waiter.</p>
        )}
        {s.payment?.status === 'review' && <div className="banner err">{s.payment.message}</div>}
        <p className="muted small">Everyone at this table shares one bill. Ordering more after asking for the bill is fine.</p>
      </section>
    </>
  )
}

function PaySheet({
  token, s, onClose, onChange,
}: { token: string; s: SessionView; onClose: () => void; onChange: (next: SessionView) => void }) {
  const [phone, setPhone] = useState(() => localStorage.getItem('tukule.phone') ?? '')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const p = s.payment
  const pending = p?.status === 'pending'

  const send = async () => {
    setBusy(true)
    setError(null)
    try {
      const next = await api.payMpesa(token, phone.trim())
      localStorage.setItem('tukule.phone', phone.trim())
      onChange(next)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Sheet title="Pay with M-Pesa" onClose={pending ? () => undefined : onClose}>
      {pending ? (
        <div className="paying">
          <div className="logo" aria-hidden="true">📲</div>
          <h3>Check your phone</h3>
          <p>
            We sent a prompt for <strong>{kes(p?.amount ?? s.total)}</strong> to the number ending {p?.phone_last3}.
            Enter your M-Pesa PIN to finish.
          </p>
          <p className="muted small">This page updates by itself. The prompt expires after about a minute.</p>
        </div>
      ) : (
        <>
          <p>
            Total for the table: <strong>{kes(s.total)}</strong>. The prompt goes to the phone number you enter below.
          </p>
          {p && p.status !== 'succeeded' && p.status !== 'review' && <div className="banner err">{p.message}</div>}
          <label className="field">
            <span>Safaricom number</span>
            <input
              type="tel"
              inputMode="tel"
              autoComplete="tel"
              placeholder="0712 345 678"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
            />
          </label>
          {error && <div className="banner err">{error}</div>}
          <button className="primary" onClick={send} disabled={busy || !phone.trim()}>
            {busy ? 'Sending…' : p ? 'Send the prompt again' : 'Send the prompt'}
          </button>
        </>
      )}
    </Sheet>
  )
}

function ExtrasTab({ s, onCopied }: { s: SessionView; onCopied: () => void }) {
  const wifi = s.wifi
  const copy = async () => {
    if (!wifi?.password) return
    try {
      await navigator.clipboard.writeText(wifi.password)
      onCopied()
    } catch {
      /* the password is on screen to type by hand */
    }
  }
  return (
    <>
      <section className="card">
        <h3>📶 Free Wi-Fi</h3>
        {wifi && wifi.name ? (
          <>
            <div className="row"><span className="muted">Network</span><strong>{wifi.name}</strong></div>
            <div className="row"><span className="muted">Password</span><strong className="mono">{wifi.password || 'No password'}</strong></div>
            {wifi.password && <button className="ghost-btn" onClick={copy}>Copy password</button>}
          </>
        ) : (
          <p className="muted">Ask your waiter for the Wi-Fi details.</p>
        )}
      </section>
      <section className="card">
        <h3>🎮 Games</h3>
        <p className="muted">Games for your table, and for the whole restaurant, are coming soon.</p>
      </section>
    </>
  )
}

function Receipt({ s, onNew }: { s: SessionView; onNew: () => void }) {
  const lines = receiptLines(s.orders)
  const stage = usePrinterStage()
  return (
    <div className="guest">
      <main className="g-main">
        <ReceiptPrinter.Root stage={stage}>
          <ReceiptPrinter.Machine>
            <ReceiptPrinter.Screen>
              <div className="printer-total">
                <span>Table {s.table_number}</span>
                <strong>{kes(s.total)}</strong>
              </div>
              <ReceiptPrinter.Status />
            </ReceiptPrinter.Screen>
          </ReceiptPrinter.Machine>

          <ReceiptPrinter.Output>
            <ReceiptPrinter.Paper>
              <h1>Asante sana!</h1>
              <p className="muted small">
                {s.restaurant_name}
                {s.payment_method && ` · paid with ${PAYMENT_LABEL[s.payment_method]}`}
              </p>
              <hr />
              {lines.map((l) => (
                <div className="row" key={l.key}>
                  <span>{l.qty}× {l.name}</span>
                  <span>{kes(l.price * l.qty)}</span>
                </div>
              ))}
              <div className="row total"><span>Total</span><span>{kes(s.total)}</span></div>
              {s.payment?.status === 'succeeded' && s.payment.receipt && (
                <p className="muted small">M-Pesa code: <strong className="mono">{s.payment.receipt}</strong></p>
              )}
              <p className="muted small">Karibu tena!</p>
            </ReceiptPrinter.Paper>
          </ReceiptPrinter.Output>
        </ReceiptPrinter.Root>
        <button className="primary" onClick={onNew}>Start a new order</button>
      </main>
    </div>
  )
}
