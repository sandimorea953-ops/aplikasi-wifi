# BICONNECT — REMINDER SCHEDULER & NOTIFICATION RELIABILITY

**Document ID**: `BICONNECT-DOC-REMINDER-01`  
**Date**: 4 November 2026  
**Auditor**: Site Reliability & Background Worker Engineer  
**Status**: ACTIVE & CONTINUOUSLY POLLING  

---

## 1. SCHEDULER ARCHITECTURE

The reminder subsystem runs as an asynchronous background worker [`ReminderSchedulerWorker`](file:///c:/Users/CYBORG/BiConnect/backend/app/services/reminder_service.py) attached to the FastAPI application lifecycle:

```
[FastAPI Lifespan Startup]
           │
           ▼
[ReminderSchedulerWorker._run_loop()] ──(Interval: 60s)
           │
           ├── 1. Baca Semua Voucher Aktif: store.get_all_active_vouchers()
           │
           ├── 2. Cek Preferensi Pelanggan: is_notification_opted_in(phone)
           │      └── Jika Opt-Out ➔ Abaikan pengiriman pengingat
           │
           ├── 3. Evaluasi Kuota Rendah (Threshold 10%):
           │      ├── Sisa Kuota <= 10.0% dari Kuota Asli Paket
           │      └── Cek Ledger: is_reminder_already_sent("REM_LQ10_{code}")
           │            ├── Belum Dikirim ➔ Kirim WhatsApp + Catat ke Ledger
           │            └── Sudah Dikirim ➔ Ditekan (Deduplicated)
           │
           ├── 4. Evaluasi Kadaluwarsa H-1 (24 Jam):
           │      ├── 0 Jam < Sisa Waktu <= 24 Jam
           │      └── Cek Ledger: is_reminder_already_sent("REM_EXPH1_{code}")
           │            ├── Belum Dikirim ➔ Kirim WhatsApp + Catat ke Ledger
           │            └── Sudah Dikirim ➔ Ditekan (Deduplicated)
           │
           └── 5. Rekam Metrik Siklus: total_cycles, last_run_timestamp, summary
```

---

## 2. MATHEMATICAL THRESHOLD EVALUATION

### 2.1. P5: Evaluasi Kuota Rendah (10%)
$$\text{Used MB} = \max(0, \text{Quota MB} - \text{Remaining MB})$$
$$\text{Remaining MB} = \text{Quota MB} - \text{Used MB}$$
$$\text{Trigger Condition}: \text{Remaining MB} \le 0.10 \times \text{Quota MB}$$

Contoh Paket `30HARI_80GB` (81.920 MB):
- Ambang Batas 10%: $8.192\text{ MB} = 8{,}00\text{ GB}$.
- Trigger aktif jika kuota tersisa $\le 8{,}00\text{ GB}$.

### 2.2. P6: Evaluasi Kedaluwarsa H-1 (24 Jam)
$$t_{\text{now}} = \text{Current UTC Time}$$
$$t_{\text{expires}} = \text{Voucher Expiry Time (UTC)}$$
$$\Delta h = \frac{t_{\text{expires}} - t_{\text{now}}}{3600}$$
$$\text{Trigger Condition}: 0.0 < \Delta h \le 24.0$$

---

## 3. PERSISTENSI LEDGER & PENCEGAHAN SPAM (DEDUPLICATION)

1. **Tabel Ledger**: `reminders_sent_ledger (reminder_key PRIMARY KEY, voucher_code, customer_phone, reminder_type, sent_at)`
2. **Kunci Unik**:
   - Kuota Rendah: `REM_LQ10_{VOUCHER_CODE}`
   - Kadaluwarsa H-1: `REM_EXPH1_{VOUCHER_CODE}`
3. **Jaminan Transaksional**: Percobaan pengiriman kedua untuk voucher yang sama ditolak oleh *Primary Key constraint* SQLite / PostgreSQL, memastikan pelanggan tidak pernah menerima notifikasi spam duplikat meskipun worker di-restart berkali-kali.

---

## 4. BIAYA OPERASIONAL & PERSETUJUAN TEMPLATE WHATSAPP

- **Template Resmi**: `biconnect_quota_low_10` dan `biconnect_expiry_h1`.
- **Ambang Batas Peringatan Biaya**:
  `BICONNECT_API_CO_ID_COST_ALERT_THRESHOLD=500`
  Jika total balasan outbound mencapai 500 pesan dalam satu sesi kerja, sistem secara otomatis menerbitkan log peringatan biaya ke operator tanpa mengganggu alur percakapan pelanggan yang sah.
- **Kepatuhan Privasi**: Pelanggan dapat memilih keluar (*opt-out*) kapan saja; pilihan disimpan persisten di tabel `notification_preferences`.
