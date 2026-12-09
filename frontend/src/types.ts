export type ItemStatus = 'placed' | 'accepted' | 'preparing' | 'ready' | 'served' | 'cancelled'
export type Station = 'kitchen' | 'bar'
export type PaymentMethod = 'cash' | 'card' | 'mpesa' | 'airtel'
export type CallReason = 'assistance' | 'water' | 'problem' | 'other' | 'bill'

export interface MenuItem {
  id: number
  category: string
  name: string
  description: string
  price: number
  photo_url: string | null
  emoji: string
  station: Station
  available: boolean
}

export interface OrderItem {
  id: number
  name: string
  price: number
  qty: number
  note: string | null
  station: Station
  status: ItemStatus
  created_at: string
  updated_at: string
}

export interface Order {
  id: number
  nickname: string
  created_at: string
  items: OrderItem[]
}

export interface Call {
  id: number
  reason: CallReason
  created_at: string
}

export type PaymentStatus = 'pending' | 'succeeded' | 'failed' | 'cancelled' | 'review'

export interface PaymentView {
  id: number
  status: PaymentStatus
  amount: number
  phone_last3: string
  receipt: string | null
  message: string
  created_at: string
}

export interface SessionView {
  session_id: number
  table_number: number
  opened_at: string
  closed_at: string | null
  bill_requested_at: string | null
  payment_method: PaymentMethod | null
  total: number
  orders: Order[]
  calls: Call[]
  mpesa_enabled?: boolean
  payment?: PaymentView | null
  restaurant_name?: string
  wifi?: { name: string; password: string }
}

export type TableState = 'free' | 'seated' | 'new_order' | 'cooking' | 'ready' | 'served' | 'help' | 'bill' | 'paying'

export interface FloorTable {
  number: number
  state: TableState
  session_id: number | null
  opened_at: string | null
  guests: number
  total: number
  pending: number
  ready: number
  calls: Call[]
}

export interface StaffProps {
  slug: string
  pin: string
  onAuthError: () => void
}

export interface KitchenItem extends OrderItem {
  order_id: number
  table_number: number
}
