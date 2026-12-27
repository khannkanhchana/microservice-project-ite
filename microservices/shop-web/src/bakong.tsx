import { useEffect, useState } from 'react'
import { api, money } from './api'
import { useLoad, useWatch } from './hooks'
import { go } from './router'

export function BakongPayment({ order }: { order: string }) {
  const { data: payment, error, reload } = useLoad(() => api.bakong(order), [order])
  const watched = useWatch(payment?.payment_id)
  const [deadline, setDeadline] = useState(0)
  const [now, setNow] = useState(Date.now())

  useEffect(() => {
    if (!payment) return
    setNow(Date.now())
    setDeadline(Date.now() + (payment.expires_in_ms ?? 0))
  }, [payment])
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  useEffect(() => {
    if (watched?.status === 'PAID') go(`/orders/${order}/result?payment=${watched.payment_id}`)
  }, [watched, order])

  if (error) return <div className="stack"><p className="error" role="alert">{error}</p><button onClick={reload}>Try again</button></div>
  if (!payment || !deadline) return <p role="status">Creating your QR…</p>

  const left = Math.max(0, Math.ceil((deadline - now) / 1000))
  if (!left) return (
    <div className="qr stack">
      <h3>This QR has expired</h3>
      <p>If you already paid, wait here. We are still checking, and you should not pay again.</p>
      <button onClick={() => { setDeadline(0); reload() }}>Get a new QR</button>
    </div>
  )
  const check = watched?.next_check_in_ms
  return (
    <div className="qr stack">
      <img src={`data:image/png;base64,${payment.image_base64}`} alt={`KHQR code to pay ${money(payment.amount)}`} />
      <strong className="amount">{money(payment.amount)}</strong>
      <p>Scan with Bakong or any KHQR bank app.</p>
      <p className="countdown" role="timer">{Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')} left</p>
      <p className="muted" role="status">Waiting for payment{check ? `. Next bank check in ${Math.ceil(check / 1000)}s` : '…'}</p>
    </div>
  )
}
