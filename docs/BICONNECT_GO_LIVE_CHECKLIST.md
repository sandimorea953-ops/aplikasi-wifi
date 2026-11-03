# BiConnect — Production Go-Live Readiness Checklist (50-Point Standard)

**Status:** RELEASE_CANDIDATE_READY — PRODUCTION_ACTIVATION_PENDING  
**Document Version:** 1.0.0-RC1  
**Signoff Target:** Production Deployment Signoff  
**Date:** 2026-11-02  

---

## 1. Infrastructure & Environment Readiness (Items 1 - 10)

- [x] **01. Host Operating System Hardening:** Linux kernel mutakhir, SSH login password dinonaktifkan, firewall UFW aktif.
- [x] **02. Port Exposure Audit:** Hanya port 80 (TCP) dan 443 (TCP/UDP) yang terekspos ke publik; port DB 5432 tertutup dalam network internal.
- [x] **03. Docker & Compose Versions:** Docker Engine 29.9.2 dan Docker Compose Plugin v2.x terverifikasi aktif.
- [x] **04. Non-Root Execution:** Kontainer backend `biconnect-backend` berjalan sebagai user unprivileged `appuser` (UID 10001).
- [x] **05. Resource Limits Defined:** Batas CPU dan Memory dideklarasikan eksplisit di `docker-compose.prod.yaml`.
- [x] **06. Reverse Proxy Configuration:** Caddy / Nginx terkonfigurasi dengan domain produksi (`api.biconnect.id`).
- [ ] **07. Production DNS Resolution:** Menunggu konfigurasi A/AAAA record DNS publik mengarah ke IP publik server.
- [ ] **08. TLS Certificate Issuance:** Menunggu penerbitan otomatis ACME Let's Encrypt saat DNS aktif.
- [x] **09. System Time Synchronization:** Layanan sinkronisasi waktu NTP (chrony/timesyncd) aktif.
- [x] **10. Local Storage Capacity:** Kapasitas penyimpanan SSD mencukupi (>20 GB tersedia).

---

## 2. Security, Cryptography & Privacy (Items 11 - 20)

- [x] **11. Production Secrets Generation:** Template `production.env.example` menyediakan panduan pembuatan kunci berentropi tinggi.
- [x] **12. Queue Encryption Key:** Kunci Fernet 32-byte base64 siap diinjeksi via `BICONNECT_ENCRYPTION_KEY`.
- [x] **13. Superadmin Password Hash:** Hash Bcrypt cost factor 12 disiapkan untuk admin dashboard awal.
- [x] **14. Webhook Signing Secret:** Skema HMAC-SHA256 fail-closed terverifikasi 100% pada rute `/webhooks/api-co-id/native`.
- [x] **15. Debug Mode Disabled:** `BICONNECT_DEBUG=false` dideklarasikan default untuk produksi.
- [x] **16. PII Masking Verification:** Nomor HP (`628***4667`) dan alamat MAC (`02:00:***:12:34`) disamarkan di seluruh log dan UI.
- [x] **17. Repository Cleanliness:** Zero credential, file private key (.pem/.key), atau file `.env` yang tersimpan di git.
- [x] **18. HTTP Security Headers:** HSTS (max-age=63072000), X-Frame-Options: DENY, X-Content-Type-Options: nosniff, CSP aktif.
- [x] **19. Rate Limiting Active:** Rate limiting ganda (15 r/s umum, 30 r/s webhook) aktif di reverse proxy.
- [x] **20. Admin Brute-Force Gate:** `AdminAuthLimiter` mencegah serangan brute-force login admin dengan backoff eksponensial.

---

## 3. Database, Migrations & Disaster Recovery (Items 21 - 28)

- [x] **21. PostgreSQL 17 Initialization:** Database `biconnect_prod` berjalan pada isolated internal Docker network.
- [x] **22. Alembic Migration Head:** Skema database terverifikasi penuh pada revisi `0014 (head)`.
- [x] **23. Catalog Contract Enforcement:** 8 paket kanonikal terverifikasi otomatis via unit test kontrak (2GB/8jam s/d 190GB/30hari).
- [x] **24. PostgreSQL Healthcheck:** Healthcheck `pg_isready` aktif dan lulus uji.
- [x] **25. Automated Backup Script:** Skrip backup biner `deploy/scripts/backup.ps1` dan `backup.sh` teruji dan siap dijadwalkan.
- [x] **26. SHA256 Backup Validation:** Checksum SHA256 otomatis terverifikasi dan disimpan berdampingan dengan arsip.
- [x] **27. Restore Drill Executed:** Simulasi restore pada database terisolasi berhasil memulihkan 39 tabel publik dan 12 order historis.
- [x] **28. Persistent Volume Storage:** Volume `postgres_data` dan `backend_private` menjamin data persisten saat kontainer direstart.

---

## 4. WhatsApp Business API (API.CO.ID) Readiness (Items 29 - 36)

- [x] **29. Sender Device Connection:** Nomor resmi pengirim terhubung pada portal API.CO.ID (`628***4667`).
- [x] **30. Sender Phone Match:** Nomor bisnis pengirim cocok dengan konfigurasi backend.
- [x] **31. Webhook Route Matching:** FastAPI melayani rute resmi `/webhooks/api-co-id/native` dan alias `/webhook/api-co-id/native`.
- [x] **32. Zero Active Legacy Webhooks:** Seluruh webhook lama berstatus disabled di portal API.CO.ID.
- [x] **33. Inbound HMAC Handshake:** Verifikasi signature HMAC-SHA256 fail-closed lulus pengujian fastgate dan live pilot.
- [x] **34. Outbound Budget Limiter:** Limit pengiriman pesan aktif untuk mencegah pemblokiran akun.
- [x] **35. Interactive Message Fallback:** Fallback otomatis ke teks bernomor aktif jika perangkat klien tidak mendukung List Message/Buttons.
- [x] **36. Customer FSM Navigation:** Resolusi bug teruji: pilihan `5` di katalog membuka `14HARI_50GB`; pilihan `5` di menu membuka Unbind.

---

## 5. Ruijie Cloud Network Activation (Items 37 - 42)

- [ ] **37. Authorization Document Signed:** Menunggu surat otorisasi tertulis dari pemilik properti/jaringan Wi-Fi.
- [ ] **38. Ruijie OpenAPI Credentials:** Menunggu penyediaan `RUIJIE_APP_ID`, `RUIJIE_APP_SECRET`, dan `RUIJIE_TENANT_ID` produksi.
- [ ] **39. SSID & Network Group ID:** Menunggu ID grup SSID target pada Ruijie Cloud Controller.
- [x] **40. Safe Staging Transition:** Guardrail `RuijieLiveDisabled` aktif mencegah mutasi perangkat tanpa otorisasi.
- [ ] **41. Live Mode Enablement:** Pengubahan `RUIJIE_MODE=live` di server produksi setelah otorisasi diterima.
- [x] **42. Bandwidth Profile Association:** Pemetaan profil kecepatan (5 Mbps) telah dideklarasikan di katalog paket.

---

## 6. Payment Gateway Activation (Items 43 - 46)

- [ ] **43. Payment Merchant Account:** Menunggu akun merchant live DOKU / Midtrans disetujui pihak bank/provider.
- [ ] **44. Production API Keys:** Menunggu pengisian Client ID dan Shared Key produksi di file `production.env`.
- [x] **45. QRIS Settlement Sandbox Test:** Verifikasi kriptografis DOKU Sandbox lulus 100% pada skenario UAT.
- [x] **46. Idempotent Notification:** Penanganan idempoten webhook pembayaran aktif mencegah penerbitan voucher ganda.

---

## 7. Operational Signoff & Deployment Validation (Items 47 - 50)

- [x] **47. Deployment Dry-Run Audit:** `deploy/scripts/dry_run_deploy.ps1` lulus **13/13 Checks (`DEPLOYMENT_DRY_RUN_PASS`)**.
- [x] **48. 16 Admin WhatsApp Commands:** Perintah administrasi on-call terverifikasi read-only via nomor resmi.
- [x] **49. Zero Cloudflare Tunnels in Prod:** Konfigurasi produksi bebas dari Cloudflare quick tunnel temporer.
- [ ] **50. Stakeholder Final Signoff:** Menunggu persetujuan aktivasi publik dari pemilik proyek setelah kredensial siap.
