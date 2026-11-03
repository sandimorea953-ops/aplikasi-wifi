import assert from 'node:assert/strict'
import test from 'node:test'
import { validSiteUrl, validWhatsApp } from '../src/config/validation.ts'
import { BUSINESS_WHATSAPP, BUSINESS_WHATSAPP_NATIONAL, COVERAGE, whatsAppUrl } from '../src/config/business.ts'

test('confirmed Wi-Fi coverage is location-only and keeps the official contact', () => {
  assert.equal(COVERAGE.area, 'Batalyon B Pelopor')
  assert.equal(COVERAGE.service, 'Internet hotspot berbasis jaringan Wi-Fi')
  assert.match(COVERAGE.reach, /hanya.*terjangkau sinyal Wi-Fi BiConnect/)
  assert.match(COVERAGE.note, /bukan pernyataan afiliasi/)
  assert.equal(BUSINESS_WHATSAPP_NATIONAL, '085121114667')
})

test('official WhatsApp contact and safe UTF-8 message encoding', () => {
  assert.equal(BUSINESS_WHATSAPP, '6285121114667')
  assert.equal(whatsAppUrl(), 'https://wa.me/6285121114667')
  const message = 'Paket 25 GB & harga Rp40.000? Masa aktif 7 hari — BiConnect'
  const url = new URL(whatsAppUrl(message))
  assert.equal(url.origin, 'https://wa.me')
  assert.equal(url.pathname, `/${BUSINESS_WHATSAPP}`)
  assert.equal(url.searchParams.get('text'), message)
  assert.equal(url.searchParams.size, 1)
  assert.equal(url.hash, '')
})

test('normalize a configured Indonesian mobile number without inventing a fallback', () => {
  for (const value of ['081234567890', '+6281234567890', '6281234567890']) assert.equal(validWhatsApp(value), '6281234567890')
  for (const value of ['', '0812', '+15551234567', '6281234567890?text=unsafe', 'javascript:alert(1)']) assert.equal(validWhatsApp(value), null)
})

test('canonical domain must be HTTPS and have no private credentials, path or query', () => {
  assert.equal(validSiteUrl('https://example.org/'), 'https://example.org')
  for (const value of ['', 'http://example.org', 'https://user:password@example.org', 'https://example.org/path', 'https://example.org?token=secret', 'not-a-domain']) assert.equal(validSiteUrl(value), null)
})
