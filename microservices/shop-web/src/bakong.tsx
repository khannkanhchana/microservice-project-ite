import { useEffect, useState } from 'react'
import { api } from './api'
import { useLoad, useWatch } from './hooks'
import { go } from './router'

export function BakongPayment({ order }: { order: string }) {
  const { data: config } = useLoad(() => api.config(), [])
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
  const check = watched?.next_check_in_ms
  const merchant = config?.bakong_merchant_name || 'Na Shop'
  const symbol = payment.currency === 'KHR' ? '៛' : '$'
  const amount = Number(payment.amount).toLocaleString('en-US', {
    minimumFractionDigits: payment.currency === 'KHR' ? 0 : 2,
    maximumFractionDigits: payment.currency === 'KHR' ? 0 : 2,
  })

  return (
    <div className="khqr-wrap">
      <div className="khqr-card">
        <div className="khqr-header"><span className="khqr-logo">KHQR</span></div>
        <div className="khqr-info">
          <div className="khqr-merchant">{merchant}</div>
          <div className="khqr-amount-box">
            <span className="khqr-amount">{amount}</span>
            <span className="khqr-currency">{payment.currency}</span>
          </div>
        </div>
        <div className="khqr-divider" />
        <div className="khqr-body">
          {left ? (
            <div className="khqr-code">
              <img className="khqr-img" src={`data:image/png;base64,${payment.image_base64}`} alt={`KHQR code for ${amount} ${payment.currency}`} />
              <span className="khqr-badge" aria-hidden="true">{symbol}</span>
            </div>
          ) : (
            <div className="khqr-expired stack">
              <h3>This QR has expired</h3>
              <p>If you already paid, wait here. We are still checking, and you should not pay again.</p>
              <button onClick={() => { setDeadline(0); reload() }}>Get a new QR</button>
            </div>
          )}
        </div>
      </div>
      {left > 0 && (
        <div className="khqr-footer stack">
          <p>Scan with Bakong or any KHQR bank app.</p>
          <p className="countdown" role="timer">{Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')} left</p>
          <p className="muted" role="status">Waiting for payment{check ? `. Next bank check in ${Math.ceil(check / 1000)}s` : '…'}</p>
        </div>
      )}
    </div>
  )
}
