# M8 - Actual open blockers

Tanggal: 28 Oktober 2026. Tidak ada permintaan credential ke chat, vendor email/submission atau LIVE call.

| Missing/action | Mengapa / capability | Owner | Exact next step |
| --- | --- | --- | --- |
| Main development schema masih0013 | M7 tables tidak tersedia; health200 tidak menjamin MOCK siap | Operator DB | Backup/review lalu otorisasi dan apply0014 pada DBdevelopment yang benar; tidak dikerjakan otomatis |
| Instance existing memakai8000/5174/5176 | Launcher baru tidak bisa bind/reconfigure proses existing | Operator terminal | Identifikasi terminal pemilik, reuse atau controlled shutdown/restart setelah schema/config siap; jangan kill proses lain |
| Meta credentials/WABA/PhoneID/subscription/template status belum diverifikasi | Real inbound/outbound dan H-1 template | Operator + Meta | Lengkapi account permissions/secret custody, pilih dua draft template, review category/opt-in/window, submit hanya setelah approval operator, simpan vendor evidence |
| Ruijie entitlement/scope/token/units/activation/rate semantics | Controlled read-only LIVE smoke dan voucher usage nyata | Operator + Ruijie | Klarifikasi pertanyaan spesifik pada packet existing CS261024-0020/0021; credential receipt bukan izin; jangan meminta ulang issuance atau mengambil token dulu |
| Midtrans Sandbox enabled/key lokal tidak tersedia | Real bounded Sandbox verification belum dapat dijalankan | Operator merchant | Konfigurasi Server Key Sandbox lokal, merchant/channel entitlement dan explicit bounded test plan; tidak perlu akun baru bila akun Sandbox existing sah |
| DOKU product approval/config lokal belum tersedia | Checkout/SNAP/QRIS Sandbox sesungguhnya | Operator + DOKU | Pastikan produk yang diberikan, credentials/permission/semantics dan test approval; jangan memakai signature satu produk untuk lainnya |
| Production merchant/payment/refund/operational approval | Production charge/refund dan finansial | Operator + provider | Review merchant approval/reconciliation/refund runbook; unsupported refund/chargeback tidak dianggap sukses |
| Staging resources/identity/TLS/backup restore/retention belum disediakan/divalidasi | External staging/production rollout | Operator release/infra | Isi env template via secret store, private infrastructure, restore rehearsal, process supervisor dan release authorization; tidak ada resource/domain/IP yang diasumsikan |
| Advisory freshness | Offline npm audit tidak membuktikan feed CVE terbaru | Operator security/release | Jalankan approved up-to-date dependency advisory scan sebelum release; pip check hanya compatibility, bukan vulnerability certification |

Seluruh blocker di atas tidak menghalangi acceptance isolated MOCK. Tidak ada rekomendasi milestone spekulatif baru: jalankan runner, review bukti, lalu selesaikan aksi eksternal/operasional spesifik yang belum diizinkan. Real Meta/Ruijie/payment production dan external deployment tetap NO-GO.
