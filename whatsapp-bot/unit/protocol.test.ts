import assert from 'node:assert/strict'
import test from 'node:test'
import { price, duration, requestId } from '../src/protocol.ts'
import { quantity, progress, statusLabel, purchaseDate } from '../src/presentation.ts'
test('harga katalog rupiah integer', () => { assert.match(price(40000), /40\.000/); assert.doesNotMatch(price(40000), /,00/) })
test('durasi enam paket ditampilkan tanpa masa aktif palsu', () => { assert.equal(duration(480), '8 jam'); assert.equal(duration(10080), '7 hari') })
test('message ID unik dan sesuai validasi backend', () => { const a = requestId(); assert.match(a, /^[a-z0-9]{32}$/); assert.notEqual(a, requestId()) })

test('UNKNOWN tidak menjadi nol dan angka nol valid tetap terlihat', () => {
  assert.equal(quantity(null, 'MB'), 'Belum tersedia'); assert.equal(quantity(undefined), 'Belum tersedia')
  assert.equal(quantity(Number.NaN), 'Belum tersedia'); assert.equal(quantity(-1), 'Belum tersedia')
  assert.equal(quantity(0, 'MB'), '0 MB'); assert.equal(quantity(5120, 'MB'), '5.120 MB')
})
test('progress hanya untuk perhitungan kuota valid', () => {
  for (const [total, used] of [[0, 0], [100, 101], [100, -1], [NaN, 1], [100, null], [null, 0]]) assert.equal(progress(total, used), null)
  assert.deepEqual(progress(100, 0), { total: 100, used: 0 }); assert.deepEqual(progress(100, 100), { total: 100, used: 100 })
})
test('status pelanggan diterjemahkan tanpa menganggap unknown berhasil', () => {
  assert.equal(statusLabel('UNUSED'), 'Belum digunakan'); assert.equal(statusLabel('UNKNOWN'), 'Belum tersedia'); assert.equal(statusLabel('UNRECOGNIZED'), 'Belum tersedia')
})
test('tanggal riwayat hanya memakai timestamp server yang valid', () => {
  assert.equal(purchaseDate(null), 'Tanggal belum tersedia'); assert.equal(purchaseDate('bad-date'), 'Tanggal belum tersedia')
  assert.match(purchaseDate('2026-10-28T00:00:00Z'), /07\.00.*WIB/)
})
