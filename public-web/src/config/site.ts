import { validSiteUrl } from './validation'
import { BUSINESS_WHATSAPP } from './business'

function text(value: unknown): string {
  return typeof value === 'string' ? value.trim() : ''
}

const email = text(import.meta.env.VITE_BUSINESS_EMAIL)
export const site = {
  whatsapp: BUSINESS_WHATSAPP,
  email: /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/.test(email) ? email : null,
  hours: text(import.meta.env.VITE_BUSINESS_HOURS),
  owner: text(import.meta.env.VITE_BUSINESS_OWNER),
  address: text(import.meta.env.VITE_BUSINESS_ADDRESS),
  url: validSiteUrl(text(import.meta.env.VITE_SITE_URL)),
}
