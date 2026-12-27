import { useSyncExternalStore } from 'react'

const subscribe = (notify: () => void) => {
  addEventListener('popstate', notify)
  return () => removeEventListener('popstate', notify)
}
export const usePath = () => useSyncExternalStore(subscribe, () => location.pathname + location.search)
export function go(path: string, replace = false) {
  history[replace ? 'replaceState' : 'pushState'](null, '', path)
  dispatchEvent(new PopStateEvent('popstate'))
  scrollTo(0, 0)
}
