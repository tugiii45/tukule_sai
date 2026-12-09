import { useCallback, useState } from 'react'
import type { FormEvent } from 'react'
import { NavLink, Route, Routes, useParams } from 'react-router-dom'
import { clearPin, getPin, savePin, staffApi } from '../api'
import Floor from './Floor'
import QrCodes from './QrCodes'
import Station from './Station'
import StaffMenu from './StaffMenu'

function PinLogin({ slug, onLogin }: { slug: string; onLogin: (pin: string) => void }) {
  const [pin, setPin] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const attempt = pin.trim()
    setBusy(true)
    setError(null)
    try {
      await staffApi(slug, attempt).floor() // the floor call doubles as the PIN check
      savePin(slug, attempt)
      onLogin(attempt)
    } catch (err) {
      const status = (err as { status?: number }).status
      if (status === 401) setError('Wrong PIN. Please try again.')
      else if (status === 404) setError(`There is no restaurant called "${slug}". Check the web address.`)
      else setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="splash">
      <div className="logo" aria-hidden="true">🍽️</div>
      <h1>Staff sign-in</h1>
      <p className="muted">{slug}</p>
      <form className="card stack" onSubmit={submit}>
        <label className="field">
          Staff PIN
          <input
            type="password"
            inputMode="numeric"
            autoComplete="off"
            autoFocus
            value={pin}
            onChange={(e) => setPin(e.target.value)}
          />
        </label>
        {error && <div className="banner err">{error}</div>}
        <button className="primary" type="submit" disabled={busy || !pin.trim()}>
          {busy ? 'Checking…' : 'Sign in'}
        </button>
        {import.meta.env.DEV && <p className="muted small">Development PIN: 1234 (change it with the STAFF_PIN setting).</p>}
      </form>
    </div>
  )
}

export default function Staff() {
  const { slug = '' } = useParams()
  const [pin, setPin] = useState(() => getPin(slug))
  const logout = useCallback(() => {
    clearPin(slug)
    setPin('')
  }, [slug])

  if (!pin) return <PinLogin slug={slug} onLogin={setPin} />

  const props = { slug, pin, onAuthError: logout }
  return (
    <div className="staff">
      <header className="s-head no-print">
        <div className="brand">Tukule Sai <span>· {slug}</span></div>
        <nav>
          <NavLink to={`/staff/${slug}`} end>Floor</NavLink>
          <NavLink to={`/staff/${slug}/kitchen`}>Kitchen</NavLink>
          <NavLink to={`/staff/${slug}/bar`}>Bar</NavLink>
          <NavLink to={`/staff/${slug}/menu`}>Menu</NavLink>
          <NavLink to={`/staff/${slug}/qr`}>QR codes</NavLink>
        </nav>
        <button className="ghost" onClick={logout}>Log out</button>
      </header>
      <Routes>
        <Route index element={<Floor {...props} />} />
        <Route path="kitchen" element={<Station {...props} station="kitchen" />} />
        <Route path="bar" element={<Station {...props} station="bar" />} />
        <Route path="menu" element={<StaffMenu {...props} />} />
        <Route path="qr" element={<QrCodes {...props} />} />
      </Routes>
    </div>
  )
}
