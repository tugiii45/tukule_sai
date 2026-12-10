import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'

export default function Home() {
  const [slug, setSlug] = useState('')
  const navigate = useNavigate()

  const go = (e: FormEvent) => {
    e.preventDefault()
    const s = slug.trim()
    if (s) navigate(`/staff/${encodeURIComponent(s)}`)
  }

  return (
    <div className="home">
      <header className="home-hero">
        <svg className="home-mark" aria-hidden="true" viewBox="0 0 48 48" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="M24 4l20 20-20 20L4 24z" />
          <path d="M24 14l10 10-10 10-10-10z" />
          <circle cx="24" cy="24" r="2.5" fill="currentColor" />
        </svg>
        <h1>Tukule Sai</h1>
        <p>Order, call your waiter and get the bill, all from your table.</p>
      </header>
      <main className="home-body">
        <form className="card stack" onSubmit={go}>
          <h2>Restaurant staff</h2>
          <label className="field">
            Restaurant slug (the short name used in your links)
            <input value={slug} onChange={(e) => setSlug(e.target.value)} placeholder="e.g. Demo" autoCapitalize="off" />
          </label>
          <button className="primary" type="submit">Open staff screens</button>
        </form>
        <p className="center"><Link to="/receipts" className="link">My receipts</Link></p>
        <p className="muted small center">Guests arrive by scanning the QR code on their table.</p>
      </main>
    </div>
  )
}
