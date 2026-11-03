export function validWhatsApp(value: string): string | null {
  const normalized = value.startsWith('+62') ? value.slice(1) : value.startsWith('08') ? `62${value.slice(1)}` : value
  return /^628[1-9][0-9]{7,10}$/.test(normalized) ? normalized : null
}

export function validSiteUrl(value: string): string | null {
  if (!value) return null
  try {
    const url = new URL(value)
    return url.protocol === 'https:' && !url.username && !url.password && !url.search && !url.hash && url.pathname === '/'
      ? url.origin : null
  } catch { return null }
}
