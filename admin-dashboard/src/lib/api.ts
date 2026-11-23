import { validateAdminResponse } from './contracts.ts'

let authorization: string | null = null

export function setCredentials(username: string, password: string) {
  authorization = 'Basic ' + btoa(username + ':' + password)
}

export function clearCredentials() {
  authorization = null
}

const actionKeys = new Map<string, string>()

export class ApiError extends Error {
  status: number

  constructor(status: number) {
    super(
      status === 302
        ? 'Sesi Cloudflare Access belum aktif atau kedaluwarsa. Muat ulang halaman untuk login Access.'
        : status === 401
          ? 'Sesi tidak valid. Silakan masuk kembali.'
          : status === 429
            ? 'Terlalu banyak percobaan. Coba lagi setelah satu menit.'
            : status === 503
              ? 'Backend atau akses admin belum tersedia.'
              : 'Permintaan tidak dapat diproses.',
    )
    this.status = status
  }
}

async function adminFetch(
  path: string,
  init: RequestInit = {},
  extraHeaders: Record<string, string> = {},
): Promise<Response> {
  if (!path.startsWith('/')) {
    throw new Error('Admin API path must start with "/"')
  }
  const headers: Record<string, string> = { ...extraHeaders }
  if (authorization) {
    headers.Authorization = authorization
  }
  const response = await fetch('/api/admin' + path, {
    ...init,
    headers,
    // Keep Cloudflare Access session cookie (CF_Authorization) attached strictly on same-origin calls.
    credentials: 'same-origin',
    cache: 'no-store',
    // Never follow cross-origin Access 302 redirects (prevents leaking Authorization headers).
    redirect: 'manual',
  })
  if (response.type === 'opaqueredirect' || (response.status >= 300 && response.status < 400)) {
    throw new ApiError(302)
  }
  if (!response.ok) throw new ApiError(response.status)
  return response
}

async function adminPost<T = unknown>(
  path: string,
  body: unknown,
  extraHeaders: Record<string, string> = {},
): Promise<T> {
  const response = await adminFetch(
    path,
    {
      method: 'POST',
      body: JSON.stringify(body),
    },
    {
      'Content-Type': 'application/json',
      ...extraHeaders,
    },
  )
  return response.json() as Promise<T>
}

export async function postMacDecision(id: string, decision: 'APPROVED' | 'REJECTED', note: string, operatorKey: string) {
  const value: unknown = await adminPost(
    '/mac-requests/' + encodeURIComponent(id) + '/decision',
    { decision, note, confirmed: true },
    { 'X-Simulator-Key': operatorKey },
  )
  // Same runtime boundary as read responses, including recursive secret rejection.
  validateAdminResponse('/mac-requests/decision', value)
  return value
}

export async function postM7(path: string, body: unknown): Promise<{ mode: 'MOCK'; message?: string }> {
  const value = await adminPost<{ mode: 'MOCK'; message?: string }>('/m7' + path, body)
  if (value.mode !== 'MOCK') throw new Error('Unexpected M7 source')
  return value
}

export async function postMockAction(id: string, action: string, operatorKey: string) {
  const scope = id + ':' + action
  const requestKey = actionKeys.get(scope) ?? crypto.randomUUID().replaceAll('-', '')
  actionKeys.set(scope, requestKey)
  const result = await adminPost<{ mode?: string }>(
    '/operations/orders/' + encodeURIComponent(id) + '/actions',
    { action, request_key: requestKey, confirmed: true },
    { 'X-Simulator-Key': operatorKey },
  )
  if (result.mode !== 'MOCK') throw new Error('Unexpected operation mode')
  return result
}

export async function postInteractiveMenu(path: '/interactive/menu' | '/interactive/select', body: unknown): Promise<unknown> {
  return adminPost(path, body)
}

export async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await adminFetch(path, { method: 'GET', signal })
  const value: unknown = await response.json()
  return validateAdminResponse(path, value) as T
}

export async function postNetworkAiSimulate(scenarioId: string): Promise<{ mode: 'MOCK'; result: unknown }> {
  return adminPost('/network-ai/simulate', { scenario_id: scenarioId, confirmed: true })
}

export async function postNetworkAiEmergency(disabled: boolean): Promise<{ mode: 'MOCK'; emergency_disabled: boolean; message: string }> {
  return adminPost('/network-ai/emergency-switch', { emergency_disabled: disabled, confirmed: true })
}

export async function postNetworkAiRollback(): Promise<{ mode: 'MOCK'; success: boolean; message: string; active_policies: Record<string, number> }> {
  return adminPost('/network-ai/rollback', { confirmed: true })
}

export async function getSimulatorState(phone: string): Promise<any> {
  return get(`/simulator/state?phone=${encodeURIComponent(phone)}`)
}

export async function postSimulatorMessage(phone: string, text?: string, selectedId?: string): Promise<any> {
  return adminPost('/simulator/message', { phone, text: text || '', selected_id: selectedId || null })
}

export async function postSimulatorPayment(phone: string, orderId?: string, paymentMethod: string = 'QRIS'): Promise<any> {
  return adminPost('/simulator/simulate-payment', { phone, order_id: orderId || null, payment_method: paymentMethod })
}

export async function postSimulatorReset(phone: string): Promise<any> {
  return adminPost('/simulator/reset', { phone })
}
