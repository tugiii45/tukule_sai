import { BrowserRouter, Link, Route, Routes } from 'react-router-dom'
import Guest from './pages/Guest'
import Home from './pages/Home'
import MyReceipts from './pages/MyReceipts'
import Staff from './pages/Staff'

function NotFound() {
  return (
    <div className="splash">
      <h1>Page not found</h1>
      <p>If you are at a restaurant, please scan the QR code on your table.</p>
      <Link to="/" className="link">Back to start</Link>
    </div>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/receipts" element={<MyReceipts />} />
        <Route path="/t/:slug/:number" element={<Guest />} />
        <Route path="/staff/:slug/*" element={<Staff />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </BrowserRouter>
  )
}
