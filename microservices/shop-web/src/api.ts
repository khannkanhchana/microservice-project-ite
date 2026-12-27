import { accessToken } from './auth'

export type UiMode = 'elements' | 'form' | 'embedded_page' | 'hosted_page'
export type Product = { id: string; name: string; price: number; quantity: number }
export type Profile = {
  username: string; given_name: string | null; family_name: string | null; email: string; phone_number: string | null
}
export type CartItem = { product: Product; quantity: number }
export type Order = {
  order_id: string; status: string; total: string; currency: string
  items: { name: string; quantity: number; price: string; subtotal: string }[]
  paid_with: 'bakong' | 'stripe' | null; transaction_reference: string | null
}
export type Payment = {
  payment_id: string; order_id: string; method: 'bakong' | 'stripe'; amount: string; currency: string
  status: 'PENDING' | 'VERIFYING' | 'PAID' | 'FAILED' | 'EXPIRED' | 'CANCELLED'
  transaction_reference: string | null; image_base64: string | null
  expires_in_ms: number | null; next_check_in_ms: number | null
  client_secret: string | null; url: string | null
}
export type Config = { stripe_publishable_key: string | null; stripe_enabled: boolean; bakong_merchant_name: string | null }

async function call<T>(path: string, body?: unknown): Promise<T> {
  const token = accessToken()
  const response = await fetch('/api/v1' + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: {
      ...(token && { Authorization: `Bearer ${token}` }),
      ...(body !== undefined && { 'Content-Type': 'application/json' }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    const problem = await response.json().catch(() => null)
    if (response.status === 401) sessionStorage.removeItem('token')
    throw new Error(typeof problem?.detail === 'string' ? problem.detail : 'The service is unavailable. Try again.')
  }
  return response.json()
}

export const api = {
  config: () => call<Config>('/checkout/config'),
  products: () => call<Product[]>('/products'),
  product: (id: string) => call<Product>(`/products/${encodeURIComponent(id)}`),
  profile: () => call<Profile>('/shop/profile'),
  completeProfile: (phone_number: string) => call<Profile>('/shop/profile', { phone_number }),
  orders: () => call<Order[]>('/shop/orders'),
  order: (id: string) => call<Order>(`/shop/orders/${id}`),
  place: (address: { street: string; postal_code: string; city: string }, items: CartItem[]) =>
    call<Order>('/shop/orders', {
      ...address,
      items: items.map((i) => ({ product_id: i.product.id, name: i.product.name, quantity: i.quantity })),
    }),
  bakong: (order: string) => call<Payment>(`/checkout/orders/${order}/bakong`, {}),
  stripe: (order: string, ui_mode: UiMode) => call<Payment>(`/checkout/orders/${order}/stripe`, { ui_mode }),
  payment: (id: string) => call<Payment>(`/checkout/payments/${id}`),
}

export const money = (value: string | number) =>
  new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(Number(value))
