import { StrictMode, useEffect, useRef, useState, type FormEvent, type MouseEvent, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { api, money, type CartItem, type Order, type Product, type Profile, type UiMode } from './api'
import { accessToken, finishLogin, login, logout } from './auth'
import { BakongPayment } from './bakong'
import { settled, useLoad, useWatch } from './hooks'
import { go, usePath } from './router'
import { StripePayment } from './stripe'
import './style.css'

const Link = ({ to, children, className }: { to: string; children: ReactNode; className?: string }) => (
  <a href={to} className={className} onClick={(e: MouseEvent) => {
    if (e.ctrlKey || e.metaKey || e.shiftKey) return
    e.preventDefault()
    go(to)
  }}>{children}</a>
)
const Failure = ({ text, retry }: { text: string; retry?: () => void }) => (
  <div className="stack"><p className="error" role="alert">{text}</p>{retry && <button onClick={retry}>Try again</button>}</div>
)

function Products({ add }: { add: (p: Product) => void }) {
  const { data, error, reload } = useLoad(api.products, [])
  if (error) return <Failure text={error} retry={reload} />
  if (!data) return <p role="status">Loading products…</p>
  return <>
    <h1>Products</h1>
    {!data.length && <p>No products yet.</p>}
    <ul className="grid">{data.map((p) => (
      <li key={p.id} className="card stack">
        <h2><Link to={`/products/${p.id}`}>{p.name}</Link></h2>
        <strong>{money(p.price)}</strong>
        <span className="muted">{p.quantity > 0 ? `${p.quantity} in stock` : 'Out of stock'}</span>
        <button disabled={p.quantity < 1} onClick={() => add(p)}>Add to cart</button>
      </li>
    ))}</ul>
  </>
}

function ProductPage({ id, add }: { id: string; add: (p: Product) => void }) {
  const { data: p, error, reload } = useLoad(() => api.product(id), [id])
  const [added, setAdded] = useState(false)
  if (error) return <div className="stack"><Failure text={error} retry={reload} /><Link to="/">All products</Link></div>
  if (!p) return <p role="status">Loading product…</p>
  return <div className="stack">
    <Link to="/">All products</Link>
    <section className="card stack">
      <h1>{p.name}</h1>
      <strong className="amount">{money(p.price)}</strong>
      <span>{p.quantity > 0 ? `${p.quantity} in stock` : 'Out of stock'}</span>
      <small className="muted break">Product ID: {p.id}</small>
      <button disabled={p.quantity < 1} onClick={() => { add(p); setAdded(true) }}>Add to cart</button>
      {added && <p role="status">Added. <Link to="/cart">Go to cart</Link></p>}
    </section>
  </div>
}

const Contact = ({ profile }: { profile: Profile }) => (
  <p>{[profile.given_name, profile.family_name].filter(Boolean).join(' ') || profile.username}<br />
    <span className="muted break">{profile.email}{profile.phone_number && <><br />{profile.phone_number}</>}</span></p>
)

function Cart({ cart, change }: { cart: CartItem[]; change: (items: CartItem[]) => void }) {
  const loggedIn = !!accessToken()
  const { data: profile, error: profileError, reload } = useLoad(async () => (loggedIn ? api.profile() : null), [loggedIn])
  const [phone, setPhone] = useState('')
  const [address, setAddress] = useState({ street: '', postal_code: '', city: 'Phnom Penh' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  if (!cart.length) return <><h1>Cart</h1><p>Your cart is empty. <Link to="/">Browse products</Link></p></>
  const place = async (event: FormEvent) => {
    event.preventDefault()
    if (!accessToken()) return login('/cart')
    setBusy(true)
    try {
      if (!profile?.phone_number) await api.completeProfile(phone.replace(/[\s-]/g, ''))
      const order = await api.place(address, cart)
      change([])
      go(`/checkout/${order.order_id}`)
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  const field = (name: keyof typeof address, label: string, autoComplete: string) => (
    <label>{label}<input required value={address[name]} autoComplete={autoComplete}
      onChange={(e) => setAddress({ ...address, [name]: e.target.value })} /></label>
  )
  return <>
    <h1>Cart</h1>
    <div className="columns">
      <ul className="lines card">{cart.map((item) => (
        <li key={item.product.id}>
          <span>{item.product.name}</span>
          <input type="number" aria-label={`Quantity of ${item.product.name}`} min={1} max={Math.min(100, item.product.quantity)} value={item.quantity}
            onChange={(e) => {
              const quantity = Math.max(1, Math.min(100, item.product.quantity, Number(e.target.value) || 1))
              change(cart.map((i) => (i === item ? { ...i, quantity } : i)))
            }} />
          <span>{money(item.product.price * item.quantity)}</span>
          <button type="button" className="plain" onClick={() => change(cart.filter((i) => i !== item))}>Remove</button>
        </li>
      ))}<li className="total"><span>Total</span><span>{money(cart.reduce((sum, i) => sum + i.product.price * i.quantity, 0))}</span></li></ul>
      <form className="card stack" onSubmit={place}>
        {loggedIn && <>
          <h2>Your details</h2>
          {profileError ? <Failure text={profileError} />
            : !profile ? <p role="status">Loading your profile…</p>
            : <Contact profile={profile} />}
          {profileError && <button type="button" onClick={reload}>Load my profile again</button>}
          {profile && !profile.phone_number && <label>Phone number<input required type="tel" value={phone} autoComplete="tel"
            pattern="\+?[0-9 \-]{8,20}" title="8 to 15 digits" onChange={(e) => setPhone(e.target.value)} /></label>}
        </>}
        <h2>Delivery address</h2>
        {field('street', 'Street', 'street-address')}
        {field('postal_code', 'Postal code', 'postal-code')}
        {field('city', 'City', 'address-level2')}
        {error && <p className="error" role="alert">{error}</p>}
        <button disabled={busy || (loggedIn && !profile)}>{busy ? 'Placing order…' : accessToken() ? 'Place order' : 'Log in to place order'}</button>
      </form>
    </div>
  </>
}

const Summary = ({ order }: { order: Order }) => (
  <section className="card">
    <h2>Order summary</h2>
    <ul className="lines">
      {order.items.map((i, n) => <li key={n}><span>{i.name} × {i.quantity}</span><span>{money(i.subtotal)}</span></li>)}
      <li className="total"><span>Total</span><span>{money(order.total)}</span></li>
    </ul>
  </section>
)

const MODES: Record<UiMode, string> = {
  elements: 'Our page (elements)', form: 'Stripe form (form)',
  embedded_page: 'Full Stripe page here (embedded_page)', hosted_page: 'Go to Stripe (hosted_page)',
}

function Checkout({ id, mode }: { id: string; mode: UiMode }) {
  const { data: order, error, reload } = useLoad(() => api.order(id), [id])
  const { data: config } = useLoad(api.config, [])
  const { data: profile, error: profileError } = useLoad(api.profile, [])
  const [method, setMethod] = useState<'bakong' | 'stripe'>(mode === 'elements' ? 'bakong' : 'stripe')
  if (error) return <Failure text={error} retry={reload} />
  // A profile problem must not stop the payment of an existing order.
  if (!order || !config || (!profile && !profileError)) return <p role="status">Loading order…</p>
  if (order.status !== 'PENDING') return <OrderPage id={id} />
  return <>
    <h1>Checkout</h1>
    <div className="columns">
      <section className="card stack">
        <fieldset className="methods">
          <legend>Payment method</legend>
          <label><input type="radio" name="method" checked={method === 'bakong'} onChange={() => setMethod('bakong')} />Bakong KHQR</label>
          <label><input type="radio" name="method" checked={method === 'stripe'} onChange={() => setMethod('stripe')} />Card and more</label>
        </fieldset>
        {method === 'bakong' ? <BakongPayment order={id} />
          : config.stripe_enabled ? <StripePayment order={id} mode={mode} email={profile?.email ?? ''} publishableKey={config.stripe_publishable_key!} />
          : <p className="error" role="alert">Stripe is not set up yet. Add the Stripe test keys to the payment service.</p>}
      </section>
      <div className="stack">
        <Summary order={order} />
        {profile && <section className="card stack"><h2>Your details</h2><Contact profile={profile} /></section>}
        <details className="card"><summary>Compare Stripe UI modes</summary>
          <ul className="stack">{(Object.keys(MODES) as UiMode[]).map((m) => (
            <li key={m}>{m === mode ? <strong>{MODES[m]}</strong> : <a href={`/checkout/${id}?mode=${m}`}>{MODES[m]}</a>}</li>
          ))}</ul>
        </details>
      </div>
    </div>
  </>
}

function Result({ id, payment }: { id: string; payment: string | null }) {
  // Arriving here proves nothing. Only the status confirmed by the webhook or Bakong counts.
  const watched = useWatch(payment)
  if (watched?.status === 'PAID') return <OrderPage id={id} thanks />
  if (settled(watched)) return <div className="stack"><h1>Payment not completed</h1><Link className="button" to={`/checkout/${id}`}>Return to checkout</Link></div>
  return <div className="stack"><h1>Confirming your payment</h1><p role="status">This usually takes a few seconds. Please do not pay again.</p>
    <Link to={`/checkout/${id}`}>I did not finish paying</Link></div>
}

function OrderPage({ id, thanks }: { id: string; thanks?: boolean }) {
  const { data: order, error, reload } = useLoad(() => api.order(id), [id])
  useEffect(() => {
    // The payment is confirmed; the order follows within seconds if order-service was briefly down.
    if (thanks && order?.status === 'PENDING') { const t = setTimeout(reload, 3000); return () => clearTimeout(t) }
  }, [thanks, order, reload])
  if (error) return <Failure text={error} retry={reload} />
  if (!order) return <p role="status">Loading order…</p>
  return <div className="stack">
    <h1>{thanks ? 'Payment received. Thank you!' : 'Order'}</h1>
    <p>Status: <span className={`badge ${order.status}`}>{order.status}</span></p>
    {order.paid_with && <p>Paid with {order.paid_with === 'bakong' ? 'Bakong KHQR' : 'Stripe'}<br /><small className="muted break">Reference: {order.transaction_reference}</small></p>}
    <Summary order={order} />
    {order.status === 'PENDING' && !thanks && <Link className="button" to={`/checkout/${id}`}>Pay now</Link>}
    <Link to="/orders">All my orders</Link>
  </div>
}

function Orders() {
  const { data, error, reload } = useLoad(api.orders, [])
  if (error) return <Failure text={error} retry={reload} />
  if (!data) return <p role="status">Loading orders…</p>
  return <><h1>My orders</h1>{!data.length && <p>You have no orders yet.</p>}
    <ul className="lines card">{data.map((o) => (
      <li key={o.order_id}><Link to={`/orders/${o.order_id}`}>{o.items.map((i) => i.name).join(', ')}</Link>
        <span>{money(o.total)}</span><span className={`badge ${o.status}`}>{o.status}</span></li>
    ))}</ul></>
}

function Callback() {
  const [error, setError] = useState('')
  const started = useRef(false)
  useEffect(() => {
    if (started.current) return // The code works only once, and StrictMode runs effects twice.
    started.current = true
    finishLogin(location.search).then((to) => go(to, true), (e) => setError(e.message))
  }, [])
  return error ? <Failure text={error} retry={() => login('/')} /> : <p role="status">Logging you in…</p>
}

function App() {
  const path = usePath()
  const url = new URL(path, location.origin)
  const [cart, setCart] = useState<CartItem[]>(() => JSON.parse(localStorage.getItem('cart') ?? '[]'))
  const change = (items: CartItem[]) => { localStorage.setItem('cart', JSON.stringify(items)); setCart(items) }
  const add = (product: Product) => {
    const limit = Math.min(100, product.quantity)
    change(cart.some((i) => i.product.id === product.id)
      ? cart.map((i) => (i.product.id === product.id ? { product, quantity: Math.min(limit, i.quantity + 1) } : i))
      : [...cart, { product, quantity: 1 }])
  }
  const [, section, id, page] = url.pathname.split('/')
  const mode = url.searchParams.get('mode') as UiMode | null
  const guarded = (view: ReactNode) => accessToken() ? view
    : <div className="stack"><h1>Please log in</h1><button onClick={() => login(path)}>Log in</button></div>
  const view = section === 'callback' ? <Callback />
    : section === 'cart' ? <Cart cart={cart} change={change} />
    : section === 'checkout' && id ? guarded(<Checkout key={id} id={id} mode={mode && mode in MODES ? mode : 'elements'} />)
    : section === 'orders' && id && page === 'result' ? guarded(<Result id={id} payment={url.searchParams.get('payment')} />)
    : section === 'orders' ? guarded(id ? <OrderPage id={id} /> : <Orders />)
    : section === 'products' && id ? <ProductPage key={id} id={id} add={add} />
    : <Products add={add} />
  return <>
    <header><Link to="/" className="brand">ISTAD Shop</Link><nav>
      <Link to="/cart">Cart ({cart.reduce((n, i) => n + i.quantity, 0)})</Link>
      <Link to="/orders">My orders</Link>
      {accessToken() ? <button className="plain" onClick={logout}>Log out</button> : <button className="plain" onClick={() => login(path)}>Log in</button>}
    </nav></header>
    <main>{view}</main>
  </>
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
