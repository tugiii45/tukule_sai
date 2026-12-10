import type {
  CallReason,
  FloorTable,
  ItemStatus,
  KitchenItem,
  MenuItem,
  OrderItem,
  PaymentMethod,
  SessionView,
  Station,
} from './types'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

// Blank locally (Vite proxies /api). On Render it is the API's address.
const API_BASE = ((import.meta.env.VITE_API_URL as string | undefined) ?? '').replace(/\/+$/, '')

async function request<T>(method: string, path: string, body?: unknown, pin?: string): Promise<T> {
  const headers: Record<string, string> = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (pin) headers['X-Staff-Pin'] = pin

  let res: Response
  try {
    res = await fetch(API_BASE + path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  } catch {
    throw new ApiError(0, 'No connection. Check your internet and try again.')
  }
  if (!res.ok) {
    let message = 'Something went wrong. Please try again.'
    try {
      const j = await res.json()
      if (typeof j.detail === 'string') message = j.detail
    } catch {
      /* keep the default message */
    }
    throw new ApiError(res.status, message)
  }
  return res.json() as Promise<T>
}

// ---------- guests ----------

export interface OrderLine {
  menu_item_id: number
  qty: number
  note?: string
}

export type AssistantContext = Record<string, unknown>
export interface AssistantSuggestion {
  label: string
  total: number
  items: { menu_item_id: number; name: string; emoji: string; price: number; qty: number }[]
}
export interface AssistantReply {
  reply: string
  quick_replies: string[]
  context: AssistantContext
  suggestions: AssistantSuggestion[]
}

export const api = {
  menu: (slug: string) =>
    request<{ restaurant: { name: string; slug: string }; items: MenuItem[] }>('GET', `/api/r/${slug}/menu`),
  assistant: (slug: string, message: string, context: AssistantContext) =>
    request<AssistantReply>('POST', `/api/r/${slug}/assistant`, { message, context }),
  join: (slug: string, number: number, key: string) =>
    request<{ token: string; table_number: number; restaurant_name: string }>(
      'POST', `/api/r/${slug}/tables/${number}/join`, { key },
    ),
  session: (token: string) => request<SessionView>('GET', `/api/session/${token}`),
  order: (token: string, nickname: string, items: OrderLine[]) =>
    request<SessionView>('POST', `/api/session/${token}/orders`, { nickname, items }),
  call: (token: string, reason: Exclude<CallReason, 'bill'>) =>
    request<SessionView>('POST', `/api/session/${token}/call`, { reason }),
  bill: (token: string) => request<SessionView>('POST', `/api/session/${token}/bill`),
  payMpesa: (token: string, phone: string) =>
    request<SessionView>('POST', `/api/session/${token}/pay/mpesa`, { phone }),
  checkPayment: (token: string) => request<SessionView>('POST', `/api/session/${token}/pay/mpesa/check`),
}

// ---------- staff ----------

const pinKey = (slug: string) => `tukule.pin.${slug}`
export const getPin = (slug: string) => localStorage.getItem(pinKey(slug)) ?? ''
export const savePin = (slug: string, pin: string) => localStorage.setItem(pinKey(slug), pin)
export const clearPin = (slug: string) => localStorage.removeItem(pinKey(slug))

export function staffApi(slug: string, pin: string) {
  const base = `/api/staff/${slug}`
  return {
    floor: () => request<{ restaurant: string; tables: FloorTable[] }>('GET', `${base}/floor`, undefined, pin),
    table: (number: number) =>
      request<{ table_number: number; session: SessionView | null }>('GET', `${base}/tables/${number}`, undefined, pin),
    acceptOrder: (orderId: number) =>
      request<{ accepted: number }>('POST', `${base}/orders/${orderId}/accept`, undefined, pin),
    setItemStatus: (itemId: number, status: ItemStatus) =>
      request<OrderItem>('POST', `${base}/items/${itemId}/status`, { status }, pin),
    station: (station: Station) =>
      request<{ station: Station; items: KitchenItem[] }>('GET', `${base}/kitchen?station=${station}`, undefined, pin),
    resolveCall: (callId: number) =>
      request<{ resolved: boolean }>('POST', `${base}/calls/${callId}/resolve`, undefined, pin),
    closeSession: (sessionId: number, payment_method: PaymentMethod) =>
      request<{ closed: boolean; total: number }>('POST', `${base}/sessions/${sessionId}/close`, { payment_method }, pin),
    setAvailability: (itemId: number, available: boolean) =>
      request<{ id: number; available: boolean }>('POST', `${base}/menu/${itemId}/availability`, { available }, pin),
    qrLinks: () => request<{ links: { table: number; url: string }[] }>('GET', `${base}/qr-links`, undefined, pin),
  }
}

export type StaffApi = ReturnType<typeof staffApi>
