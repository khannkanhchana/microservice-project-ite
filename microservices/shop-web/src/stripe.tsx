import { useMemo, useState, type FormEvent } from 'react'
import { loadStripe, type Appearance, type Stripe, type StripeCheckoutFormConfirmEvent } from '@stripe/stripe-js'
import { EmbeddedCheckout, EmbeddedCheckoutProvider } from '@stripe/react-stripe-js'
import {
  CheckoutElementsProvider, CheckoutForm, CheckoutFormProvider, PaymentElement, useCheckoutElements, useCheckoutForm,
} from '@stripe/react-stripe-js/checkout'
import { api, money, type Payment, type UiMode } from './api'
import { useLoad } from './hooks'
import { go } from './router'

let stripe: Promise<Stripe | null> | undefined
const getStripe = (key: string) => (stripe ??= loadStripe(key))

const variables = { colorPrimary: '#0b6b53', colorText: '#1c2b26', borderRadius: '8px', fontFamily: 'system-ui, sans-serif' }
const appearance: Appearance = {
  theme: 'stripe', variables,
  rules: { '.Input': { boxShadow: 'none', border: '1px solid #cbd8d2' }, '.Tab--selected': { borderColor: '#0b6b53' } },
}

const result = (p: Payment) => `/orders/${p.order_id}/result?payment=${p.payment_id}`

function ElementsPayment({ payment, email: known }: { payment: Payment; email: string }) {
  const state = useCheckoutElements()
  const [email, setEmail] = useState(known)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  if (state.type === 'loading') return <p role="status">Loading payment methods…</p>
  if (state.type === 'error') return <p className="error" role="alert">{state.error.message}</p>

  const pay = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    // Declined cards return an error here. 3D Secure opens its own window.
    const outcome = await state.checkout.confirm({ email, redirect: 'if_required' })
    if (outcome.type === 'error') {
      setError(outcome.error.message)
      setBusy(false)
    } else go(result(payment))
  }
  return (
    <form onSubmit={pay} className="stack">
      <label>Email<input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></label>
      {/* Link's sign-up box opens after the card number and swallows the first click on Pay. */}
      <PaymentElement options={{ wallets: { link: 'never' } }} />
      {error && <p className="error" role="alert">{error}</p>}
      <button disabled={busy}>{busy ? 'Processing…' : `Pay ${money(payment.amount)}`}</button>
    </form>
  )
}

function FormPayment({ payment }: { payment: Payment }) {
  const state = useCheckoutForm()
  const [error, setError] = useState('')
  if (state.type === 'loading') return <p role="status">Loading Stripe form…</p>
  if (state.type === 'error') return <p className="error" role="alert">{state.error.message}</p>
  const confirm = async (event: StripeCheckoutFormConfirmEvent) => {
    setError('')
    const outcome = await state.checkout.confirm({ formConfirmEvent: event, redirect: 'if_required' })
    if (outcome.type === 'error') setError(outcome.error.message)
    else go(result(payment))
  }
  return <>
    <CheckoutForm onConfirm={confirm} onLoadError={(e) => setError(e.error.message ?? 'The form could not load.')} />
    {error && <p className="error" role="alert">{error}</p>}
  </>
}

export function StripePayment({ order, mode, email, publishableKey }: { order: string; mode: UiMode; email: string; publishableKey: string }) {
  const { data: payment, error, reload } = useLoad(() => api.stripe(order, mode), [order, mode])
  const sdk = useMemo(() => getStripe(publishableKey), [publishableKey])
  if (error) return <div className="stack"><p className="error" role="alert">{error}</p><button onClick={reload}>Try again</button></div>
  if (!payment) return <p role="status">Preparing payment…</p>
  if (mode === 'hosted_page') return <a className="button" href={payment.url!}>Continue to Stripe</a>
  const clientSecret = payment.client_secret!
  if (mode === 'embedded_page') return (
    <EmbeddedCheckoutProvider key={clientSecret} stripe={sdk} options={{ clientSecret }}><EmbeddedCheckout /></EmbeddedCheckoutProvider>
  )
  if (mode === 'form') return (
    <CheckoutFormProvider key={clientSecret} stripe={sdk} options={{ clientSecret, appearance: { variables } }}>
      <FormPayment payment={payment} />
    </CheckoutFormProvider>
  )
  return (
    <CheckoutElementsProvider key={clientSecret} stripe={sdk} options={{ clientSecret, elementsOptions: { appearance } }}>
      <ElementsPayment payment={payment} email={email} />
    </CheckoutElementsProvider>
  )
}
