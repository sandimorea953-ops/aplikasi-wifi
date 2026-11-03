import test from 'node:test'
import assert from 'node:assert/strict'
import { associationLabel, deviceStatusLabel, inventoryStatusLabel, maskMac } from '../src/lib/devices.ts'

test('MAC disamarkan tanpa menampilkan input yang tidak valid', () => {
  assert.equal(maskMac('aa:bb:cc:dd:12:34'),'AA:**:**:**:12:34')
  assert.equal(maskMac('invalid-private-value'),'Tidak tersedia')
})
test('relasi simulasi dilabeli dengan jelas dan unknown gagal aman', () => {
  assert.equal(associationLabel('ASSOCIATION_VERIFIED_MOCK'),'Relasi terverifikasi (Simulasi)')
  assert.equal(associationLabel('OTHER'),'Relasi belum terverifikasi')
})
test('Tersedia hanya konteks inventory, bukan status perangkat', () => {
  assert.equal(inventoryStatusLabel('AVAILABLE'),'Tersedia')
  assert.equal(inventoryStatusLabel(null),'-')
  assert.equal(deviceStatusLabel('ONLINE'),'Online')
  assert.equal(deviceStatusLabel('OFFLINE'),'Offline')
  assert.equal(deviceStatusLabel('AVAILABLE'),'Tidak diketahui')
})
