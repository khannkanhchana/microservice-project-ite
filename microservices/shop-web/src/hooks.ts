import { useCallback, useEffect, useState } from 'react'
import { api, type Payment } from './api'

export function useLoad<T>(load: () => Promise<T>, deps: unknown[]) {
  const [state, setState] = useState<{ data?: T; error?: string }>({})
  const [round, setRound] = useState(0)
  useEffect(() => {
    let active = true
    setState({})
    load().then((data) => active && setState({ data }), (e) => active && setState({ error: e.message }))
    return () => { active = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, round])
  return { ...state, reload: useCallback(() => setRound((n) => n + 1), []) }
}

export const settled = (p?: Payment | null) => !!p && !['PENDING', 'VERIFYING'].includes(p.status)

/** Poll our own service. It decides when a real Bakong request is worth spending. */
export function useWatch(id: string | null | undefined, every = 3000) {
  const [payment, setPayment] = useState<Payment | null>(null)
  useEffect(() => {
    if (!id) return
    let timer: number | undefined
    let active = true
    setPayment(null)
    const tick = async () => {
      const next = await api.payment(id).catch(() => null)
      if (!active) return
      if (next) setPayment(next)
      // An expired QR may have been paid in its last seconds, so keep watching it slowly.
      if (next?.status === 'EXPIRED' && next.method === 'bakong') timer = window.setTimeout(tick, 15000)
      else if (!settled(next)) timer = window.setTimeout(tick, every)
    }
    tick()
    return () => { active = false; clearTimeout(timer) }
  }, [id, every])
  return payment
}
