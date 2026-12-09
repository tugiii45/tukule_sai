import { QRCodeSVG } from 'qrcode.react'
import type { StaffProps } from '../types'
import { useStaffData } from '../useStaff'

export default function QrCodes(props: StaffProps) {
  const { data, error } = useStaffData(props, (a) => a.qrLinks())
  const onLocalhost = ['localhost', '127.0.0.1'].includes(window.location.hostname)

  // Use the address this page was opened on, so the codes point at the right place.
  const here = (url: string) => {
    const u = new URL(url)
    return `${window.location.origin}${u.pathname}${u.search}`
  }

  return (
    <main className="s-main">
      <div className="bar no-print">
        <h1 className="screen-title">Table QR codes</h1>
        <button className="primary sm" onClick={() => window.print()}>Print</button>
      </div>

      {onLocalhost && (
        <div className="banner err no-print">
          You opened this page as <strong>localhost</strong>, so phones can't open these codes. To print codes that work
          on guests' phones, open this page using your computer's Wi-Fi address instead (for example http://192.168.1.20:5173).
          Once the site is online, use its real web address.
        </div>
      )}
      <p className="muted no-print">Each code carries a secret key for its table. Keep spare printouts private.</p>
      {error && <div className="banner err">{error.message}</div>}

      {!data ? (
        <p className="muted">Loading…</p>
      ) : (
        <div className="qr-grid">
          {data.links.map((l) => (
            <figure key={l.table} className="qr-card">
              <QRCodeSVG value={here(l.url)} size={150} marginSize={2} />
              <figcaption>
                <strong>Table {l.table}</strong>
                <span>Scan to order</span>
                <a className="link no-print" href={here(l.url)} target="_blank" rel="noreferrer">Open link</a>
              </figcaption>
            </figure>
          ))}
        </div>
      )}
    </main>
  )
}
