import { useEffect, useState } from "react"

/**
 * Demo-only tab-session state for view interactions (adopted service reference,
 * meeting task transfer, review follow-up, goods cart/orders, DNC).
 * It is deliberately sessionStorage, NOT a backend source of truth. Production
 * must persist these through the API; see UI规范与开发交接.md.
 */
export function useCState<T>(key: string, initial: T) {
  const [value, setValue] = useState<T>(() => {
    try {
      const raw = window.sessionStorage.getItem(key)
      return raw === null ? initial : (JSON.parse(raw) as T)
    } catch {
      return initial
    }
  })

  useEffect(() => {
    try {
      window.sessionStorage.setItem(key, JSON.stringify(value))
    } catch {
      // sessionStorage unavailable (private mode / quota): keep in-memory state.
    }
  }, [key, value])

  return [value, setValue] as const
}
