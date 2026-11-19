# BICONNECT — SMART FUP (FAIR USAGE POLICY)
## Specification & Automated Notification Architecture

---

## 1. Principles & Zero-Fabrication Guarantee

BiConnect rejects deceptive marketing claims like "unlimited tanpa batas" that throttle users unexpectedly without clear explanations. The **Smart FUP** engine enforces strict transparency:

1. **Explicit Quota Accounting:** Main high-speed quota (MB/GB) and validity durations are clearly displayed to the user at all times.
2. **Zero Fabrication:** If external bandwidth telemetry is unavailable from network hardware (e.g. Ruijie Open API permission Code 5), the system explicitly reports status as `UNKNOWN` rather than inventing false numbers, fabricating throttling rates, or claiming arbitrary bonus gigabytes.
3. **No Hidden Cut-Offs:** Customers are warned in advance at 80% usage and at quota depletion before throttling or expiration takes effect.
4. **Network Enforcement Boundary:** Bandwidth shaping and client throttling are enforced by the physical Ruijie Gateway hardware (`EG310GH-P-E` running ReyeeOS `2.430.1.2128`), NOT by duplicate software bandwidth filters. BiConnect is responsible for workflow management, truthful customer messaging, and authorized notifications.

---

## 2. Bandwidth Profiles & Normalized Status States

| State | Condition | Normal Download / Upload | FUP Throttled Speed | Purpose / Customer Status |
| :--- | :--- | :---: | :---: | :--- |
| **NORMAL** | Quota Remaining > 0 MB & Masa Aktif Aktif | 5 Mbps / 5 Mbps | N/A | Kecepatan normal stabil untuk seluruh paket resmi. |
| **FUP_ACTIVE** | Quota Utama = 0 MB & Masa Aktif Belum Habis | Throttled | Ditetapkan oleh Gateway (UNKNOWN jika tanpa telemetri) | Akses berlanjut dengan kecepatan hemat hingga masa aktif berakhir. |
| **QUOTA_EXHAUSTED** | Kuota Utama = 0 MB & Tidak Ada Kuota Tambahan | Blocked | Blocked | Sesi internet berhenti; pelanggan diarahkan membeli voucher baru. |
| **EXPIRED** | Waktu Berlaku Habis (Duration Elapsed) | Blocked | Blocked | Voucher kedaluwarsa secara permanen. |
| **UNKNOWN** | Telemetri gateway belum terhubung / izin API pending | 5 Mbps (Estimasi Lokal) | UNKNOWN | Status fail-closed; sistem tidak mengarang data telemetri. |

> [!IMPORTANT]
> Kecepatan normal resmi seluruh paket BiConnect adalah **5 Mbps**. Nilai kecepatan FUP sekunder (misal 1 Mbps atau 512 Kbps) dan kuota bonus tidak boleh diasumsikan atau dijanjikan dalam kontrak sampai izin telemetri live Ruijie Cloud disetujui secara resmi.

---

## 3. Automated Reminder Trigger Logic

The background worker evaluates voucher status periodically against the customer vault and schedules transactional notifications:

```mermaid
flowchart TD
    POLL["Worker Polls Active Vouchers"] --> CHK{"Evaluate Quota & Time"}
    
    CHK -->|"Quota <= 20% & Not Reminded"| REM_80["Trigger QUOTA_LOW_WARNING"]
    CHK -->|"Quota == 0 & Time Remaining"| REM_FUP["Trigger FUP_ACTIVATED"]
    CHK -->|"Time <= 60 mins & Not Reminded"| REM_EXP["Trigger EXPIRY_APPROACHING_WARNING"]
    CHK -->|"Time == 0"| REM_EXPIRED["Trigger VOUCHER_EXPIRED"]

    REM_80 --> OUTBOX[("Write to notification_outbox")]
    REM_FUP --> OUTBOX
    REM_EXP --> OUTBOX
    REM_EXPIRED --> OUTBOX

    OUTBOX --> DISPATCH["Outbox Worker Dispatches to WhatsApp"]
```

### 3.1 Reminder Content Templates

#### 1. Peringatan Kuota 80% (`QUOTA_LOW_WARNING`)
> ⚠️ **Pemberitahuan Kuota BiConnect**
> 
> Kuota utama voucher Anda tersisa **kurang dari 20%** (~{remaining_mb} MB).
> 
> Voucher: `{voucher_code_masked}`
> Masa Aktif: `{expires_at_human}`
> 
> Untuk isi ulang kuota, ketik **1** atau klik menu **Beli Voucher WiFi**.

#### 2. Aktivasi FUP (`FUP_ACTIVATED`)
> ℹ️ **Mode Smart FUP Aktif**
> 
> Kuota utama voucher `{voucher_code_masked}` telah terpakai seluruhnya.
> 
> Kecepatan internet Anda disesuaikan oleh kebijakan Smart FUP hingga masa aktif berakhir pada `{expires_at_human}`.
> 
> Nikmati kecepatan normal 5 Mbps kembali dengan membeli voucher baru kapan saja!

#### 3. Peringatan Masa Aktif 1 Jam (`EXPIRY_APPROACHING_WARNING`)
> ⏰ **Masa Aktif Segera Berakhir**
> 
> Voucher `{voucher_code_masked}` Anda akan kedaluwarsa dalam **1 jam**.
> 
> Waktu Berakhir: `{expires_at_human}`
> Sisa Kuota: `{remaining_mb} MB`
> 
> Siapkan voucher baru Anda sekarang agar koneksi internet tidak terputus.

---

## 4. Anti-Spam & Deduplication Guarantees

- **Idempotency Keys:** Every reminder generates an immutable deterministic idempotency key, e.g., `REM-QUOTA-80-{voucher_id}` or `REM-EXPIRY-60M-{voucher_id}`.
- **Single Delivery Guarantee:** Once a reminder key is recorded in `notification_outbox`, it will never be re-enqueued for that voucher lifecycle.
- **Fail-Closed Privacy:** Real voucher codes and customer phone numbers are masked in all logs and notifications.
