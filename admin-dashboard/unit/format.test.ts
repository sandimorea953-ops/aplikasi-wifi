import assert from 'node:assert/strict'
import test from 'node:test'
import { rupiah, dateTime, shortId, statusLabel } from '../src/lib/format.ts'
test('harga rupiah tanpa pecahan', () => { assert.match(rupiah(40000), /40\.000/); assert.doesNotMatch(rupiah(40000), /,00/) })
test('waktu WIB dan null aman', () => { assert.match(dateTime('2026-10-25T00:00:00Z'), /07[.:]00/); assert.equal(dateTime(null), '—') })
test('ID pendek', () => { assert.equal(shortId('1234567890'), '12345678') })
test('label status asing tetap terlihat', () => { assert.equal(statusLabel('PAID'), 'Terbayar'); assert.equal(statusLabel('MYSTERY'), 'MYSTERY') })
