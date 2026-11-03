import { validateAdminResponse } from './contracts'
let authorization: string | null = null
export function setCredentials(username: string, password: string) {
  authorization = 'Basic ' + btoa(username + ':' + password)
}
export function clearCredentials() { authorization = null }
const actionKeys = new Map<string, string>()
export async function postMacDecision(id: string, decision: 'APPROVED' | 'REJECTED', note: string, operatorKey: string) {
  const response = await fetch('/api/admin/mac-requests/' + encodeURIComponent(id) + '/decision', { method: 'POST', headers: { Authorization: authorization ?? '', 'Content-Type': 'application/json', 'X-Simulator-Key': operatorKey }, body: JSON.stringify({ decision, note, confirmed: true }), credentials: 'omit', cache: 'no-store', redirect: 'error' })
  if (!response.ok) throw new ApiError(response.status)
  const value: unknown = await response.json()
  // Same runtime boundary as read responses, including recursive secret rejection.
  validateAdminResponse('/mac-requests/decision', value)
  return value
}
export async function postM7(path: string, body: unknown): Promise<{ mode: 'MOCK'; message?: string }> {
  const response = await fetch('/api/admin/m7' + path, { method: 'POST', headers: { Authorization: authorization ?? '', 'Content-Type': 'application/json' }, body: JSON.stringify(body), cache: 'no-store', credentials: 'omit', redirect: 'error' })
  if (!response.ok) throw new ApiError(response.status)
  const value = await response.json() as { mode: 'MOCK'; message?: string }
  if (value.mode !== 'MOCK') throw new Error('Unexpected M7 source')
  return value
}
export async function postMockAction(id: string, action: string, operatorKey: string) {
  const scope = id + ':' + action
  const requestKey = actionKeys.get(scope) ?? crypto.randomUUID().replaceAll('-', '')
  actionKeys.set(scope, requestKey)
  const response = await fetch('/api/admin/operations/orders/' + encodeURIComponent(id) + '/actions', { method: 'POST', headers: { Authorization: authorization ?? '', 'Content-Type': 'application/json', 'X-Simulator-Key': operatorKey }, body: JSON.stringify({ action, request_key: requestKey, confirmed: true }), credentials: 'omit', cache: 'no-store', redirect: 'error' })
  if (!response.ok) throw new ApiError(response.status)
  const result = await response.json() as { mode?: string }
  if (result.mode !== 'MOCK') throw new Error('Unexpected operation mode')
  return result
}
export class ApiError extends Error { constructor(public status: number) { super(status === 401 ? 'Sesi tidak valid. Silakan masuk kembali.' : status === 429 ? 'Terlalu banyak percobaan. Coba lagi setelah satu menit.' : status === 503 ? 'Backend atau akses admin belum tersedia.' : 'Permintaan tidak dapat diproses.') } }
export async function postInteractiveMenu(path: '/interactive/menu' | '/interactive/select', body: unknown): Promise<unknown> {
  const response = await fetch('/api/admin' + path, { method: 'POST', headers: { Authorization: authorization ?? '', 'Content-Type': 'application/json' }, body: JSON.stringify(body), cache: 'no-store', credentials: 'omit', redirect: 'error' })
  if (!response.ok) throw new ApiError(response.status)
  return response.json()
}
export async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch('/api/admin' + path, { method: 'GET', headers: authorization ? { Authorization: authorization } : {}, cache: 'no-store', credentials: 'omit', redirect: 'error', signal })
  if (!response.ok) throw new ApiError(response.status)
  const value: unknown = await response.json()
  return validateAdminResponse(path, value) as T
}
