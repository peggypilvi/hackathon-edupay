export interface ApiResponse<T> {
  data: T
  revision: number
}

export interface Demo {
  is_mock: true
  obligations: { id: string; name: string; currency: string; gross_amount: string; due_date: string }[]
  accounts: { id: string; bank_code: string; currency: string; available_amount: string }[]
  rates: { currency: string; ask: string; as_of: string }[]
}

export async function getDemo(signal: AbortSignal): Promise<Demo> {
  const response = await fetch('/api/v1/dashboard', { signal })
  if (!response.ok) throw new Error('無法載入示範資料')
  const payload: ApiResponse<Demo> = await response.json()
  return payload.data
}

export interface DemoSession {
  customer_status: 'guest' | 'huanan_linked'
  is_mock: true
}

/** 取得（或首次建立）模擬 session；HttpOnly cookie 由瀏覽器自動帶給之後的 /api 請求。 */
export async function ensureSession(signal?: AbortSignal): Promise<DemoSession> {
  const response = await fetch('/api/v1/session', { signal, credentials: 'same-origin' })
  if (!response.ok) throw new Error('無法建立示範 session')
  const payload: ApiResponse<DemoSession> = await response.json()
  return payload.data
}
